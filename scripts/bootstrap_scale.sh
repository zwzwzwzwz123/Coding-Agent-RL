#!/usr/bin/env bash
# Fresh controller and task environments, independent from legacy runs.
set -euo pipefail
cd "$(dirname "$0")/.."
export MILE_CACHE="${MILE_SCALE_CACHE:-$HOME/.local/share/swe-mile-scale}"
if [[ "$(realpath -m "$MILE_CACHE")" == "$(realpath -m "$HOME/.local/share/swe-mile-lab")" ]]; then
    echo "Use a separate scale cache." >&2
    exit 2
fi
mkdir -p "$MILE_CACHE" logs runs
if [[ ! -d SWE-MILE/.git ]]; then
    git clone https://github.com/CcQunResearch/SWE-MILE.git
    git -C SWE-MILE checkout --detach 346d85233c698227d320e3d14e9fe9df65e223ee
fi
[[ "$(git -C SWE-MILE rev-parse HEAD)" == 346d85233c698227d320e3d14e9fe9df65e223ee ]]
if [[ ! -x "$MILE_CACHE/usr/bin/bwrap" ]] && ! command -v bwrap >/dev/null; then
    (cd "$MILE_CACHE" && apt-get download bubblewrap && dpkg-deb -x bubblewrap*.deb .)
fi
if [[ "${1:-}" != --offline ]]; then
    /usr/bin/python3 -m pip install --target="$MILE_CACHE/tools-deps" --only-binary=:all: -r requirements-controller.txt
    /usr/bin/python3 -m pip install --target="$MILE_CACHE/deps" --only-binary=:all: --no-deps \
        -r requirements-tests.txt -r requirements-scale.txt
else
    export MILE_PREPARE_OFFLINE=1
    shift
fi
export PYTHONPATH="$PWD:$MILE_CACHE/tools-deps:$PWD/SWE-MILE"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
/usr/bin/python3 scripts/prepare_scale.py "$@"
/usr/bin/python3 -m pytest -q tests
