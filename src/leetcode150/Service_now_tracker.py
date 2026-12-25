"""Poll a ServiceNow case list every 30 seconds (INTERVAL_SEC) (Windows; also works on macOS) and alert with a
pop-up notification, two beeps and a spoken message. Only cases whose Assignment group contains
WATCH_ASSIGNEE ("gxranops") are alerted. Alerts fire when:
  1. a NEW case appears in the list in the 'Open' state, or
  2. an existing case moves to 'Open' from any other state, from 'Open' to 'Awaiting User Info',
     or to 'Resolved' (set ALERT_ANY_STATE_CHANGE = True to alert on every state change instead), or
  3. a case drops out of the list: it is looked up (without the filter) and you are alerted if it was
     moved out of the assignment group, or is now Resolved.
Each alert includes who the case is assigned to ("Unassigned" if empty) and its short description.
A spoken + pop-up "needs login" alert fires if the ServiceNow session expires (repeated every 30 minutes until
you log in; it retries every 15s; the saved state is kept, so changes made while logged out are still reported
after you log in). If 10 checks in a row fail you get a "watcher is not working" alert.
The case-count-increase alert is only used when WATCH_ASSIGNEE is "".

After every check the terminal lists all cases (serial no., number, state, assigned to, group,
short description), with Open cases first.

REQUIREMENTS FOR THE LIST VIEW (gear icon -> Personalize List)
  - Show these columns: Number, State, Assignment group, Assigned to, Short description.
  - Filter must include ALL states you care about (e.g. Open OR Awaiting User Info),
    otherwise a case that flips to Open just disappears from the list.
  - Set rows per page to 100 so everything is on page 1.

Setup (PowerShell, run each line separately):
    python -m pip install playwright
    python python_snow.py --login     # log in once (SSO/MFA), then press Enter
    python python_snow.py             # start watching (keep the Chrome window open, minimized is fine)
Every alert opens ONE small window (bottom-right) with a Dismiss button: it stops reading only that alert (the
next ones are still read) and closes that window. Several alerts stack above each other. The window also closes
by itself when the alert has been read (or after 1 minute at the latest).
While the watcher runs, Windows is kept from going to sleep (KEEP_AWAKE).
State is saved in ~/.snow_watch_state.json; the browser login profile in ~/.snow_watch_profile.
Close any old watcher/Chrome window using that profile before starting a new one.
"""
import argparse
import json
import re
import queue
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import quote

from playwright.sync_api import sync_playwright

LIST_URL = "https://inmarsatuk.service-now.com/sn_customerservice_case_list.do?sysparm_query=assignment_groupDYNAMICd6435e965f510100a9ad2572f2b47744%5EstateIN1%2C10%2C18&sysparm_first_row=1&sysparm_view=case"
LIST_PRINT_SEC = 300   # when nothing changed, print the case list in the terminal only this often
DEBUG = False          # True = print page/frame/header diagnostics on every check
INTERVAL_SEC = 30  # seconds between checks (alerts fire right after a check detects a change)
# Use the browser already installed (no "Chrome for Testing" download): "chrome" or "msedge".
# Set to None to use Playwright's own bundled Chromium (needs: python3 -m playwright install chromium).
BROWSER_CHANNEL = "chrome"
MAX_PAGES = 2   # pages (20 rows each by default) to read per poll; the list is sorted newest-updated first
PROFILE_DIR = Path.home() / ".snow_watch_profile"   # keeps your login session
STATE_FILE = Path.home() / ".snow_watch_state.json"

# --- Second watch: ALL cases of one customer (any assignment group), states New / Open / Awaiting Info ---
GOGO_ORG = "Gogo Business Aviation, LLC"          # matched with 'Contact organisation contains ...'
GOGO_STATE_FILE = Path.home() / ".snow_watch_gogo_state.json"
GOGO_MAX_PAGES = 10                               # pages (rows per page as set in the list view) to read
GOGO_URL = (LIST_URL.split("?")[0] + "?sysparm_query="
            + quote(f"stateIN1,10,18^u_contact_organizationLIKE{GOGO_ORG}", safe="")
            + "&sysparm_view=case")
