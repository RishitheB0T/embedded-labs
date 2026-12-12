#!/usr/bin/env bash
# install_tools.sh - install everything the labs need, on Ubuntu or Debian. Run it once.
#
#   ./scripts/install_tools.sh
#   source .venv/bin/activate      in each new terminal, before the Python labs
#
# What gets installed:
#   build-essential  gcc + make (the C compiler and the build tool)
#   can-utils        candump, cansend, canplayer, isotpsend... (the "Swiss army knife" for CAN)
#   iproute2         the "ip" command that creates vcan0
#   .venv            a private Python folder with cantools, python-can, can-isotp, udsoncan
#                    (Java analogy: a project-local Maven repository, so nothing clashes system-wide)
set -eu
cd "$(dirname "$0")/.."
sudo apt-get update
sudo apt-get install -y build-essential can-utils iproute2 python3-venv python3-pip
# vcan lives in the "extra" kernel modules on Ubuntu. Not every kernel has this package (WSL2 has not).
sudo apt-get install -y "linux-modules-extra-$(uname -r)" 2>/dev/null || \
  echo "note: no linux-modules-extra package for kernel $(uname -r); setup_vcan.sh will tell you if vcan is missing"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
echo
echo "Done. Next:"
echo "  make && make test                 build everything and run the checks that need no bus"
echo "  sudo ./scripts/setup_vcan.sh      create vcan0"
echo "  source .venv/bin/activate"
echo "  ./scripts/test_vcan.sh            run every lab on vcan0"
