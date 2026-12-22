#!/bin/sh
# Invoked by the individual entry points. Works with the system /bin/sh.
set -eu
umask 077
CDPATH=''
cd -P "$(dirname "$0")"
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != x86_64 ]; then
    echo "Эти сценарии предназначены для macOS на Intel x86_64." >&2
    exit 1
fi
export PYTHONUTF8=1 PYTHONNOUSERSITE=1 PIP_DISABLE_PIP_VERSION_CHECK=1
unset PYTHONHOME PYTHONPATH DB_PASSWORD DEMO_PASSWORD SECRET_KEY FERNET_KEY LOCAL_HTTP
# A desktop launch of Terminal may not include Docker or python.org on PATH.
PATH="$PATH:/usr/local/bin:$HOME/.docker/bin:/Applications/Docker.app/Contents/Resources/bin:/Library/Frameworks/Python.framework/Versions/3.12/bin"
export PATH
py="./.venv-macos/bin/python"
if [ ! -x "$py" ]; then
    case "$1" in
        setup|prepare|verify)
            if [ "$1" = verify ] && [ "${2:-}" = --offline ]; then
                echo "Сначала выполните sh setup.sh --demo с интернетом." >&2
                exit 1
            fi
            base="${PYTHON312:-python3.12}"
            if ! "$base" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 12))'; then
                echo "Нужен Python 3.12. См. README_MACOS.md." >&2
                exit 1
            fi
            "$base" -m venv .venv-macos
            ;;
        *) echo "Сначала выполните sh setup.sh --demo." >&2; exit 1 ;;
    esac
fi
exec "$py" -u macos.py "$@"
