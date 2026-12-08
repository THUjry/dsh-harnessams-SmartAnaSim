# -*- coding: utf-8 -*-
"""pytest entry: route the scratch directories into tests_workspace/ before any
test module is imported (the test scripts import tests/scratch.py themselves
for their plain-script runs); covers the files pytest itself spools as well."""
import scratch  # noqa: F401
