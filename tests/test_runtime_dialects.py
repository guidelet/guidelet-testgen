import unittest
from pathlib import Path

from testgen.domain import Solution
from testgen.runtime import RuntimeCatalog, atcoder_dialect


def resolve(language: str, dialect: str) -> str:
    solution = Solution("s1", "CodeNet Accepted", language, Path("main.x"), dialect=dialect)
    return RuntimeCatalog().resolve(solution).id


class AtCoderDialectTests(unittest.TestCase):
    def test_raw_atcoder_labels_from_failed_eval_runs_resolve(self):
        # p03543, p03450, p03252, p02788 in ch2-v3-eval50 failed with these labels.
        self.assertEqual(resolve("C++", "C++14 (GCC 5.4.1)"), "cpp14")
        self.assertEqual(resolve("C++", "C++ (GCC 9.2.1)"), "cpp17")
        self.assertEqual(resolve("Python", "Python (3.4.3)"), "python3")
        self.assertEqual(resolve("Java", "Java8 (OpenJDK 1.8.0)"), "java")

    def test_other_atcoder_labels(self):
        cases = {
            ("C++", "C++ (GCC 5.4.1)"): "cpp14",
            ("C++", "C++ (Clang 10.0.0)"): "cpp17",
            ("C++", "C++11 (GCC 4.8.1)"): "cpp11",
            ("C++", "C++17 (GCC 7-32)"): "cpp17",
            ("C++", "GNU C++0x"): "cpp11",
            ("Python", "Python (3.8.2)"): "python3",
            ("Python", "PyPy3 (2.4.0)"): "python3",
            ("Python", "Python (2.7.6)"): "python2",
            ("Python", "PyPy2 (5.6.0)"): "python2",
            ("Java", "Java (OpenJDK 11.0.6)"): "java",
            ("C", "C (GCC 5.4.1)"): "c",
            ("C", "C (Clang 3.8.0)"): "c",
        }
        for (language, dialect), runtime in cases.items():
            with self.subTest(dialect=dialect):
                self.assertEqual(resolve(language, dialect), runtime)

    def test_catalog_dialects_keep_their_meaning(self):
        # "C++" is the C++98 runtime and "Python" is Python 2 in the catalog;
        # normalization must never re-route an exact catalog name.
        self.assertEqual(resolve("C++", "C++"), "cpp98")
        self.assertEqual(resolve("Python", "Python"), "python2")
        self.assertEqual(resolve("C++", "C++17"), "cpp17")

    def test_unknown_dialect_still_fails(self):
        with self.assertRaisesRegex(ValueError, "No runtime for language/dialect"):
            resolve("Rust", "Rust (1.42.0)")
        self.assertEqual(atcoder_dialect("Ruby", "Ruby (2.7.1)"), "Ruby (2.7.1)")


if __name__ == "__main__":
    unittest.main()
