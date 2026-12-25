# Longest substring without repeating characters

s = "abcabcbb"


def lognest_sub_string_without_repeating_char(string: str):
    seen = {}
    left = 0
    max_len = 0
    for right, char in enumerate(string):
        if char in seen and seen[char] >= left:
            left = seen[char] + 1
        seen[char] = right  # index update
        max_len = max(right - left + 1, max_len)

    return max_len, string[left:right]


print(lognest_sub_string_without_repeating_char(s))