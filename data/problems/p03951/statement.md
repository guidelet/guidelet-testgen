# AtCoder Grand Contest 006 - Prefix and Suffix

- CodeNet ID: `p03951`
- Dataset: `AtCoder`
- Time limit: `2000 ms`
- Memory limit: `262144 KB`

Score : 200 points

## Problem Statement

Snuke is interested in strings that satisfy the following conditions:

- The length of the string is at least N.

- The first N characters equal to the string s.

- The last N characters equal to the string t.

Find the length of the shortest string that satisfies the conditions.

## Constraints

- 1≤N≤100

- The lengths of s and t are both N.

- s and t consist of lowercase English letters.

## Input

The input is given from Standard Input in the following format:
```text
N
s
t
```

## Output

Print the length of the shortest string that satisfies the conditions.

## Sample Input 1
```text
3
abc
cde
```

## Sample Output 1
```text
5
```

The shortest string is abcde.

## Sample Input 2
```text
1
a
z
```

## Sample Output 2
```text
2
```

The shortest string is az.

## Sample Input 3
```text
4
expr
expr
```

## Sample Output 3
```text
4
```

The shortest string is expr.
