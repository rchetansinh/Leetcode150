# Compress string (aaabbccc → a3b2)

def compress_string(s):
    count = 0
    left = 0
    new = ""
    for right in range(1,len(s)):
        if s[left] == s[right]:
            count += 1
        else:
            new += s[left] + str(count)
            left = right
            count = 1

    new += s[left] + str(count)
    return new if len(new) < len(s) else s


#s = 'aaabbccc'
s = 'abc'
print(compress_string(s))