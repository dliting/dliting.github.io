---
slug: size-t-traps
title: "Watch Out for size_t Traps"
date: 2024-02-06
series: C/C++ Programming
lang: en
source:
  site: CSDN
  url: https://blog.csdn.net/DLite/article/details/136062422
  date: 2024-02-06
translated: 2026-12-23
---

In C++, `size_t` is typically defined as `unsigned long` and is often recommended for representing container sizes and positions. But note that in many cases a signed integer is needed to represent a size or position — such as -1. Two common examples follow.

## Binary search

```cpp
int search(const int A[], size_t start, size_t end, const int v)
{
    if (end < start)
        return -1;

    int m = start + (end - start) / 2;

    if (A[m] == v)
        return m;
    else if (A[m] > v)
        return search(A, start, m - 1, v);  // when m == 0, size_t underflows
    else
        return search(A, m + 1, end, v);
}
```

Note that in the program above, when m = 0, `m - 1` is negative and falls outside the range of size_t, so the program goes wrong.

## Quicksort

```cpp
void sort(int A[NUM_ITEMS], size_t start, size_t end)
{
    if (end - start < 1)
        return;

    int left = start, right = end;
    int key = A[left];

    while (left < right)
    {
        while (left < right && A[right] >= key)
            right--;
        A[left] = A[right];

        while (left < right && A[left] <= key)
            left++;
        A[right] = A[left];
    }
    A[left] = key;

    sort(A, start, left - 1); // when left == 0, left - 1 underflows
    sort(A, left + 1, end);
}
```

Likewise, in the program above, when left = 0, `left - 1` is negative and again falls outside the range of size_t.

Both programs work correctly once size_t is changed to int. So we should not use size_t unthinkingly for sizes and positions; in particular, pay attention to whether a boundary condition can go negative.
