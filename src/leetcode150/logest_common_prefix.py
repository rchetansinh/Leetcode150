# Find the longest common prefix

# • Input: ["flower", "flow", "flight"] → Output: "fl"
# • Input: ["dog", "racecar", "car"] → Output: ""
# • Input: ["interspecies", "interstellar", "interstate"] → Output: "inters"


# find min len

l = ["flower", "flow", "flight"]


def loggest_common_prefix(l):
    first_word = l[0]
    for index, char in enumerate(first_word):
        for word in l[1:]:
            if index >= len(word) or word[index] != char:
                return first_word[:index]

    return first_word


print(loggest_common_prefix(l))