def product_except_self(nums: list[int]) -> list[int]:
    n = len(nums)
    res = [1] * n

    # Pass 1: Multiply prefix products from the left
    prefix = 1
    for i in range(n):
        res[i] = prefix
        prefix *= nums[i]

    # Pass 2: Multiply suffix products from the right
    suffix = 1
    for i in range(n - 1, -1, -1):
        res[i] *= suffix
        suffix *= nums[i]

    return res

nums = [1, 2, 3, 4]
print(product_except_self(nums))
