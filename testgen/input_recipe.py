"""Bounded declarative expansion of large test inputs; never executes code."""

MAX_INPUT_CHARS = 2_000_000
MAX_ITEMS = 200_000
MAX_REPEAT = MAX_INPUT_CHARS
MAX_LITERAL_INPUT_CHARS = 2_000
MAX_PREDICTED_OUTPUT_CHARS = 256
MAX_CASE_EXPLANATION_CHARS = 500

RECIPE_PARTS_PROTOCOL = (
    " RECIPE PROTOCOL -- decide the representation before writing JSON: "
    "(1) Estimate the fully expanded stdin length. If it can exceed 2000 "
    "characters, a literal input is forbidden. "
    "(2) Replace every exactly repeated token, word, row, or block with "
    "{\"text\":string,\"repeat\":integer}; repeat concatenates the text "
    "exactly, without adding a separator, so spaces and newlines belong in text. "
    "For a line containing the neutral token `x` exactly 50 times use "
    "input_parts=[\"1\\n\",{\"text\":\"x \",\"repeat\":49},\"x\\n\"], "
    "not 50 literal copies and not an invented `loop` key. "
    "For three identical five-column grid rows use "
    "input_parts=[\"3 5\\n\",{\"text\":\".....\\n\",\"repeat\":3},"
    "\"0 0\\n\"]. For a 500x500 uniform grid, write one 500-character row "
    "once and repeat that row 500 times; never write 500 rows. "
    "(3) Replace arithmetic integer runs with "
    "{\"start\":integer,\"step\":integer,\"count\":integer,"
    "\"separator\":string}. "
    "(4) Compose headers, repeated blocks, sequences, separators, and terminators "
    "as consecutive input_parts. Use JSON escapes such as \\n inside strings. "
    "(5) If a large proposed input cannot be expressed compactly with these "
    "parts, generate a smaller valid testcase instead. Never materialize it. "
)

INPUT_RECIPE_INSTRUCTION = (
    RECIPE_PARTS_PROTOCOL
    + f" Every testcase MUST use input_parts, including short inputs; a short "
    "stdin is represented as a one-element string array. Never return an input "
    "field. For inputs that may exceed "
    f"{MAX_LITERAL_INPUT_CHARS} characters, compact repeated or sequential data "
    "inside input_parts. The array is concatenated locally. Each "
    "part is a literal string, {text:string,repeat:integer}, or "
    "{start:integer,step:integer,count:integer,separator:string}. A sequence "
    "joins count integers start+i*step using separator (no trailing separator). "
    "Example: input_parts=[\"100000 1\\n\",{\"start\":1,\"step\":1,"
    "\"count\":100000,\"separator\":\" \"},\"\\n\"]. At most 200000 "
    "numeric items per sequence part, up to 2000000 repetitions for a text "
    "part, and 2000000 expanded characters overall. Match declared lengths, "
    "bounds, ordering and uniqueness exactly. Never write ellipses, comments, "
    "or thousands of literal numbers in input. predicted_expected and "
    "predicted_candidate_output are diagnostic snippets, not judge answers: "
    f"each must be at most {MAX_PREDICTED_OUTPUT_CHARS} characters. If the "
    "predicted output would be longer, return an empty string for that field "
    "and describe only its compact shape in reason_for_difference. Never "
    "enumerate a long constructive output. All other case fields remain "
    "required. Keep explanations to one short sentence."
)


SEMANTIC_PROBE_RECIPE_INSTRUCTION = (
    RECIPE_PARTS_PROTOCOL
    + " Every semantic_probes item MUST contain input_parts, rule, and "
    "expected_valid. Never return an input field. Even a short probe uses a "
    "one-element input_parts string array. Use input_parts with "
    "literal strings, {text:string,repeat:integer}, or "
    "{start:integer,step:integer,count:integer,separator:string}. Even when "
    "testing a length or maximum-size boundary, never write a Python "
    "expression such as string multiplication or concatenation inside JSON; "
    "encode that repetition with {text,repeat}. The pipeline expands the "
    "recipe locally before executing the validator. Every array element must "
    "itself be valid JSON and string values use ordinary JSON quotes. Never "
    "place a backslash before the opening or closing quote of an array item. "
    "repeat is at most 2000000 and sequence count is at most 200000. The total "
    "expanded stdin is still limited to 2000000 characters."
)


SEMANTIC_PROBE_JSON_REMINDER = (
    "FINAL JSON CHECK: Inspect semantic_probes silently before answering. In "
    "input_parts every item must begin with either a normal double quote or an "
    "object brace, never a backslash. Each repeat must be <= 2000000 and each "
    "sequence count <= 200000. Emit one complete JSON object, then stop."
)


REPAIR_WITNESS_OUTPUT_CONTRACT = (
    "OUTPUT CONTRACT: Return exactly one JSON object with key witnesses. Each "
    "witness item must contain exactly solution_id and candidates; do not put "
    "reason, reasoning, input, or input_parts directly on the witness item. "
    "Each candidate must contain reasoning and exactly one of input or "
    "input_parts. reasoning must be exactly one short sentence of at most 160 "
    "characters. State only why the input distinguishes the mutant; do not "
    "show analysis, trial-and-error, self-correction, or alternative inputs. "
    "If the mutant appears equivalent within the stated constraints, stop "
    "searching and return the smallest valid fallback input once, with the "
    "reasoning sentence `Likely equivalent; fallback probe for execution.` "
    "Use only the field name reasoning; never use reason. Plan silently: never "
    "put analysis outside the JSON or after its closing brace. Before emitting, "
    "replace any reasoning longer than 160 characters with one short sentence. "
    "Do not add any other fields. Emit one complete JSON object, then stop. "
)


