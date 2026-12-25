# • Example 1 (Standard):
nums = [12, 35, 1, 10, 34, 1]


# • Output: 34


def find_2nd_lergest(nums):
    # # with sorting
    # nums = list(set(nums))
    # nums.sort(reverse=False)
    # print(nums[-2])

    # without sorting
    # nums = set(nums)
    # m = max(nums)
    # nums.remove(m)
    # print(max(nums))

    if len(nums) < 2:
        return None

    first = float("-inf")
    second = float("-inf")

    for num in nums:
        if num > first:
            second = first
            first = num
        else:
            if first > num > second:
                second = num
    return second


print(find_2nd_lergest(nums))
