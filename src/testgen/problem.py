"""Statement sample parsing and checker requirements."""
import re
import textwrap
import unicodedata


def _normalized_heading(value: str) -> str:
    # Unicode decomposition removes combining accents but Vietnamese đ is a
    # distinct letter, so normalize it explicitly for ASCII keyword matching.
    decomposed = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    without_accents = "".join(
        character for character in decomposed
        if not unicodedata.combining(character)
    )
    return " ".join(without_accents.split())


def _sample_block_kind(label: str) -> str | None:
    normalized = _normalized_heading(label)
    # Check output first because "Output for the Sample Input" contains both words.
    if "output" in normalized or "dau ra" in normalized or "ket qua" in normalized:
        return "output"
    if "input" in normalized or "dau vao" in normalized or "du lieu vao" in normalized:
        return "input"
    return None


def _has_sample_section(markdown: str) -> bool:
    for heading in re.findall(r"(?m)^\s*#{1,6}\s+([^\r\n]+)", markdown):
        normalized = _normalized_heading(heading)
        if any(marker in normalized for marker in ("sample", "example", "vi du")):
            return True
    return False


def samples(markdown: str) -> list[tuple[str, str]]:
    """Extract ordered sample pairs from common English and Vietnamese Markdown."""
    found: list[tuple[str, str]] = []
    pending: str | None = None
    lines = markdown.splitlines()
    index = 0
    while index < len(lines):
        if not lines[index].lstrip().startswith("```"):
            index += 1
            continue
        closing = index + 1
        while closing < len(lines) and not lines[closing].lstrip().startswith("```"):
            closing += 1
        if closing >= len(lines):
            break
        label_index = index - 1
        while label_index >= 0 and not lines[label_index].strip():
            label_index -= 1
        label_line = lines[label_index].strip() if label_index >= 0 else ""
        label_line = re.sub(r"^[-+*]\s+", "", label_line)
        heading = re.fullmatch(r"#{2,6}\s+(.+)", label_line)
        bold = re.fullmatch(r"\*\*([^*]+)\*\*", label_line)
        label = heading.group(1) if heading else bold.group(1) if bold else ""
        kind = _sample_block_kind(label)
        body = textwrap.dedent("\n".join(lines[index + 1:closing])).rstrip() + "\n"
        if kind == "input":
            pending = body
        elif kind == "output" and pending is not None:
            found.append((pending, body))
            pending = None
        index = closing + 1
    return found


def requires_input_aware_checker(markdown: str) -> bool:
    """Best-effort guard for constructive/multiple-answer problem statements."""
    normalized = " ".join(markdown.lower().split())
    indicators = (
        r"\bany one of them is acceptable\b",
        r"\bany (?:valid|one) (?:answer|output|solution) (?:is|will be) accepted\b",
        r"\boutput any (?:valid )?(?:answer|output|solution|one)\b",
        r"\bprint any (?:valid )?(?:answer|output|solution|one)\b",
        r"\bmore than one .{0,100}\bacceptable\b",
        r"\bif there are multiple valid .{0,80}\byou may output any of them\b",
        r"\bany .{0,40}\bsatisfying (?:the )?(?:conditions|requirements)\b",
        r"\bif there are multiple answers?,? (?:you may )?print any\b",
        r"\bif there are many possible answers?,? (?:you may )?print any\b",
    )
    return any(re.search(pattern, normalized) for pattern in indicators)


