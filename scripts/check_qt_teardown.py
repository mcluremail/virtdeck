#!/usr/bin/env python3
"""Exercise widget teardown and interpreter shutdown in three fresh processes."""

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
for attempt in range(3):
    print(f"Qt teardown process {attempt + 1}/3", flush=True)
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q",
         "tests/ui/test_runtime_contract.py", "tests/ui/test_theme_engine.py",
         "tests/ui/test_refresh_lifecycle.py"],
        cwd=REPO, env=env, check=True,
    )