SOUND = "/System/Library/Sounds/Glass.aiff"

WATCH_ASSIGNEE = "gxranops"   # only alert for cases whose Assignment group contains this ("" = all cases)
ALERT_ANY_STATE_CHANGE = False  # True: alert on ANY state change; False: only when a case moves to TO_STATE (Open)
FROM_STATE = "awaiting"  # substring match, case-insensitive (e.g. 'Awaiting User Info')
TO_STATE = "open"         # exact match, case-insensitive

# ---- Make sure no alert is missed
LOGIN_REPEAT_SEC = 1800    # while ServiceNow needs a login, repeat the alert every 30 minutes
ERROR_ALERT_AFTER = 10     # this many failed checks in a row (about 5 min) -> alert that the watcher is not working
KEEP_AWAKE = True          # keep Windows from going to sleep while the watcher runs (a sleeping laptop sees nothing)


def keep_awake():
    if KEEP_AWAKE and sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)   # CONTINUOUS | SYSTEM_REQUIRED
        except Exception as e:
            print("Could not keep the PC awake:", e)


COUNT_RE = re.compile(r"\d[\d,]*\s+to\s+\d[\d,]*\s+of\s+([\d,]+)")


def read_list(page):
    """Return (count, {number: state}) from the page or any iframe, else None."""
    DEBUG and print("DEBUG page url:", page.url, "| title:", page.title())
    for frame in page.frames:
        try:
            n = frame.locator("table.list_table").count()
            DEBUG and print("DEBUG frame:", frame.url[:100], "| list_table count:", n)
            if n == 0:
                continue
            body = frame.locator("body").inner_text(timeout=3000)
            m = COUNT_RE.search(body)
            count = int(m.group(1).replace(",", "")) if m else 0

            data = frame.evaluate("""() => {
                const t = document.querySelector('table.list_table');
                const ths = [...t.querySelectorAll('thead th')];
                const headers = ths.map(th => ((th.getAttribute('name') || th.getAttribute('glide_label')
                                  || th.innerText || '') + '').trim().toLowerCase());
                const rows = [...t.querySelectorAll('tbody tr.list_row, tbody tr[record_class]')]
                    .map(tr => [...tr.querySelectorAll('td')].map(td => td.innerText.trim()));
                return {headers, rows};
            }""")
            headers = data["headers"]
            DEBUG and print("DEBUG headers:", headers, "| rows:", len(data["rows"]))
            # accept e.g. 'number', 'state' or labels containing them
            ni = next((i for i, h in enumerate(headers) if h == "number" or h.endswith(".number")), None)
            si = next((i for i, h in enumerate(headers) if h == "state" or h.endswith(".state")), None)
            if ni is None or si is None:
                print("Number/State columns not found in list headers:", headers)
                return None

            def col(*names):
                for i, h in enumerate(headers):
                    hn = h.replace(" ", "_")
                    if any(hn == n or hn.endswith("." + n) for n in names):
                        return i
                return None
            ai = col("assigned_to")
            gi = col("assignment_group")
            di = col("short_description")
            oi = col("u_contact_organization", "contact_organization", "contact_organisation")
            if gi is None:
                print("WARNING: 'Assignment group' column not found in the list view - add it, or no alerts will fire.")
            if ai is None:
                print("NOTE: add the 'Assigned to' column to the list view to see who a case is assigned to.")

            incidents, details = {}, {}
            for cells in data["rows"]:
                if len(cells) > max(ni, si):
                    incidents[cells[ni]] = cells[si]
                    get = lambda i: cells[i] if i is not None and i < len(cells) else ""
                    details[cells[ni]] = {"assigned_to": get(ai), "group": get(gi), "desc": get(di), "org": get(oi)}
            return count, incidents, details
        except Exception as e:
            print("read error:", e)
    return None


