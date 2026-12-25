## validate brackets

# Validate balanced brackets

s = "{[()]}"
#s = "{[(])}"

l = []


def Validate_brackets(s):
    for i in s:
        if i == '(' or i == '{' or i == '[':
            l.append(i)
            print(l)
        else:
            if i == ")":
                if l and l[-1] == '(':
                    l.pop()
                else:
                    return False
            if i == "]":
                if l and l[-1] == '[':
                    l.pop()
                else:
                    return False
            if i =="}":
                if l and l[-1] == '{':
                    l.pop()
                else:
                    return False

    if not l:
        validat = True
    if validat:
        return True
    return False

print(Validate_brackets(s))