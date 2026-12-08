# -*- coding: utf-8 -*-
"""Scratch directories of the python self-tests (the tests_workspace/ root that
tests/helpers.mjs hands the JS suites).

Every directory a self-test creates through tempfile lives under the git-ignored
tests_workspace/ at the repo root, never in the system temp directory (which
the project does not write). Importing this module points tempfile at that
folder, so TemporaryDirectory() and mkdtemp() land there with no per-call dir=
argument. What a run leaves behind stays inside this one folder, which can be
deleted at any time.
"""
import tempfile
from pathlib import Path

TESTS_WORKSPACE = Path(__file__).resolve().parents[1] / "tests_workspace"
TESTS_WORKSPACE.mkdir(parents=True, exist_ok=True)
tempfile.tempdir = str(TESTS_WORKSPACE)
