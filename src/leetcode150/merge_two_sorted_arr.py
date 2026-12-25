# Input and Output Example

# Input:
list1 = [1, 3, 5, 7]
list2 = [2, 3, 6, 8, 9]


# • Output:
# • [1, 2, 3, 3, 5, 6, 7, 8, 9]

def merge_sorted_arr(list1, list2):
    l1 = len(list1) - 1
    l2 = len(list2) - 1
    p1 = 0
    p2 = 0

    list3 = []

    while p1 < l1 and p2 < l2:

        if list1[p1] <= list2[p2]:
            list3.append(list1[p1])
            p1 += 1
        elif list1[p1] >= list2[p2]:
            list3.append(list2[p2])
            p2 += 1

    list3.extend(list1[p1:])
    list3.extend(list2[p2:])

    return list3

print(merge_sorted_arr(list1,list2))