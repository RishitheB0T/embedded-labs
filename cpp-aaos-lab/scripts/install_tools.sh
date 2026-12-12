#!/usr/bin/env bash
# install_tools.sh - everything this module needs, on Ubuntu 22.04 or 24.04 (also in WSL2).
#   bash scripts/install_tools.sh
set -euo pipefail
sudo apt-get update
sudo apt-get install -y \
  build-essential cmake ninja-build gdb valgrind \
  clang-tidy cppcheck libgtest-dev \
  openjdk-21-jdk-headless python3
echo
g++ --version | head -1
cmake --version | head -1
gdb --version | head -1
valgrind --version
clang-tidy --version | grep -i version | head -1
cppcheck --version
javac -version 2>&1 | grep -v '^Picked up'