COMPACT_RETRY_INSTRUCTION = (
    "The previous testcase response was invalid, oversized, truncated, or "
    "repetitive. Discard it completely and regenerate the requested JSON from "
    "the original task. "
    + RECIPE_PARTS_PROTOCOL
    + " Use compact input recipes: any stdin longer than 2000 "
    "characters MUST be represented only by input_parts with repeat or numeric "
    "sequence objects. Every testcase must use input_parts and must not contain "
    "an input field. Never enumerate long arrays, never use ellipses, and keep explanations to one short "
    "sentence. Never materialize long predicted outputs: predicted_expected and "
    f"predicted_candidate_output must each be at most {MAX_PREDICTED_OUTPUT_CHARS} "
    "characters, or an empty string when the real output is longer. Return one "
    "complete JSON object only, without Markdown."
)


WITNESS_RECIPE_INSTRUCTION = (
    RECIPE_PARTS_PROTOCOL
    + f" Keep each literal witness stdin at most {MAX_LITERAL_INPUT_CHARS} "
    "characters. Prefer the smallest counterexample. When a witness must be "
    "larger, omit input and return input_parts using the same safe recipe "
    "grammar: literal strings, {text:string,repeat:integer}, or "
    "{start:integer,step:integer,count:integer,separator:string}. Never return "
    "both input and input_parts, never enumerate a long array, and never use "
    "ellipses or executable code. The pipeline expands recipes locally."
)


MUTANT_WITNESS_RECIPE_INSTRUCTION = (
    RECIPE_PARTS_PROTOCOL.replace("input_parts", "witness_input_parts")
    + f" Prefer a small witness_input of at most {MAX_LITERAL_INPUT_CHARS} "
    "characters. If a larger mutant witness is genuinely required, omit "
    "witness_input and return witness_input_parts using literal strings, "
    "{text:string,repeat:integer}, or "
    "{start:integer,step:integer,count:integer,separator:string}. Never return "
    "both fields and never enumerate thousands of values; recipes are expanded "
    "locally after JSON parsing."
)


COMPACT_WITNESS_RETRY_INSTRUCTION = (
    "The previous mutant/witness response was invalid, oversized, truncated, "
    "or repetitive. Discard it completely and regenerate the original request. "
    + RECIPE_PARTS_PROTOCOL
    + " "
    "Prefer the smallest valid counterexample. A stdin longer than 2000 "
    "characters MUST use input_parts (for witness candidate rows) or "
    "witness_input_parts (for mutant rows), with repeat or numeric sequence "
    "objects. Omit the corresponding literal input field. Never enumerate long "
    "arrays, never return both literal and recipe fields, and never use ellipses. "
    "For mutant generation, return only the requested code_edits unless the "
    "original request explicitly requires source_code. Keep metadata to one "
    "short sentence and return one complete JSON object without Markdown."
)


def expand_input(parts: object) -> str:
    if not isinstance(parts, list) or not 1 <= len(parts) <= 64:
        raise ValueError("input_parts must contain 1..64 parts")
    chunks = []
    remaining = MAX_INPUT_CHARS
    for part in parts:
        if isinstance(part, str):
            value = part
        elif isinstance(part, dict) and set(part) == {"text", "repeat"}:
            text, count = part["text"], part["repeat"]
            if (not isinstance(text, str) or type(count) is not int
                    or not 0 <= count <= MAX_REPEAT
                    or len(text) * count > remaining):
                raise ValueError("invalid repeated input part")
            value = text * count
        elif isinstance(part, dict) and set(part) == {"start", "step", "count", "separator"}:
            start, step, count = part["start"], part["step"], part["count"]
            separator = part["separator"]
            if (any(type(item) is not int for item in (start, step, count))
                    or not 0 <= count <= MAX_ITEMS
                    or abs(start) > 10**18 or abs(step) > 10**18
                    or not isinstance(separator, str) or len(separator) > 16):
                raise ValueError("invalid sequence input part")
            longest = max(len(str(start)), len(str(start + max(0, count - 1) * step)))
            if count * longest + max(0, count - 1) * len(separator) > remaining:
                raise ValueError("expanded input exceeds size limit")
            value = separator.join(str(start + index * step) for index in range(count))
        else:
            raise ValueError("unknown input part")
        remaining -= len(value)
        if remaining < 0:
            raise ValueError("expanded input exceeds size limit")
        chunks.append(value)
    return "".join(chunks)


def expand_input_field(
    row: dict,
    *,
    literal_key: str = "input",
    parts_key: str = "input_parts",
    allow_empty: bool = False,
) -> str:
    """Normalize one exclusive literal-or-recipe stdin field."""
    has_literal = literal_key in row
    has_parts = parts_key in row
    if has_literal and has_parts:
        raise ValueError(f"return exactly one of {literal_key} or {parts_key}")
    if has_parts:
        value = expand_input(row[parts_key])
    elif has_literal and isinstance(row[literal_key], str):
        value = row[literal_key]
        if len(value) > MAX_LITERAL_INPUT_CHARS:
            raise ValueError(
                f"literal {literal_key} exceeds {MAX_LITERAL_INPUT_CHARS} characters; "
                f"use {parts_key}"
            )
    else:
        raise ValueError(f"missing string {literal_key} or recipe {parts_key}")
    if not allow_empty and not value.strip():
        raise ValueError(f"{literal_key} must not be empty")
    return value
