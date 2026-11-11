"""Compatibility alias: the adapter moved to ``testgen.infrastructure.llm.chatgpt``.

Callers and tests that import or patch the old path get the very same module object.
"""

import sys

from testgen.infrastructure.llm import chatgpt as _module

sys.modules[__name__] = _module
