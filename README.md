# Leetcode150

Python solutions to common LeetCode-style and interview practice problems.

## Setup

Requires Python 3.14+ and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run python src/leetcode150/<file>.py
```

All solutions live in `src/leetcode150/`. "n/a" means there is no direct LeetCode problem (classic interview question).

## Strings

| File | Problem | Link |
|---|---|---|
| `anagrams.py` | Valid Anagram | [LeetCode 242](https://leetcode.com/problems/valid-anagram/) |
| `group_anagram.py` | Group Anagrams | [LeetCode 49](https://leetcode.com/problems/group-anagrams/) |
| `check_palindrom.py` | Valid Palindrome | [LeetCode 125](https://leetcode.com/problems/valid-palindrome/) |
| `compress_string.py` | String Compression | [LeetCode 443](https://leetcode.com/problems/string-compression/) |
| `first_non_repeating.py` | First Unique Character in a String | [LeetCode 387](https://leetcode.com/problems/first-unique-character-in-a-string/) |
| `logest_common_prefix.py` | Longest Common Prefix | [LeetCode 14](https://leetcode.com/problems/longest-common-prefix/) |
| `logest_substring.py` | Longest Substring Without Repeating Characters | [LeetCode 3](https://leetcode.com/problems/longest-substring-without-repeating-characters/) |
| `valide_bracket.py` | Valid Parentheses | [LeetCode 20](https://leetcode.com/problems/valid-parentheses/) |
| `Reverse_a_string_reverse_words_in_a_sentence.py` | Reverse Words in a String III | [LeetCode 557](https://leetcode.com/problems/reverse-words-in-a-string-iii/) |
| `char_word_count.py` | Character frequency count | n/a |
| `remove_dub_preseving_oder.py` | Remove duplicates, keep order | n/a |

## Arrays & Lists

| File | Problem | Link |
|---|---|---|
| `tew_sum.py` | Two Sum | [LeetCode 1](https://leetcode.com/problems/two-sum/) |
| `merge_two_sorted_arr.py` | Merge Sorted Array | [LeetCode 88](https://leetcode.com/problems/merge-sorted-array/) |
| `product_except_self.py` | Product of Array Except Self | [LeetCode 238](https://leetcode.com/problems/product-of-array-except-self/) |
| `rotete_arr.py` | Rotate Array | [LeetCode 189](https://leetcode.com/problems/rotate-array/) |
| `top_k_freq.py` | Top K Frequent Elements | [LeetCode 347](https://leetcode.com/problems/top-k-frequent-elements/) |
| `find_Repeat.py` | Contains Duplicate (variant: return the repeats) | [LeetCode 217](https://leetcode.com/problems/contains-duplicate/) |
| `flatten_list.py` | Flatten Nested List Iterator (related) | [LeetCode 341](https://leetcode.com/problems/flatten-nested-list-iterator/) |
| `second_lagest.py` | Second largest element | n/a |

## Dicts & Misc

| File | Problem | Link |
|---|---|---|
| `invert_dict.py` | Invert a dict (value -> list of keys) | n/a |
| `merge_dict.py` | Merge dicts, combining clashing values into a list | n/a |
| `compostion.py` | Composition (HAS-A) vs inheritance | n/a |
| `pipline.py` | Pipeline of callable steps | n/a |
| `Service_now_tracker.py`, `../../python_snow.py` | ServiceNow case watcher / alerts | n/a |
| `python_practice.ipynb` | Practice notebook | n/a |

---

## Logic explained

### Strings

**anagrams.py** – Two words are anagrams if they have the same letters with the same counts. Build a letter-to-count map for each word and compare the maps (a length check first rejects obvious mismatches). Simplest form: `Counter(a) == Counter(b)`. *Note: the current loops only set each letter to 1 and never increment, so counts aren't compared yet.*

**group_anagram.py** – Anagrams become identical when their letters are sorted (`eat`, `tea`, `ate` -> `aet`). Use the sorted letters as a dictionary key and append each word to that key's list. The dict values are the groups. Time O(n·k log k).

**check_palindrom.py** – Two pointers, one at each end, moving inward. If the characters at the two pointers ever differ, it's not a palindrome. If the pointers meet without a mismatch, it is. Time O(n), space O(1). *Note: `return True` is indented inside the `while` loop, so it returns after one comparison. It should be dedented to after the loop.*

**compress_string.py** – Run-length encoding (`aaabbccc` -> `a3b2c3`). Walk the string with a `left` pointer at the start of the current run and a `right` pointer scanning ahead. When the character changes, write `char + count` and start a new run. Return the original string if the compressed one isn't shorter. *Note: the count starts at 0, so each first run is one short; it should start at 1.*

**first_non_repeating.py** – Two passes. Pass 1 counts every character. Pass 2 walks the string in order and returns the first character whose count is 1. Time O(n). *Note: it iterates the dict, which keeps insertion order, so it works, but iterating the string is clearer.*

**logest_common_prefix.py** – Take the first word as the candidate prefix. For each position in it, check that every other word has the same character at that position. At the first mismatch (or when a word is too short), return the prefix up to that position.

**logest_substring.py** – Sliding window. `right` extends the window one character at a time. `seen` stores the last index of every character. If the current character was already seen inside the window (`seen[char] >= left`), move `left` just past that previous occurrence. Track the max window size. Time O(n).

**valide_bracket.py** – Stack. Push every opening bracket. For a closing bracket, the top of the stack must be its matching opener, so pop it; otherwise return False. At the end the stack must be empty. *Note: the stack `l` is global, so it leaks between calls. Make it local.*

**Reverse_a_string_reverse_words_in_a_sentence.py** – Split the sentence into words, reverse each word with `word[::-1]`, and join them back with spaces. Word order stays the same. It's a generator, so words are produced lazily.

**char_word_count.py** – Frequency map: for each character, `d[char] = d.get(char, 0) + 1`. `Counter(word)` does the same in one line.

**remove_dub_preseving_oder.py** – Dicts keep insertion order and keys are unique. Add each character as a key, then join the keys. `dict.fromkeys(s)` does this in one call.

### Arrays & Lists

**tew_sum.py** – One pass with a hash map of `value -> index`. For each number, check whether `target - number` was already seen. If so, return the two indexes. Otherwise store the number. Time O(n). *Note: `range(len(nums) - 1)` skips the last element, and the check and the store use different keys. Store `seen[nums[i]] = i` after checking `target - nums[i] in seen`, and loop over all of `nums`.*

**merge_two_sorted_arr.py** – Two pointers, one per list. Repeatedly append the smaller front element and advance that pointer. When one list runs out, append the rest of the other. Time O(n+m). *Note: the loop condition uses `len - 1`, so it stops one element early. The `extend` calls happen to cover the gap here, but `<=` against `len` is the correct bound.*

**product_except_self.py** – No division. Pass 1 (left to right) stores in `res[i]` the product of everything to the left of `i`. Pass 2 (right to left) multiplies `res[i]` by the product of everything to the right. Time O(n), extra space O(1) besides the output.

**rotete_arr.py** – Rotate right by `k` using slicing: `nums[-k:] + nums[:-k]`. First reduce `k %= n` so `k` larger than the length works. Note this returns a new list rather than rotating in place.

**top_k_freq.py** – Count with `Counter`, then `heapq.nlargest(k, keys, key=count)` picks the `k` most frequent. Time O(n log k).

**find_Repeat.py** – Walk the items with a `seen` map. The first time an item is seen, record it. Any later time, add it to the `repeat` list. Returns the repeated items.

**flatten_list.py** – Recursive generator. For each item, if it's a list, `yield from flatten(item)` to go deeper. Otherwise yield the item. `list(flatten(data))` collects the flat result.

**second_lagest.py** – Single pass tracking `first` and `second` largest. A new maximum pushes the old `first` down into `second`. A number strictly between the two replaces `second`. Duplicates of the max are ignored. Time O(n), space O(1).

### Dicts & Misc

**invert_dict.py** – Group keys by value. For each `(key, value)`, use the value as the new key and append the old key to its list (creating the list on first sight).

**merge_dict.py** – Merge `dict2` into `dict1`. On a key clash, turn the value into a list and append the new value. Otherwise just copy the key over.

**compostion.py** – Composition ("has-a"). `Car` receives a power unit (`Engine` or `ElectricMotor`) and delegates `start()` to it. This lets you swap behaviour without subclassing.

**pipline.py** – A `Pipeline` holds an ordered list of functions. `run(data)` feeds the output of each step into the next. It supports `add` (chainable), `len`, iteration, indexing/slicing and a readable `repr`.

**Service_now_tracker.py / python_snow.py** – Polls a ServiceNow case list on an interval, compares it with the previous snapshot, and raises a pop-up, beeps and a spoken alert on new cases, state changes, or cases leaving the watched group. The module docstring at the top of each file has the full details.
