# AtCoder Beginner Contest 175 - Rainy Season

- CodeNet ID: `p02582`
- Dataset: `AtCoder`

Score : 100 points

## Problem Statement

We have weather records at AtCoder Town for some consecutive three days. A string of length 3, S, represents the records - if the i-th character is S, it means it was sunny on the i-th day; if that character is R, it means it was rainy on that day.

Find the maximum number of consecutive rainy days in this period.

## Constraints

- |S| = 3

- Each character of S is S or R.

## Input

Input is given from Standard Input in the following format:
```text
S
```

## Output

Print the maximum number of consecutive rainy days in the period.

## Sample Input 1
```text
RRS
```

## Sample Output 1
```text
2
```

We had rain on the 1-st and 2-nd days in the period. Here, the maximum number of consecutive rainy days is 2, so we should print 2.

## Sample Input 2
```text
SSS
```

## Sample Output 2
```text
0
```

It was sunny throughout the period. We had no rainy days, so we should print 0.

## Sample Input 3
```text
RSR
```

## Sample Output 3
```text
1
```

We had rain on the 1-st and 3-rd days - two "streaks" of one rainy day, so we should print 1.
