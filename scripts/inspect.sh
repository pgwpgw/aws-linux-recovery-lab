#!/usr/bin/env bash
# A one-worker incident drill. All modifications are confined to a new temp dir.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)
pid=
cleanup() {
    if [[ -n $pid ]]; then
        kill "$pid" 2>/dev/null || true
        wait "$pid" 2>/dev/null || true
    fi
    rm -rf -- "$tmp"
}
trap cleanup EXIT
cp linux/release.txt "$tmp/baseline.txt"
cp linux/release.sha256 "$tmp/release.sha256"
bash linux/restore.sh "$tmp"
python3 -I -B linux/server.py --port 0 --directory "$tmp" > "$tmp/server.out" 2> "$tmp/server.err" &
pid=$!
for ((attempt=0; attempt<100; attempt++)); do
    if grep -Eq '^listening [0-9]+$' "$tmp/server.out"; then break; fi
    sleep 0.05
done
read -r label port < "$tmp/server.out" || { cat "$tmp/server.err" >&2; exit 1; }
[[ $label == listening && $port =~ ^[0-9]+$ ]]
probe() {
    local path=$1 expected=$2 code
    code=$(curl --noproxy '*' -sS --max-time 3 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port$path")
    printf '%-8s %s\n' "$path" "$code"
    [[ $code == "$expected" ]]
}
echo '1. Healthy'
probe /readyz 200
printf 'damaged\n' > "$tmp/active.txt"
echo '2. Active file damaged'
probe /livez 200
probe /readyz 503
probe / 503
(cd "$tmp" && stat -c '%n mode=%a owner=%U' active.txt && sha256sum active.txt baseline.txt)
echo '3. Atomic restore'
bash linux/restore.sh "$tmp"
kill -0 "$pid"
probe /readyz 200
probe / 200
echo 'PASS same worker recovered'
