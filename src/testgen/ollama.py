"""Compatibility imports for the original public API."""

import urllib.request

from testgen.generation.cases import CaseGenerationService as OllamaCaseGenerator
from testgen.generation.solutions import SolutionGenerationService as OllamaSolutionGenerator
from testgen.infrastructure.llm.ollama import (
    OllamaClient,
    _escape_json_string_controls,
    _json_candidates,
    _parse_json_locally,
    _remove_json_trailing_commas,
)

# Why: tests patch ``testgen.ollama.urllib.request.urlopen``, so the module stays reachable here.
__all__ = [
    "OllamaCaseGenerator",
    "OllamaClient",
    "OllamaSolutionGenerator",
    "_escape_json_string_controls",
    "_json_candidates",
    "_parse_json_locally",
    "_remove_json_trailing_commas",
    "urllib",
]
