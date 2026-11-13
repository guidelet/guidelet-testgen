# AtCoder Beginner Contest 161 - Division or Subtraction

- CodeNet ID: `p02722`
- Dataset: `AtCoder`
- Time limit: `2000 ms`
- Memory limit: `1048576 KB`

Score : 600 points

## Problem Statement

Given is a positive integer N.

We will choose an integer K between 2 and N (inclusive), then we will repeat the operation below until N becomes less than K.

- Operation: if K divides N, replace N with N/K; otherwise, replace N with N-K.

In how many choices of K will N become 1 in the end?

## Constraints

- 2 \leq N \leq 10^{12}

- N is an integer.

## Input

Input is given from Standard Input in the following format:
```text
N
```

## Output

Print the number of choices of K in which N becomes 1 in the end.

## Sample Input 1
```text
6
```

## Sample Output 1
```text
3
```

There are three choices of K in which N becomes 1 in the end: 2, 5, and 6.

In each of these choices, N will change as follows:

- When K=2: 6 \to 3 \to 1

- When K=5: 6 \to 1

- When K=6: 6 \to 1

## Sample Input 2
```text
3141
```

## Sample Output 2
```text
13
```

## Sample Input 3
```text
314159265358
```

## Sample Output 3
```text
9
```
