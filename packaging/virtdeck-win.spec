# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for Windows build of VirtDeck.
# Usage: pyinstaller packaging/virtdeck-win.spec --noconfirm
import os
from PyInstaller.utils.hooks import collect_data_files

# SPECPATH is the directory containing this spec file (packaging/).
# Project root is one level up.
_root = os.path.dirname(SPECPATH)

a = Analysis(
    [os.path.join(_root, 'virtdeck', '__main__.py')],
    pathex=[_root],
    binaries=[],
    datas=collect_data_files('virtdeck'),
    hiddenimports=[
        'PySide6.QtCore',
        'PySide6.QtWidgets',
        'PySide6.QtGui',
        'PySide6.QtSvg',
        'proxmoxer',
        'proxmoxer.core',
        'proxmoxer.backends',
        'proxmoxer.backends.https',
        'proxmoxer.backends.local',
        'proxmoxer.backends.command_base',
        'proxmoxer.backends.openssh',
        'proxmoxer.backends.ssh_paramiko',
        'proxmoxer.tools',
        'proxmoxer.tools.tasks',
        'proxmoxer.tools.files',
        'keyring',
        'keyring.core',
        'keyring.backend',
        'keyring.backends',
        'keyring.backends.Windows',
        'keyring.backends.SecretService',
        'keyring.backends.chainer',
        'keyring.backends.fail',
        'keyring.backends.kwallet',
        'keyring.backends.libsecret',
        'keyring.backends.null',
        'keyring.util',
        'keyring.util.platform_',
        'keyring.errors',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=['pyqtgraph.opengl', 'OpenGL'],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='virtdeck',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=os.path.join(_root, 'packaging', 'virtdeck.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='virtdeck',
)
