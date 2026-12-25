dict1 = {'a': 1, 'b': 2}
dict2 = {'b': 3, 'c': 4}

for key, value in dict2.items():
    if key in dict1:
        # Convert existing single value to a list, or append if already a list
        if isinstance(dict1[key], list):
            dict1[key].append(value)
        else:
            dict1[key] = [dict1[key], value]
    else:
        dict1[key] = value
print(dict1)