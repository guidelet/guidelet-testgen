"""Compatibility alias: the adapter moved to ``testgen.infrastructure.oracle.codenet``.

Callers and tests that import or patch the old path get the very same module object.
"""

import sys

from testgen.infrastructure.oracle import codenet as _module

sys.modules[__name__] = _module
