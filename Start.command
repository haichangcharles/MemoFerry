#!/bin/bash
set -eu
cd "$(dirname "$0")"
for reader in python3.12 python3.13 python3.14 python3; do
  if command -v "$reader" >/dev/null && "$reader" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    exec "$reader" -I start_studio.py "$@"
  fi
done
echo 'Install Python 3.12 or newer from python.org, then reopen this launcher.'
exit 1
