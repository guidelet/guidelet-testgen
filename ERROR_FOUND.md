# Errors Found

## 2026-10-21 — Multiple-answer problems are evaluated with an exact TOKEN checker

Status: Fixed in `Standard_v1` (pending full 50-problem rerun)

Severity: High. Valid accepted solutions are rejected, reference certification
can fail completely, and a degraded official-sample suite can report misleading
oracle metrics.

### Affected runs

- Retry batch: `output/retries/ollama-20261021-190921`
- Confirmed problems: `cf1003b`, `cf1004b`
- Likely affected and requiring a problem-local checker: `cf1006b`

### Symptoms

`cf1003b`:

- All five generated reference candidates compiled.
- None passed exact comparison against all official sample outputs.
- Several candidates produced different but potentially valid constructive
  strings, for example `0011` instead of the sample output `1100`.
- The pipeline fell back to three official samples and labelled the result
  `degraded`.
- Oracle result on that fallback suite: TPR `7/20 = 0.35`, TNR `20/20 = 1.0`.

`cf1004b`:

- All four generated reference candidates compiled.
- Every candidate produced `01010` and `010101` for the two official samples,
  instead of the sample outputs `01100` and `110010`.
- These alternating strings are optimal: for every requested interval they
  maximize `number_of_zeroes * number_of_ones`. They are valid alternative
  answers, but the TOKEN checker rejected them.
- The pipeline fell back to two official samples and labelled the result
  `degraded`.
- Oracle result on that fallback suite: TPR `0/20 = 0.0`, TNR `20/20 = 1.0`.
  Rejecting every accepted oracle solution confirms that the output semantics,
  rather than the generated algorithms, are the primary failure.

### Root cause

Both problem directories configure:

```json
{
  "kind": "TOKEN"
}
```

However, both statements permit multiple correct outputs:

- `cf1003b`: any binary string satisfying the requested counts and transition
  count is accepted.
- `cf1004b`: if multiple optimal flower arrangements exist, any may be printed.

The TOKEN checker compares the candidate output with the non-canonical sample
output. It therefore treats a different valid construction as wrong.

### Original pipeline gap

The pipeline could execute a trusted problem-local `PYTHON_SCRIPT` checker, but
could not generate and certify one. The LLM-generated test model could only
recommend checker semantics.

The heuristic in `testgen/problem.py::requires_input_aware_checker` also misses
wording used by these problems, including:

- `any binary string satisfying conditions`
- `if there are multiple answers, print any`
- `if there are many possible answers, you may print any of them`

### Why the degraded fallback is not sufficient

The resilience path worked mechanically: it preserved official samples, locked
the suite, ran the oracle, returned exit code zero, and labelled the result
`degraded`. But an official expected output is not a canonical oracle for a
multiple-answer problem. Reusing it with TOKEN comparison preserves testcase
files while still producing invalid verdicts.

### Implemented fix

1. Added the typed `GENERATE_CHECKER` LLM task. It is routed to the default
   Ollama model, not the fine-tuned testcase model.
2. LLM checker source is statically restricted, cannot read the non-canonical
   `expected` output, and runs in a fresh isolated Python process with timeout.
   Imports, files, network, subprocesses, reflection, dynamic execution and
   private attributes/names are blocked. Unused decorative imports are removed.
3. A checker is activated only after accepting every official output twice and
   rejecting malformed/extra-token probes. Up to three generation attempts are
   allowed with rejection feedback.
4. If checker certification still fails, only official samples are returned as
   `degraded`; generation stops and oracle evaluation is skipped with
   `skipped_uncertified_checker`, avoiding misleading TOKEN-based metrics.
5. Generated checker source and certification are saved under `generated/` and
   restored for `--resume-oracle`.
6. Extended multiple-answer wording detection and added safety, timeout, retry,
   and alternative-output tests.

### Smoke verification

- `cf1003b`: checker certified on the first attempt and accepted valid
  alternatives `0011`, `001011`, and `00101010` for the three samples.
- `cf1004b`: checker certified on the first attempt and accepted alternative
  optimal outputs `01010` and `010101`.
- Full test suite: 225 passed, 1 skipped, 35 subtests passed.

### Acceptance criteria

- Official outputs and alternative valid outputs are accepted.
- Invalid or suboptimal outputs are rejected.
- Reference certification no longer fails solely because output differs from
  the sample.
- Oracle TPR no longer collapses due to exact-output comparison.
- The suite remains locked before oracle evaluation.

## 2026-10-22 — Coverage evidence contract caused systemic false degradation

Status: Fixed on `test`; pending rerun and merge into `Standard`

Severity: High. In `output/hard-50-20261022-140923`, all 33 non-failed
problems were degraded and every one reported zero coverage, including many
problems with perfect LLM and oracle TPR/TNR.

### Root cause

