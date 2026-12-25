roles = {
    "alice": "admin",
    "bob": "editor",
    "charlie": "admin",
    "dave": "viewer",
    "eve": "editor",
}

# {
#     "admin": ["alice", "charlie"],
#     "editor": ["bob", "eve"],
#     "viewer": ["dave"],
# }

d = {}
for key, val in roles.items():

    if val not in d:
        d[val] = [key]
    else:
        d[val].append(key)

print(d)



