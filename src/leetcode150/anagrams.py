from collections import Counter

print(Counter("pragnesh"))
print(Counter("pragnesh"))

def anagrams(one,two):
    if len(one) != len(two):
        return False
    dict_one = {}
    for char in one:
        if char not in dict_one:
            dict_one[char] = 1
            continue
    dict_two = {}
    for char in two:
        if char not in dict_two:
            dict_two[char] = 1
            continue
    print(dict_one)
    print(dict_two)
    print(dict_one == dict_two)

anagrams('pragnesh','pragnesh')