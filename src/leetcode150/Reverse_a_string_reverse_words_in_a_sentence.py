def reverse_words(s):
    for word in s.split():
        print(word)
        yield word[::-1]

if __name__ == '__main__':
    ans = reverse_words(input("Enter a sentence: "))
    print(" ".join(list(ans)))

