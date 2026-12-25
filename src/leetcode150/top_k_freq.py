# • Example 1 (Standard):
nums = [1, 1, 1, 2, 2, 3]
k = 2
#	• Output: [1, 2] (because 1 appears 3 times and 2 appears 2 times)

from collections import Counter
import heapq


def top_k_freq_element(nums, k):
    d = Counter(nums)
    l = []
    print(d)
    # Maintains a min-heap of size k -> O(N log k) time
    return heapq.nlargest(k, d.keys(), key=d.get)

    # d = {}
    # for num in nums:
    #     d[num] = d.get(num,0) + 1


print(top_k_freq_element(nums, k))