The generation prompt requested `coverage_evidence`, but the transport contract
only required a top-level `cases` array. Gemma frequently returned
`coverage_tags` without evidence, or returned evidence as a plain string.
Generation counted those inputs toward its accepted-case quota. Certification
then correctly removed unsupported tags, but top-up did not run because the case
quota was already full. Consequently coverage stayed at zero until the iteration
limit even when the testcase suite itself was strong.

### A/B experiment

Branch `test`, run `output/coverage-repair-ab`, without external oracle:

- `p00254`: coverage `0/7 -> 7/7`; `degraded -> succeeded`; LLM TPR/TNR
  remained `1.0/1.0`.
- `p00114`: coverage `0/6 -> 5/6`; all critical obligations covered; LLM
  TPR/TNR remained `1.0/1.0`.
- `p00223`: coverage `0/9 -> 8/9`; all critical obligations covered; LLM
  TPR/TNR remained `1.0/1.0`.

This confirms that zero coverage was primarily a metadata/control-loop defect,
not evidence that all generated testcase suites were ineffective.

### Additional defects exposed by the experiment

1. **Nullable input conflicts with a valid recipe.** Gemma returned a valid
   `input_parts` recipe together with `"input": null`. The parser treated the
   mere presence of `input` as an ambiguous two-representation response and
   discarded the entire testcase. This prevented `p00223` from exercising its
   valid 50-by-50 grid boundary.
2. **A short excerpt cannot prove a global input property.** The `p00114`
   testcase really contained 50 datasets plus the terminator, but the model used
   `... (repeated 50 times) ...` as evidence. The placeholder was correctly
   rejected because it was not present verbatim. Requiring one short excerpt is
   structurally insufficient for line count, token count, or total-size
   obligations.
3. **Repair calls consume additional quota.** A repair is batched per generation
   response, not per testcase, but a three-iteration run with top-ups can still
   add several short LLM requests. This is bounded and observable but should be
   considered when sizing Ollama quota.
4. **Semantic linkage remains partly model-judged.** The pipeline can verify that
   an excerpt exists and that a structured input fact is numerically true. It
   cannot generically prove that the verified fact is sufficient for an
   arbitrary natural-language coverage obligation; the rationale remains an LLM
   claim. Validator acceptance and reference consensus still protect testcase
   validity and expected output independently.
5. **Large recipes were normalized twice in the first repair prototype.** The
   first pass correctly expanded `input_parts` and removed the recipe. A second
   `_valid_rows` pass then saw the expanded payload as an oversized literal and
   discarded it. This regression affected stress cases such as the valid 50x50
   grid generated for `p00223`; generation now normalizes each response exactly
   once before evidence repair and merging.

### Implemented correction

1. Run one bounded, metadata-only repair when a generated coverage claim lacks
   usable evidence. The repair cannot modify stdin.
2. Continue rejecting hallucinated excerpts and incorrect structured facts.
3. Treat `input: null` as absent when a valid `input_parts` recipe is present;
   continue rejecting two non-null input representations.
4. Support locally verified `input_fact` evidence for global properties:
   `nonempty_line_count`, `token_count`, `character_count`,
   `first_nonempty_line`, and `last_nonempty_line`.
5. Include the exact available facts in the repair prompt so the model references
   deterministic measurements instead of inventing placeholders.
6. Merge already-normalized rows directly so large recipe-based inputs survive
   evidence repair and still reach validator/reference certification.

### Acceptance criteria

- A missing or malformed evidence field no longer silently turns all coverage
  into zero.
- Evidence repair never changes the generated input.
- `input_parts` plus `input: null` expands normally; two real representations
  remain invalid.
- Structured facts count only when their type and value exactly match a local
  recomputation from stdin.
- The three-problem rerun preserves LLM TPR/TNR while eliminating the two
  remaining coverage false negatives.

### Final rerun observations

Run `output/coverage-repair-ab-v2` and focused retry
`output/coverage-repair-p00223-v3` exposed two independent upstream/model
failure modes. They do not invalidate the deterministic coverage fixes, but
they can still make an individual end-to-end run degraded or slow:

- `p00114` stopped before testcase generation because only 1/5 wrong candidates
  could be certified after all replacement rounds. One replacement request also
  held the pipeline for several minutes. This run therefore could not exercise
  the new global-count evidence path.
- On the focused `p00223` retry, Gemma emitted JavaScript expressions such as
  `"0 ".repeat(49)` inside supposed JSON. Its syntax retry then materialized a
  34k-character grid instead of using the required declarative recipe, and both
  baseline and top-up exhausted JSON parsing retries. The run was stopped during
  iteration 2 because no generated testcase plan had survived parsing.

These cases should remain visibly degraded rather than be relabelled successful.
Future hardening should enforce the nested testcase schema at the provider
boundary and use a shorter timeout/budget for optional mutant replacement and
top-up calls. The current change deliberately does not convert invalid JSON or
uncertified mutants into trusted data.
