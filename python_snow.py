"""Poll a ServiceNow case list every 30 seconds (INTERVAL_SEC) (Windows; also works on macOS) and alert with a
pop-up notification, two beeps and a spoken message. Only cases whose Assignment group contains
WATCH_ASSIGNEE ("gxranops") are alerted. Alerts fire when:
  1. a NEW case appears in the list in the 'Open' state, or
  2. an existing case moves to 'Open' from any other state, from 'Open' to 'Awaiting User Info',
     or to 'Resolved' (set ALERT_ANY_STATE_CHANGE = True to alert on every state change instead), or
  3. a case drops out of the list: it is looked up (without the filter) and you are alerted if it was
     moved out of the assignment group, or is now Resolved.
Each alert includes who the case is assigned to ("Unassigned" if empty) and its short description.
A spoken + pop-up "needs login" alert fires once if the ServiceNow session expires (retries every 15s;
the saved state is kept, so changes made while logged out are still reported after you log in).
The case-count-increase alert is only used when WATCH_ASSIGNEE is "".

The extra WATCHES (Gogo Business Aviation, Business Aviation unit) also alert with pop-up + beeps + voice on:
a new case, a state change, and a case LEAVING the watch's list (Resolved / Closed / moved).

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
GOGO_MAX_PAGES = 10                               # pages (rows per page as set in the list view) to read
# Third filter: every case whose Business Unit is Business Aviation (e.g. reseller orgs like Satcom 1).
# IMPORTANT: verify the field name. In ServiceNow build the filter (Business Unit is Business Aviation),
# right-click the last breadcrumb -> Copy query, and paste it here (keep the state part).
BU_QUERY = ("assignment_groupDYNAMICd6435e965f510100a9ad2572f2b47744"
            "^stateIN1,10,18^u_business_unitINbusiness_aviation")
_BASE = LIST_URL.split("?")[0]
WATCHES = [   # each entry is polled every cycle, with its own saved state and its own alerts
    {"name": "Gogo Business Aviation", "label": GOGO_ORG.upper(),
     "query": f"stateIN1,10,18^u_contact_organizationLIKE{GOGO_ORG}",
     "file": Path.home() / ".snow_watch_gogo_state.json"},
    {"name": "Business Aviation unit", "label": "BUSINESS UNIT: BUSINESS AVIATION",
     "query": BU_QUERY,
     "file": Path.home() / ".snow_watch_bu_state.json"},
]
for _w in WATCHES:
    _w["url"] = _BASE + "?sysparm_query=" + quote(_w["query"], safe="") + "&sysparm_view=case"
    _w.update(prev=None, sig=None, printed=0.0, last_seen=None, pending=[])
SOUND = "/System/Library/Sounds/Glass.aiff"

WATCH_ASSIGNEE = "gxranops"   # only alert for cases whose Assignment group contains this ("" = all cases)
ALERT_ANY_STATE_CHANGE = False  # True: alert on ANY state change; False: only when a case moves to TO_STATE (Open)
FROM_STATE = "awaiting"  # substring match, case-insensitive (e.g. 'Awaiting User Info')
TO_STATE = "open"         # exact match, case-insensitive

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
            if gi is None:   # looser match: any header containing both 'assignment' and 'group'
                gi = next((i for i, h in enumerate(headers) if "assignment" in h and "group" in h), None)
            di = col("short_description")
            oi = col("u_contact_organization", "contact_organization", "contact_organisation")
            if gi is None and not getattr(read_list, "warned_group", False):
                read_list.warned_group = True   # print once, not on every poll
                print("NOTE: 'Assignment group' column not in this list view, so alerts are NOT filtered by group. "
                      "Add it via gear icon -> Personalize List if you want the gxranops filter.")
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
    if not d.get("group"):   # group column missing/empty: can't tell, so don't suppress the alert
        return True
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


def _audio_worker():
    """Plays queued alert audio one after another, so detection/pop-ups never wait for speech."""
    while True:
        msg, sound = _audio_q.get()
        _play(msg, sound)


threading.Thread(target=_audio_worker, daemon=True).start()


def say(msg, sound=True, extra="", speech=None):
    """Pop-up shows IMMEDIATELY; beeps + speech are queued right behind it (played in order).
    msg + extra = full pop-up text; speech = shorter text to speak (defaults to msg)."""
    toast(msg + (("\n" + extra) if extra else ""))
    _audio_q.put((speech or msg, sound))


def _play(msg, sound=True):
    """Beep (optional) + speak msg. Windows: winsound + System.Speech; macOS: afplay + say."""
    try:
        if sys.platform == "win32":
            if sound:
                import winsound
                for freq in (880, 1175):
                    winsound.Beep(freq, 200)
            safe = msg.replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Speech; "
                  "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  f"$s.Speak('{safe}')")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=False)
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


def check_watch(page, w):
    """Watch every New / Open / Awaiting Info case matching watch `w` (any assignment group).
    Alerts (pop-up + beeps + voice) on a new case, a state change, or a case leaving the list."""
    name, label = w["name"], w["label"]
    result = fetch_all(page, max_pages=GOGO_MAX_PAGES, url=w["url"])
    if result is None:
        print(f"{name} list could not be read (will retry).")
        return
    count, incidents, details = result
    counts = gogo_counts(incidents)

    if w["prev"] is None:
        try:
            saved = json.loads(w["file"].read_text())
            w["prev"] = saved["incidents"]
            w["last_seen"] = saved.get("last_seen")
            w["pending"] = saved.get("pending", [])
        except Exception:
            pass   # no saved state: first check is a silent baseline
    prev = w["prev"]
    full_read = len(incidents) == count

    if prev is not None:
        new_cases = [n for n in incidents if n not in prev]
        if new_cases:
            lines = [f"{n} | {incidents[n]} | {who(details.get(n))} | {details.get(n, {}).get('desc', '')}"
                     for n in new_cases]
            first = details.get(new_cases[0], {})
            plural = "s" if len(new_cases) > 1 else ""
            say(f"{name}: {len(new_cases)} new case{plural}, {incidents[new_cases[0]]}. "
                f"{who(first)}. {first.get('desc', '')[:100]}. Now {counts}",
                extra="\n".join(lines[:4]) + f"\n{label} totals: {counts}",
                speech=f"{name}: {len(new_cases)} new case{plural}, "
                       f"{incidents[new_cases[0]]}. {who_short(first)}. Now {counts}")
            print(f"{name.upper()} NEW:", "; ".join(lines))
        for num, state in incidents.items():
            old = prev.get(num)
            if old and old != state:
                d = details.get(num, {})
                spoken = " ".join(re.sub(r"\D", "", num)[-4:]) or num
                say(f"{name} case {spoken} changed from {old} to {state}. {who(d)}. "
                    f"{d.get('desc', '')[:100]}. Now {counts}",
                    extra=f"{num}: {d.get('desc', '')}\n{label} totals: {counts}",
                    speech=f"{name} case {spoken} changed from {old} to {state}. "
                           f"{who_short(d)}. Now {counts}")
                print(f"{name.upper()} STATE CHANGE: {num}: {old} -> {state} | {who(d)}")

    # --- Cases that dropped out of this watch's list (Resolved / Closed / moved) ---
    pending = set(w.get("pending") or [])
    if full_read and w.get("last_seen") is not None:
        pending |= {n for n in w["last_seen"] if n not in incidents}
    pending -= set(incidents)
    for num in sorted(pending):
        info = lookup_case(page, num)
        if info is None:          # couldn't read the page, retry next cycle
            continue
        pending.discard(num)
        gstate, gd = info
        spoken = " ".join(re.sub(r"\D", "", num)[-4:]) or num
        desc = gd.get("desc", "")[:100]
        status = gstate or "not visible"
        say(f"{name} case {spoken} left the list. Now {status}. {who(gd)}. {desc}",
            extra=f"{num}: {gd.get('desc', '')}\n{label} totals: {counts}",
            speech=f"{name} case {spoken} left the list. Now {status}. {who_short(gd)}")
        print(f"{name.upper()} LEFT LIST: {num} -> {status} | {who(gd)}")
        if prev is not None:
            prev.pop(num, None)

    # Print the list right away on any change, otherwise every LIST_PRINT_SEC.
    sig = tuple(sorted((n, s, details.get(n, {}).get("assigned_to", "")) for n, s in incidents.items()))
    if sig != w["sig"] or time.time() - w["printed"] >= LIST_PRINT_SEC:
        w["sig"], w["printed"] = sig, time.time()
        print(time.strftime("%H:%M:%S"), f"{label} cases: {count} | {counts}")
        for i, (num, state) in enumerate(sorted(incidents.items(), key=lambda kv: (kv[1].lower(), kv[0])), 1):
            d = details.get(num, {})
            print(f"   {i}. {num} | {state} | {d.get('assigned_to') or 'Unassigned'} | "
                  f"{d.get('group') or '-'} | {d.get('desc') or '-'}")

    merged = dict(incidents) if full_read else {**(prev or {}), **incidents}
    w["prev"] = merged
    w["pending"] = sorted(pending)
    if full_read:
        w["last_seen"] = list(incidents)
    w["file"].write_text(json.dumps({"incidents": merged, "last_seen": w.get("last_seen"),
                                     "pending": w["pending"]}))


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
    args = ap.parse_args()

    with sync_playwright() as p:
        # Visible window: session cookies die when the browser closes, so keep it open.
        ctx = p.chromium.launch_persistent_context(PROFILE_DIR, headless=False, channel=BROWSER_CHANNEL)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        if args.login:
            page.goto(LIST_URL)
            input("Log in, confirm the list loads, then press Enter here...")
            ctx.close()
            return

        prev = load_state()   # {"count": int, "incidents": {number: state}}
        warned = False
        last_sig, last_print = None, 0.0
        while True:
            wait = INTERVAL_SEC
            try:
                # First run: full scan to build a baseline of every case number.
                result = fetch_all(page, max_pages=100000 if prev is None else None)
                if result is None:
                    print("Could not read list. If the window shows a login page, log in there; retrying in 15s.")
                    if not warned:
                        say("Service Now watcher needs login", sound=False)
                        warned = True
                    wait = 15
                else:
                    warned = False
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
                    for w in WATCHES:
                        try:
                            check_watch(page, w)
                        except Exception as e:
                            print(f"{w['name']} check error:", e)
            except Exception as e:
                print("Error:", e)
            time.sleep(wait)

if __name__ == "__main__":
    main()
