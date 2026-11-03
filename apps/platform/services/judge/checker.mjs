function normalizedLines(value) {
  return value.replaceAll("\r\n", "\n").replaceAll("\r", "\n").replace(/\s+$/u, "");
}

export function checkOutput(actual, expected, checkerType = "token") {
  if (checkerType === "exact") {
    return normalizedLines(actual) === normalizedLines(expected);
  }
  const tokens = (value) => value.trim().split(/\s+/u).filter(Boolean);
  const left = tokens(actual);
  const right = tokens(expected);
  return left.length === right.length && left.every((token, index) => token === right[index]);
}
