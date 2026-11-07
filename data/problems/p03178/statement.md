# Educational DP Contest - Digit Sum

- CodeNet ID: `p03178`
- Dataset: `AtCoder`
- Time limit: `2000 ms`
- Memory limit: `1048576 KB`

Score : 100 points

## Problem Statement

Find the number of integers between 1 and K (inclusive) satisfying the following condition, modulo 10^9 + 7:

- The sum of the digits in base ten is a multiple of D.

## Constraints

- All values in input are integers.

- 1 \leq K < 10^{10000}

- 1 \leq D \leq 100

## Input

Input is given from Standard Input in the following format:
```text
K
D
```

## Output

Print the number of integers satisfying the condition, modulo 10^9 + 7.

## Sample Input 1
```text
30
4
```

## Sample Output 1
```text
6
```

Those six integers are: 4, 8, 13, 17, 22 and 26.

## Sample Input 2
```text
1000000009
1
```

## Sample Output 2
```text
2
```

Be sure to print the number modulo 10^9 + 7.

## Sample Input 3
```text
98765432109876543210
58
```

## Sample Output 3
```text
635270834
```
