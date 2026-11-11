"""Compatibility alias: the adapter moved to ``testgen.infrastructure.judges.remote_judge``.

Callers and tests that import or patch the old path get the very same module object.
"""

import sys

from testgen.infrastructure.judges import remote_judge as _module

sys.modules[__name__] = _module
