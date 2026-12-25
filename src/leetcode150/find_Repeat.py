def findRepeat(two):
    seen = {}
    repeat = []
    for char in two:
        if char not in seen:
            seen[char] = 1
        else:
            repeat.append(char)

    return repeat

print(findRepeat('abcdefgeha'))


# def findRepeat(items):
#     dub, seen = set(), set()
#
#     for char in items:
#         (seen if char not in seen else dub).add(char)
#
#     return "".join(dub)
#
#
# print(findRepeat('abcdefgeha'))