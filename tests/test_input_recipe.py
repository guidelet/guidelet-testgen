import unittest

from testgen.generation.cases import CaseGenerationService as OllamaCaseGenerator
from testgen.input_recipe import (
    COMPACT_RETRY_INSTRUCTION,
    INPUT_RECIPE_INSTRUCTION,
    MAX_PREDICTED_OUTPUT_CHARS,
    WITNESS_RECIPE_INSTRUCTION,
    expand_input,
    expand_input_field,
)


class InputRecipeTests(unittest.TestCase):
    def test_expands_large_sorted_sequence_with_exact_count(self):
        text = expand_input(["100000 1\n", {"start": -50000, "step": 1, "count": 100000, "separator": " "}, "\n"])
        lines = text.splitlines()
        values = list(map(int, lines[1].split()))
        self.assertEqual(len(values), 100000)
        self.assertEqual((values[0], values[-1]), (-50000, 49999))

    def test_repeated_rows(self):
        self.assertEqual(expand_input(["2\n", {"text": "1 2\n", "repeat": 2}]), "2\n1 2\n1 2\n")

    def test_text_repeat_can_express_an_off_by_one_character_boundary(self):
        text = expand_input([{"text": "a", "repeat": 200001}])
        self.assertEqual(len(text), 200001)

    def test_repeated_text_recipe_matches_fifty_literal_words(self):
        recipe = [
            "1\n",
            {"text": "that ", "repeat": 49},
            "that\n",
        ]
        self.assertEqual(
            expand_input(recipe),
            "1\n" + " ".join(["that"] * 50) + "\n",
        )

    def test_rejects_oversized_invalid_and_executable_recipes(self):
        for part in (
            {"text": "x", "repeat": 10**12},
            {"text": "x" * 100, "repeat": 200000},
            {"code": "print(123)"},
            {"start": 0, "step": 1, "count": True, "separator": " "},
        ):
            with self.subTest(part=str(part)[:50]), self.assertRaises(ValueError):
                expand_input([part])

    def test_normalizes_recipes_and_drops_invalid_case(self):
        rows = OllamaCaseGenerator._valid_rows(
            [
                {"input_parts": ["2\n", {"text": "1 ", "repeat": 2}], "family": "stress"},
                {"input_parts": [{"code": "unsafe"}], "family": "invalid"},
            ],
            10,
        )
        self.assertEqual(rows, [{"input": "2\n1 1 ", "family": "stress"}])

    def test_large_literal_input_is_rejected_but_large_recipe_is_expanded(self):
        literal = "1 " * 1001
        rows = OllamaCaseGenerator._valid_rows(
            [
                {"input": literal, "family": "raw-large"},
                {
                    "input_parts": [{"text": "1 ", "repeat": 1001}],
                    "family": "recipe-large",
                },
            ],
            10,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["family"], "recipe-large")
        self.assertEqual(rows[0]["input"], literal)

    def test_rejects_ambiguous_input_and_input_parts(self):
        rows = OllamaCaseGenerator._valid_rows(
            [
                {
                    "input": "1\n",
                    "input_parts": ["1\n"],
                    "family": "ambiguous",
                }
            ],
            10,
        )
        self.assertEqual(rows, [])

    def test_null_input_does_not_conflict_with_input_parts(self):
        rows = OllamaCaseGenerator._valid_rows(
            [
                {
                    "input": None,
                    "input_parts": ["2\n", {"text": "1 ", "repeat": 2}],
                    "family": "recipe",
                }
            ],
            10,
        )
        self.assertEqual(rows, [{"input": "2\n1 1 ", "family": "recipe"}])

    def test_expands_named_witness_recipe_and_rejects_long_literal(self):
        row = {
            "witness_input_parts": [
                "1000\n",
                {"text": "1000 ", "repeat": 1000},
                "\n",
            ]
        }
        value = expand_input_field(
            row,
            literal_key="witness_input",
            parts_key="witness_input_parts",
        )
        self.assertTrue(value.startswith("1000\n1000 1000 "))
        self.assertEqual(len(value.split()), 1001)
        with self.assertRaisesRegex(ValueError, "use witness_input_parts"):
            expand_input_field(
                {"witness_input": "1 " * 1001},
                literal_key="witness_input",
                parts_key="witness_input_parts",
            )

    def test_discards_long_predicted_outputs_without_rejecting_case(self):
        rows = OllamaCaseGenerator._valid_rows(
            [
                {
                    "input": "100 100 1\n",
                    "family": "constructive",
                    "predicted_expected": "01" * 1000,
                    "predicted_candidate_output": "10" * 1000,
                    "reason_for_difference": "x" * 1000,
                }
            ],
            10,
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["predicted_expected"], "")
        self.assertEqual(rows[0]["predicted_candidate_output"], "")
        self.assertEqual(len(rows[0]["reason_for_difference"]), 500)

    def test_prompt_forbids_materializing_long_predicted_outputs(self):
        self.assertIn("diagnostic snippets", INPUT_RECIPE_INSTRUCTION)
        self.assertIn(
            f"at most {MAX_PREDICTED_OUTPUT_CHARS} characters",
            INPUT_RECIPE_INSTRUCTION,
        )
        self.assertIn("empty string", INPUT_RECIPE_INSTRUCTION)

    def test_recipe_rules_include_text_grid_and_fallback_examples(self):
        for instruction in (
            INPUT_RECIPE_INSTRUCTION,
            COMPACT_RETRY_INSTRUCTION,
            WITNESS_RECIPE_INSTRUCTION,
        ):
            self.assertIn('{"text":"x ","repeat":49}', instruction)
            self.assertNotIn("`that` exactly 50 times", instruction)
            self.assertIn('{"text":".....\\n","repeat":3}', instruction)
            self.assertIn("generate a smaller valid testcase", instruction)
