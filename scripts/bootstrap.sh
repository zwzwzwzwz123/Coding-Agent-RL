#!/usr/bin/env bash
# Linux/WSL controller and isolated Python 3.10 task environment
set -euo pipefail
cd "$(dirname "$0")/.."
cache="${MILE_CACHE:-$HOME/.local/share/swe-mile-lab}"
mkdir -p "$cache" logs runs
if [[ ! -d SWE-MILE/.git ]]; then
    git clone https://github.com/CcQunResearch/SWE-MILE.git
    git -C SWE-MILE checkout --detach 346d85233c698227d320e3d14e9fe9df65e223ee
fi
[[ "$(git -C SWE-MILE rev-parse HEAD)" == 346d85233c698227d320e3d14e9fe9df65e223ee ]]
if [[ ! -x "$cache/usr/bin/bwrap" ]] && ! command -v bwrap >/dev/null; then
    (cd "$cache" && apt-get download bubblewrap && dpkg-deb -x bubblewrap*.deb .)
fi
/usr/bin/python3 -m pip install --target="$cache/tools-deps" --only-binary=:all: -r requirements-controller.txt
/usr/bin/python3 -m pip install --target="$cache/deps" --only-binary=:all: --no-deps -r requirements-tests.txt
export PYTHONPATH="$cache/tools-deps:$PWD/SWE-MILE"
/usr/bin/python3 -m mile.prepare --candidates configs/split-v1.json --output data/eligible.json
/usr/bin/python3 -m mile.prepare --candidates configs/split-extra.json --output data/extra-eligible.json
/usr/bin/python3 - <<'PY'
import json
from pathlib import Path
for source,expected in [("data/eligible.json","configs/split-v1.json"),("data/extra-eligible.json","configs/split-extra.json")]:
    if json.loads(Path(source).read_text()) != json.loads(Path(expected).read_text()):
        raise SystemExit(f"Some tasks in {expected} failed qualification. Inspect data/qualification before training.")
PY
/usr/bin/python3 -m pytest -q tests
