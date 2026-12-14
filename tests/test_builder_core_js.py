"""Runs the Modular Builder page-logic tests (node --test). Skipped when Node is not installed."""
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
JS_TESTS = REPO / "modular_builder" / "tests_js" / "builder_core.test.mjs"


@pytest.mark.skipif(shutil.which("node") is None, reason="node not on PATH")
def test_builder_core_js():
    proc = subprocess.run(["node", "--test", str(JS_TESTS)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", cwd=REPO)
    assert proc.returncode == 0, proc.stdout[-4000:] + proc.stderr[-2000:]
