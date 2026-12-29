#!/usr/bin/env bash
set -eu
root=$(cd -- "$(dirname -- "$0")" && pwd -P)
if [[ -n ${LIVE2D_PYTHON:-} ]]; then
    python_bin=$LIVE2D_PYTHON
elif [[ -n ${VIRTUAL_ENV:-${CONDA_PREFIX:-}} ]]; then
    python_bin="${VIRTUAL_ENV:-${CONDA_PREFIX:-}}/bin/python"
elif [[ -x "$root/.venv/bin/python" ]]; then
    python_bin="$root/.venv/bin/python"
else
    python_bin=python3
fi
if ! command -v -- "$python_bin" >/dev/null; then
    echo '找不到 Python，请检查 LIVE2D_PYTHON 或激活已有的 Python 3.12 环境。' >&2
    exit 1
fi
exec "$python_bin" -E -B "$root/main.py" "$@"
