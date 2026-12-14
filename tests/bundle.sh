#!/usr/bin/env bash
# Exercise exactly the bytes that the bootstrap module gives to the launch template.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
tf_dir=infra/modules/bootstrap
# Terraform console prints a JSON-compatible quoted string of base64.
printf '%s\n' 'base64encode(local.script)' |
    terraform -chdir="$tf_dir" console -var='source_dir=../../../linux' |
    python3 -c 'import base64, json, sys; sys.stdout.buffer.write(base64.b64decode(json.load(sys.stdin),validate=True))' > "$tmp/install.sh"
test "$(wc -c < "$tmp/install.sh")" -le 16384
bash -n "$tmp/install.sh"
# shellcheck disable=SC2016  # Match the literal parameter expansion in the rendered script.
grep -Fxq 'root=${DESTDIR:-}' "$tmp/install.sh"
if (( EUID == 0 )); then
    echo 'Use an unprivileged user for staging.' >&2
    exit 1
fi
for pass in 1 2; do
    DESTDIR="$tmp/root" bash "$tmp/install.sh"
    for f in server.py restore.sh; do
        cmp "linux/$f" "$tmp/root/opt/recovery/$f"
    done
    cmp linux/release.txt "$tmp/root/opt/recovery/active.txt"
    cmp linux/recovery.service "$tmp/root/etc/systemd/system/recovery.service"
    echo "PASS packaged files and restore (run $pass)"
done
echo "Raw user data bytes: $(wc -c < "$tmp/install.sh")"

# A version-shaped string must still match the reviewed digest.
cp -R linux "$tmp/changed"
printf 'release-1.0.1\n' > "$tmp/changed/release.txt"
if terraform -chdir="$tf_dir" plan -lock=false -no-color -input=false \
    -var="source_dir=$tmp/changed" > "$tmp/result" 2>&1; then
    echo 'Unexpectedly accepted a different release.' >&2
    exit 1
fi
grep -q 'Release digest differs' "$tmp/result"
echo 'PASS unapproved release-1.0.1 blocked'
