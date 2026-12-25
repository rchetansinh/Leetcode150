# Remove duplicates while preserving order


def remove_dublicate_preserving_oder(s):
    d = {}
    for char in s:
        d[char] = 1

    return "".join(d.keys())


s = "aaaaabbbb"
print(remove_dublicate_preserving_oder(s))

print(dict.fromkeys(s))