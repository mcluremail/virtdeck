#!/usr/bin/env python3
"""Install a built wheel and check its resources outside the source checkout.

Dependencies must already be installed. The isolated child explicitly imports
from the target directory, so an editable source install cannot mask omissions.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

SMOKE = """
import sys
from pathlib import Path
target = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(target))
import virtdeck
assert Path(virtdeck.__file__).resolve().is_relative_to(target)
from PySide6.QtWidgets import QApplication
from virtdeck.ui import brand
from virtdeck.ui.console.page import build_console_html
app = QApplication([])
for variant in ('light', 'dark'):
    assert not brand.make_logo_icon(64, variant).isNull()
    assert not brand.lockup_pixmap(22, variant).isNull()
    for state in brand.TRAY_STATES:
        for compact in (False, True):
            assert not brand.tray_icon(state, variant, compact).isNull()
for variant in brand.MARK_VARIANTS:
    assert not brand.render_pixmap(64, variant).isNull()
root = Path(virtdeck.__file__).parent
assert (root / 'ui/i18n/ru.json').is_file()
assert (root / 'ui/icons_pack/manifest.json').is_file()
assert (root / 'ui/console/novnc/core/rfb.js').is_file()
assert 'new RFB(' in build_console_html(5900, 'FAKE')
print('Installed wheel: brand, tray, translations, icon pack and noVNC assets OK')
"""


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--tree":
        root = Path(sys.argv[2]).resolve()
        init_files = list(root.rglob("virtdeck/__init__.py"))
        if len(init_files) != 1:
            raise SystemExit(f"Expected one installed package in {root}")
        with tempfile.TemporaryDirectory(prefix="virtdeck-package-") as directory:
            env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
                       XDG_CONFIG_HOME=directory, APPDATA=directory)
            subprocess.run([sys.executable, "-I", "-c", SMOKE,
                            str(init_files[0].parent.parent)],
                           cwd=directory, env=env, check=True)
        return
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "dist").resolve()
    wheels = sorted(path.glob("*.whl")) if path.is_dir() else [path]
    if len(wheels) != 1:
        raise SystemExit(f"Expected one wheel, found {len(wheels)} in {path}")
    with tempfile.TemporaryDirectory(prefix="virtdeck-wheel-") as directory:
        target = Path(directory) / "installed"
        subprocess.run(
            [sys.executable, "-m", "pip", "install", "--no-deps", "--target",
             str(target), str(wheels[0])], check=True,
        )
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen",
                   XDG_CONFIG_HOME=str(Path(directory) / "config"),
                   APPDATA=str(Path(directory) / "config"))
        subprocess.run([sys.executable, "-I", "-c", SMOKE, str(target)],
                       cwd=directory, env=env, check=True)


if __name__ == "__main__":
    main()
