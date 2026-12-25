nums = [2, 7, 11, 15]
target = 9


def two_sum(nums, target):
    seen = {}
    for index in range(len(nums) - 1):
        if target - nums[index] not in seen:
            seen[nums[index]] = index
        else:
            return [index, seen[target-nums[index]]]


print(two_sum(nums, target))