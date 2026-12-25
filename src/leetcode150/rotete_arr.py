nums = [1, 2, 3, 4, 5, 6, 7]
k = 3


# • Output: [5, 6, 7, 1, 2, 3, 4]


def rotate_list_by_kth(nums, k):
    n = len(nums)
    if n == 0:
        return

    k %= n  # Handle k >= n (and k == 0)
    if k == 0:
        return

    return nums[-k:] + nums[:-k]


print(rotate_list_by_kth(nums, k))