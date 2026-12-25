def first_non_repeating_char(sentence):
    d = {}

    for char in sentence:
        d[char] = d.get(char, 0) + 1

    for key, val in d.items():
        if val == 1:
            return key
    return None


print(first_non_repeating_char('aabbcc'))  # Output: 'w'