def fetch_all(page, max_pages=None, url=None):
    """Walk pages of the list using sysparm_first_row; return (count, {number: state}, details)."""
    url = url or LIST_URL
    limit = max_pages or MAX_PAGES
    sep = "&" if "?" in url else "?"
    first, all_rows, all_details, total, pages = 1, {}, {}, None, 0
    while pages < limit:
        pages += 1
        on_login = any(k in page.url for k in ("signin", "okta.com", "login"))
        if not on_login or first > 1:   # don't reload the login page while the user types
            page.goto(f"{url}{sep}sysparm_first_row={first}", wait_until="networkidle", timeout=60000)
        result = read_list(page)
        if result is None:
            return None
        total, rows, details = result
        if not rows:
            break
        all_rows.update(rows)
        all_details.update(details)
        first += len(rows)
        if first > total:
            break
    return total, all_rows, all_details


def who(d):
    """Short 'assigned to' text for alerts, e.g. 'Assigned to John Doe (GXRANOPS)'."""
    d = d or {}
    a, g = d.get("assigned_to", ""), d.get("group", "")
    if not a:
        return f"Unassigned ({g})" if g else "Unassigned"
    return f"Assigned to {a} ({g})" if g else f"Assigned to {a}"


def who_short(d):
    """Assignee only (no group), for spoken alerts."""
    a = (d or {}).get("assigned_to", "")
    return f"Assigned to {a}" if a else "Unassigned"


def matches_watch(d):
    """True if the case belongs to WATCH_ASSIGNEE (checks assigned-to and group). Empty setting = all."""
    if not WATCH_ASSIGNEE:
        return True
    d = d or {}
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())   # ignore case, spaces, dashes: "GX RANOPS" == "gxranops"
    return norm(WATCH_ASSIGNEE) in norm(d.get("group", ""))   # Assignment group only


def lookup_case(page, num):
    """Look a case up WITHOUT the group/state filter. Returns (state, details), ("", {}) if the case
    isn't visible any more, or None if the page couldn't be read (caller retries later)."""
    base = LIST_URL.split("/sn_customerservice")[0]
    page.goto(f"{base}/sn_customerservice_case_list.do?sysparm_query=number%3D{num}&sysparm_view=case",
              wait_until="networkidle", timeout=60000)
    res = read_list(page)
    if res is None:
        return None
    _, rows, det = res
    if num not in rows:
        return "", {}
    return rows[num], det.get(num, {})


