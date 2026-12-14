#!/usr/bin/env bash
# Run against a trusted, administrator-owned directory only.
set -euo pipefail
cd -- "${1:-/opt/recovery}"
umask 077
expected=$(<release.sha256)
[[ $expected =~ ^[a-f0-9]{64}$ ]] || { echo 'Invalid digest' >&2; exit 2; }
staged=$(mktemp .release.XXXXXXXX)
trap 'rm -f -- "$staged"' EXIT
cp -- baseline.txt "$staged"
printf '%s  %s\n' "$expected" "$staged" | sha256sum --check --status || {
    echo 'Refusing corrupt baseline' >&2
    exit 3
}
python3 - "$staged" <<'PYTHON'
from pathlib import Path
import re
import sys
if not re.fullmatch(rb"release-[0-9]+[.][0-9]+[.][0-9]+\n?", Path(sys.argv[1]).read_bytes()):
    sys.exit("Invalid release marker")
PYTHON
chmod 0644 "$staged"
mv -fT -- "$staged" active.txt
echo 'Verified and restored active.txt'
