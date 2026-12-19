#!/bin/sh
set -e
cd "$(dirname "$0")"
clang -O2 -o keypost keypost.c -framework ApplicationServices -framework CoreFoundation
chmod +x detector.py
echo "built ./keypost"