def toast(msg, title="ServiceNow Watcher"):
    """Windows pop-up notification (bottom-right corner, also kept in Action Center)."""
    if sys.platform != "win32":
        return
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("'", "''")
    ps = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] | Out-Null; "
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime] | Out-Null; "
        "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; "
        f"$x.LoadXml('<toast scenario=\"reminder\"><visual><binding template=\"ToastGeneric\"><text>{esc(title)}</text><text>{esc(msg)}</text></binding></visual><audio silent=\"true\"/></toast>'); "
        "$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'; "
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($x))"
    )
    try:
        subprocess.Popen(["powershell", "-NoProfile", "-Command", ps],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        print("Toast error:", e)


_audio_q = queue.Queue()
_alert_no = [0]
_current = [None]          # id of the alert that is being read right now
_dismissed = set()         # ids the user dismissed
_speech_proc = [None]


def _audio_worker():
    """Plays queued alert audio one after another, so detection/pop-ups never wait for speech."""
    while True:
        alert_id, msg, sound = _audio_q.get()
        if alert_id in _dismissed:                 # dismissed before its turn
            continue
        _current[0] = alert_id
        _play(msg, sound, alert_id)
        _current[0] = None
        _ui_q.put(("close", alert_id, ""))        # reading is done: its window goes away by itself


threading.Thread(target=_audio_worker, daemon=True).start()


def dismiss_alert(alert_id):
    """Stop THIS alert's sound (now, or when its turn comes). The other alerts are not touched."""
    _dismissed.add(alert_id)
    p = _speech_proc[0]
    if _current[0] == alert_id and p is not None and p.poll() is None:
        p.terminate()
    print(time.strftime("%H:%M:%S"), "alert dismissed")


# ---- small alert window with a Dismiss button (like the room-booking panel)
_ui_q = queue.Queue()
WINDOW_OK = [True]


def _ui_worker():
    """Runs the Tk windows in one thread; alerts arrive through _ui_q. Every alert gets its own small window with
    a Dismiss button; several windows stack above each other (newest at the bottom)."""
    try:
        import tkinter as tk
    except Exception as e:
        print("Alert window not available (using Windows notifications instead):", e)
        WINDOW_OK[0] = False
        return
    root = tk.Tk()
    root.withdraw()
    wins = []          # [(alert_id, window)] oldest first

    def layout():
        y = root.winfo_screenheight() - 70
        for _id, w in reversed(wins):
            w.update_idletasks()
            y -= w.winfo_height() + 8
            w.geometry(f"+{root.winfo_screenwidth() - w.winfo_width() - 20}+{y}")

    def close(alert_id):
        for item in list(wins):
            if item[0] == alert_id:
                wins.remove(item)
                try:
                    item[1].destroy()
                except Exception:
                    pass
        layout()

    def show(alert_id, text):
        w = tk.Toplevel(root)
        w.title("ServiceNow alert")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        tk.Label(w, text="!", font=("Segoe UI", 26, "bold"), fg="#1e6fd9").grid(row=0, column=0, padx=(14, 6), pady=(12, 0), sticky="n")
        tk.Label(w, text=text[:300], wraplength=330, justify="left", font=("Segoe UI", 11)).grid(
            row=0, column=1, padx=(0, 14), pady=(12, 4), sticky="w")

        def do_dismiss():
            dismiss_alert(alert_id)
            close(alert_id)

        tk.Button(w, text="Dismiss", width=14, command=do_dismiss).grid(row=1, column=0, columnspan=2, padx=14, pady=(8, 12))
        w.protocol("WM_DELETE_WINDOW", do_dismiss)      # the X button behaves like Dismiss
        wins.append((alert_id, w))
        layout()
        root.after(60 * 1000, lambda: close(alert_id))   # safety net: gone after 1 minute at the latest

    def poll():
        try:
            while True:
                kind, alert_id, text = _ui_q.get_nowait()
                if kind == "show":
                    show(alert_id, text)
                elif kind == "close":
                    root.after(3000, lambda i=alert_id: close(i))     # a short moment to read it, then gone
        except queue.Empty:
            pass
        root.after(200, poll)

    root.after(200, poll)
    root.mainloop()


threading.Thread(target=_ui_worker, daemon=True).start()


def say(msg, sound=True, extra="", speech=None):
    """Pop-up shows IMMEDIATELY; beeps + speech are queued right behind it (played in order).
    msg + extra = full pop-up text; speech = shorter text to speak (defaults to msg).
"""
    full = msg + (("\n" + extra) if extra else "")
    _alert_no[0] += 1
    alert_id = _alert_no[0]
    if not WINDOW_OK[0]:
        toast(full)          # no Tk window available: fall back to the Windows notification
    if WINDOW_OK[0]:
        _ui_q.put(("show", alert_id, full))
    _audio_q.put((alert_id, speech or msg, sound))


def _play(msg, sound=True, me=None):
    """Beep (optional) + speak msg. Windows: winsound + System.Speech; macOS: afplay + say."""
    try:
        if sys.platform == "win32":
            if sound:
                import winsound
                for freq in (880, 1175):
                    if me in _dismissed:
                        return
                    winsound.Beep(freq, 200)
            if me in _dismissed:      # dismissed during the beeps
                return
            safe = msg.replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Speech; "
                  "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  f"$s.Speak('{safe}')")
            _speech_proc[0] = subprocess.Popen(["powershell", "-NoProfile", "-Command", ps])
            _speech_proc[0].wait()
        else:
            if sound:
                subprocess.run(["afplay", SOUND])
            subprocess.run(["say", msg])
    except Exception as e:
        print("Alert error:", e)


def gogo_counts(incidents):
    c = {"New": 0, "Open": 0, "Awaiting Info": 0}
    for s in incidents.values():
        sl = s.lower()
        if sl.startswith("new"):
            c["New"] += 1
        elif sl == TO_STATE:
            c["Open"] += 1
        elif "awaiting" in sl:
            c["Awaiting Info"] += 1
    return f"Open {c['Open']}, Awaiting Info {c['Awaiting Info']}, New {c['New']}"


_gogo = {"prev": None, "sig": None, "printed": 0.0}


def check_gogo(page):
    """Watch every New / Open / Awaiting Info case of GOGO_ORG (any assignment group).
    Alerts (pop-up + beeps + voice) on a new case or a state change, with assignee and state counts."""
    result = fetch_all(page, max_pages=GOGO_MAX_PAGES, url=GOGO_URL)
    if result is None:
        print("Gogo list could not be read (will retry).")
        return
    count, incidents, details = result
    counts = gogo_counts(incidents)
    if _gogo["prev"] is None:
        try:
            _gogo["prev"] = json.loads(GOGO_STATE_FILE.read_text())["incidents"]
        except Exception:
            pass   # no saved state: first check is a silent baseline
    prev = _gogo["prev"]

    if prev is not None:
        new_cases = [n for n in incidents if n not in prev]
        if new_cases:
            lines = [f"{n} | {incidents[n]} | {who(details.get(n))} | {details.get(n, {}).get('desc', '')}"
                     for n in new_cases]
            first = details.get(new_cases[0], {})
            say(f"Gogo Business Aviation: {len(new_cases)} new case{'s' if len(new_cases) > 1 else ''}, "
                f"{incidents[new_cases[0]]}. {who(first)}. {first.get('desc', '')[:100]}. Now {counts}",
                extra="\n".join(lines[:4]) + f"\n{GOGO_ORG} totals: {counts}",
                speech=f"Gogo Business Aviation: {len(new_cases)} new case{'s' if len(new_cases) > 1 else ''}, "
                       f"{incidents[new_cases[0]]}. {who_short(first)}. Now {counts}")
            print("GOGO NEW:", "; ".join(lines))
        for num, state in incidents.items():
            old = prev.get(num)
            if old and old != state:
                d = details.get(num, {})
                spoken = " ".join(re.sub(r"\D", "", num)[-4:]) or num
                say(f"Gogo Business Aviation case {spoken} changed from {old} to {state}. {who(d)}. "
                    f"{d.get('desc', '')[:100]}. Now {counts}",
                    extra=f"{num}: {d.get('desc', '')}\n{GOGO_ORG} totals: {counts}",
                    speech=f"Gogo Business Aviation case {spoken} changed from {old} to {state}. "
                           f"{who_short(d)}. Now {counts}")
                print(f"GOGO STATE CHANGE: {num}: {old} -> {state} | {who(d)}")

    # Print the Gogo list right away on any change, otherwise every LIST_PRINT_SEC.
    sig = tuple(sorted((n, s, details.get(n, {}).get("assigned_to", "")) for n, s in incidents.items()))
    if sig != _gogo["sig"] or time.time() - _gogo["printed"] >= LIST_PRINT_SEC:
        _gogo["sig"], _gogo["printed"] = sig, time.time()
        print(time.strftime("%H:%M:%S"), f"{GOGO_ORG.upper()} cases: {count} | {counts}")
        for i, (num, state) in enumerate(sorted(incidents.items(), key=lambda kv: (kv[1].lower(), kv[0])), 1):
            d = details.get(num, {})
            print(f"   {i}. {num} | {state} | {d.get('assigned_to') or 'Unassigned'} | "
                  f"{d.get('group') or '-'} | {d.get('desc') or '-'}")

    merged = dict(incidents) if len(incidents) == count else {**(prev or {}), **incidents}
    _gogo["prev"] = merged
    GOGO_STATE_FILE.write_text(json.dumps({"incidents": merged}))


MEMBERS_GROUP = "GX RANOPS"   # group name filter (name contains this) for --members
MEMBERS_CSV = Path.home() / "gxranops_members.csv"


def list_members(page):
    """--members: read the group's member list (sys_user_grmember), print it and save it as CSV."""
    base = LIST_URL.split("/sn_customerservice")[0]
    q = quote(f"group.nameLIKE{MEMBERS_GROUP}", safe="")
    members, first, total = [], 1, None
    while True:
        page.goto(f"{base}/sys_user_grmember_list.do?sysparm_query={q}&sysparm_first_row={first}",
                  wait_until="networkidle", timeout=60000)
        data = None
        for frame in page.frames:
            if frame.locator("table.list_table").count() == 0:
                continue
            m = COUNT_RE.search(frame.locator("body").inner_text(timeout=3000))
            total = int(m.group(1).replace(",", "")) if m else 0
            data = frame.evaluate("""() => {
                const t = document.querySelector('table.list_table');
                const headers = [...t.querySelectorAll('thead th')].map(th => ((th.getAttribute('name')
                    || th.getAttribute('glide_label') || th.innerText || '') + '').trim().toLowerCase());
                const rows = [...t.querySelectorAll('tbody tr.list_row, tbody tr[record_class]')]
                    .map(tr => [...tr.querySelectorAll('td')].map(td => td.innerText.trim()));
                return {headers, rows};
            }""")
            break
        if data is None:
            print("Could not read the members list - log in first (python python_snow.py --login), "
                  "or your account may not be allowed to view group members.")
            return
        h = data["headers"]
        ui = next((i for i, x in enumerate(h) if x in ("user", "user.name", "sys_user")), None)
        gi = next((i for i, x in enumerate(h) if x in ("group", "group.name")), None)
        if ui is None:
            print("User column not found in:", h)
            return
        for cells in data["rows"]:
            if len(cells) > ui and cells[ui]:
                members.append((cells[ui], cells[gi] if gi is not None and gi < len(cells) else ""))
        first += len(data["rows"])
        if not data["rows"] or first > total:
            break
    if not members:
        print("No members found (the group name filter may not match, or you may not have permission).")
        return
    import csv
    members = sorted(set(members))
    with open(MEMBERS_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Member", "Group"])
        w.writerows(members)
    print(f"\n{len(members)} member(s) of groups matching '{MEMBERS_GROUP}':")
    for i, (u, g) in enumerate(members, 1):
        print(f"  {i}. {u} | {g}")
    print("\nSaved to", MEMBERS_CSV)


def load_state():
    try:
        d = json.loads(STATE_FILE.read_text())
        if isinstance(d, dict) and "count" in d and "incidents" in d:
            return d
    except Exception:
        pass
    return None   # missing or old-format state file: start fresh


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--login", action="store_true", help="open browser to log in once")
    ap.add_argument("--members", action="store_true", help="print the GX RANOPS group members and exit")
    args = ap.parse_args()

    with sync_playwright() as p:
        # Visible window: session cookies die when the browser closes, so keep it open.
        ctx = p.chromium.launch_persistent_context(PROFILE_DIR, headless=False, channel=BROWSER_CHANNEL)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()   # tab 1: GX RANOPS
        gogo_page = None                                        # tab 2: Gogo (opened on first use)

        if args.members:
            list_members(page)
            ctx.close()
            return

        if args.login:
            page.goto(LIST_URL)
            input("Log in, confirm the list loads, then press Enter here...")
            ctx.close()
            return

        prev = load_state()   # {"count": int, "incidents": {number: state}}
        warned = False
        last_login_alert, errors_in_row, last_error_alert = 0.0, 0, 0.0
        last_sig, last_print = None, 0.0
        keep_awake()
        while True:
            wait = INTERVAL_SEC
            try:
                # First run: full scan to build a baseline of every case number.
                result = fetch_all(page, max_pages=100000 if prev is None else None)
                if result is None:
                    print("Could not read list. If the window shows a login page, log in there; retrying in 15s.")
                    if time.time() - last_login_alert >= LOGIN_REPEAT_SEC:   # first time, then every 30 min until fixed
                        say("Service Now watcher needs login", sound=False)
                        last_login_alert = time.time()
                    wait = 15
                else:
                    last_login_alert, errors_in_row = 0.0, 0
                    count, incidents, details = result
                    # Print the case list right away when anything changed, otherwise every LIST_PRINT_SEC (5 min).
                    sig = tuple(sorted((n, s, details.get(n, {}).get("assigned_to", "")) for n, s in incidents.items()))
                    if sig != last_sig or time.time() - last_print >= LIST_PRINT_SEC:
                        last_sig, last_print = sig, time.time()
                        print(time.strftime("%H:%M:%S"), "count =", count, "rows =", len(incidents))
                        for i, (num, state) in enumerate(sorted(incidents.items(), key=lambda kv: (kv[1].lower() != TO_STATE, kv[1].lower(), kv[0])), 1):
                            d = details.get(num, {})
                            print(f"   {i}. {num} | {state} | {d.get('assigned_to') or 'Unassigned'} | "
                                  f"{d.get('group') or '-'} | {d.get('desc') or '-'}")
                    if prev:
                        new_cases = [n for n in incidents if n not in prev["incidents"]]
                        watched = [n for n in new_cases
                                   if matches_watch(details.get(n)) and incidents[n].lower() == TO_STATE]
                        if watched:
                            lines = [f"{n}: {who(details.get(n))} - {details.get(n, {}).get('desc', '')}".rstrip(" -")
                                     for n in watched]
                            first = details.get(watched[0], {})
                            say(f"{len(watched)} new case{'s' if len(watched) > 1 else ''}. {who(first)}. "
                                f"{first.get('desc', '')[:100]}",
                                extra="\n".join(lines[:4]),
                                speech=f"{len(watched)} new case{'s' if len(watched) > 1 else ''}. {who_short(first)}")
                            print("NEW:", "; ".join(lines))
                        elif new_cases:
                            print("New case(s) skipped (not Open / not matching WATCH_ASSIGNEE):", ", ".join(new_cases))
                        elif count > prev["count"] and not WATCH_ASSIGNEE:   # can't tell whose case it is
                            say(f"Case count increased from {prev['count']} to {count}")
                        for num, state in incidents.items():
                            old = prev["incidents"].get(num)
                            if not old or old == state:
                                continue
                            if not matches_watch(details.get(num)):
                                print(f"State change skipped (group not '{WATCH_ASSIGNEE}'): {num}: {old} -> {state} | "
                                      f"{details.get(num, {}).get('group') or 'no group column'}")
                                continue
                            to_open = state.lower() == TO_STATE                                  # any state -> Open
                            open_to_await = old.lower() == TO_STATE and FROM_STATE in state.lower()  # Open -> Awaiting User Info
                            to_resolved = "resolved" in state.lower()                            # any state -> Resolved
                            if ALERT_ANY_STATE_CHANGE or to_open or open_to_await or to_resolved:
                                spoken = " ".join(re.sub(r"\D", "", num)[-4:]) or num
                                d = details.get(num, {})
                                say(f"Case {spoken} changed from {old} to {state}. {who(d)}. {d.get('desc', '')[:100]}",
                                    extra=f"{num}: {d.get('desc', '')}".rstrip(": "),
                                    speech=f"Case {spoken} changed from {old} to {state}. {who_short(d)}")
                                print(f"STATE CHANGE: {num}: {old} -> {state} | {who(d)}")
                    # Cases that dropped out of the filtered list (moved to another group, or Resolved/Closed).
                    # Only judged when the whole list was read; the previous list is remembered in "last_seen".
                    full_read = len(incidents) == count
                    last_seen = prev.get("last_seen") if prev else None
                    pending = dict(prev.get("pending", {})) if prev else {}
                    if prev and last_seen is not None and full_read:
                        for n in last_seen:
                            if n not in incidents:
                                pending.setdefault(n, 0)
                    for num in list(pending):
                        if num in incidents:
                            del pending[num]
                            continue
                        info = lookup_case(page, num)
                        if info is None:                      # couldn't read - retry next check
                            pending[num] += 1
                            if pending[num] >= 6:
                                print(f"Gave up looking up {num}")
                                del pending[num]
                            continue
                        del pending[num]
                        gstate, gd = info
                        grp = gd.get("group", "")
                        spoken = " ".join(re.sub(r"\D", "", num)[-4:]) or num
                        desc = gd.get("desc", "")[:100]
                        resolved = "resolved" in gstate.lower()
                        if not gstate and not gd:
                            say(f"Case {spoken} left {WATCH_ASSIGNEE.upper() or 'the list'}. Details not visible",
                                extra=num)
                            print(f"LEFT LIST: {num} (details not visible)")
                        elif WATCH_ASSIGNEE and grp and not matches_watch(gd):
                            say(f"Case {spoken} moved out of {WATCH_ASSIGNEE.upper()} to {grp}"
                                f"{' and is resolved' if resolved else ''}. State {gstate}. {who(gd)}. {desc}",
                                extra=f"{num}: {gd.get('desc', '')}".rstrip(": "),
                                speech=f"Case {spoken} moved out of {WATCH_ASSIGNEE.upper()} to {grp}"
                                       f"{' and is resolved' if resolved else ''}. State {gstate}. {who_short(gd)}")
                            print(f"MOVED OUT: {num} -> {grp} | {gstate} | {who(gd)}")
                        elif resolved:
                            say(f"Case {spoken} resolved. {who(gd)}. {desc}",
                                extra=f"{num}: {gd.get('desc', '')}".rstrip(": "),
                                speech=f"Case {spoken} resolved. {who_short(gd)}")
                            print(f"RESOLVED: {num} | {who(gd)}")
                        else:
                            print(f"Left list (no alert): {num} -> {gstate} | {grp}")
                    if full_read:
                        last_seen = list(incidents)
                    merged = dict(prev["incidents"]) if prev else {}
                    merged.update(incidents)   # keep older rows we didn't re-read this time
                    prev = {"count": count, "incidents": merged, "last_seen": last_seen, "pending": pending}
                    STATE_FILE.write_text(json.dumps(prev))
                    try:
                        if gogo_page is None or gogo_page.is_closed():
                            gogo_page = ctx.new_page()   # separate tab, so the two lists don't reload each other
                        check_gogo(gogo_page)
                    except Exception as e:
                        print("Gogo check error:", e)
            except Exception as e:
                print("Error:", e)
                errors_in_row += 1
                if errors_in_row >= ERROR_ALERT_AFTER and time.time() - last_error_alert >= LOGIN_REPEAT_SEC:
                    last_error_alert = time.time()
                    say("Service Now watcher is not working. Check the Chrome window", sound=True,
                        extra=f"{errors_in_row} checks failed in a row. Last error: {str(e)[:150]}")
            time.sleep(wait)


if __name__ == "__main__":
    main()
