# count char or word freq

from collections import Counter


def count_char_word(word):
    #return Counter(word)
    d = {}
    for char in word:
        d[char] = d.get(char, 0) + 1
    return d
print(count_char_word("pragnesha"))