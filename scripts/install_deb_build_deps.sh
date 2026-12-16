#!/usr/bin/env bash
# Shared Debian build environment for the release workflow and CI preflight.
set -euo pipefail

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq \
  devscripts debhelper dh-python python3-all python3-setuptools \
  python3-requests python3-pyqtgraph python3-cryptography python3-pip \
  pybuild-plugin-pyproject
python3 -m pip install --break-system-packages --ignore-installed \
  'setuptools>=77' 'packaging>=24.2' 'PySide6<6.12'
