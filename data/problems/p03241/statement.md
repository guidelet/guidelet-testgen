# AtCoder Beginner Contest 112 - Partition

- CodeNet ID: `p03241`
- Dataset: `AtCoder`
- Time limit: `2000 ms`
- Memory limit: `1048576 KB`

Score : 400 points

## Problem Statement

You are given integers N and M.

Consider a sequence a of length N consisting of positive integers such that a_1 + a_2 + ... + a_N = M. Find the maximum possible value of the greatest common divisor of a_1, a_2, ..., a_N.

## Constraints

- All values in input are integers.

- 1 \leq N \leq 10^5

- N \leq M \leq 10^9

## Input

Input is given from Standard Input in the following format:
```text
N M
```

## Output

Print the maximum possible value of the greatest common divisor of a sequence a_1, a_2, ..., a_N that satisfies the condition.

## Sample Input 1
```text
3 14
```

## Sample Output 1
```text
2
```

Consider the sequence (a_1, a_2, a_3) = (2, 4, 8). Their greatest common divisor is 2, and this is the maximum value.

## Sample Input 2
```text
10 123
```

## Sample Output 2
```text
3
```

## Sample Input 3
```text
100000 1000000000
```

## Sample Output 3
```text
10000
```
