words = ["eat", "tea", "tan", "ate", "nat", "bat"]
# • Output: [["eat", "tea", "ate"], ["tan", "nat"], ["bat"]]

from collections import defaultdict


def group_anagram(words):
    #groups: defaultdict[tuple[str, ...], list[str]] = defaultdict(list)
    groups = defaultdict(list)
    for word in words:
        key = tuple(sorted(word))
        groups[key].append(word)

    print(groups)
    return list(groups.values())


print(group_anagram(words))