#!/bin/sh
# Offline patch for the Intel Mac installation distributed at f8827ee.
set -eu
umask 077
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ] || { [ "$#" -eq 2 ] && [ "$2" != --rollback ]; }; then
    echo 'Использование: sh update.sh "/путь/к/TiMP-Mac" [--rollback]' >&2
    exit 2
fi
if [ "$(uname -s)" != Darwin ] || [ "$(uname -m)" != x86_64 ]; then
    echo "Нужна macOS на Intel." >&2
    exit 1
fi
CDPATH=''
pkg=$(cd -P "$(dirname "$0")" && pwd)
root=$(cd -P "$1" && pwd)
python="$root/.venv-macos/bin/python"
if [ ! -x "$python" ] || [ ! -f "$root/macos.py" ]; then
    echo "Укажите каталог действующей установки с .venv-macos и macos.py." >&2
    exit 1
fi
unset PYTHONHOME PYTHONPATH DB_PASSWORD DEMO_PASSWORD SECRET_KEY FERNET_KEY LOCAL_HTTP
export PYTHONUTF8=1 PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
PATH="$PATH:/usr/local/bin:$HOME/.docker/bin:/Applications/Docker.app/Contents/Resources/bin"
export PATH
exec "$python" -IB - "$root" "$pkg" "${2:-}" <<'PYTHON'
import hashlib
import http.client
import os
from pathlib import Path
import signal
import ssl
import stat
import subprocess as sp
import sys
import tempfile
import time

ROOT, PACKAGE = map(Path, sys.argv[1:3])
BACKUP = ROOT / ".run" / "before-phone-network-f8827ee"
ROLLBACK = sys.argv[-1] == "--rollback"
# Exact bytes from the two Git archives (SHA-256).
CHANGES = {
    "README.md": [
        "6f0549a0f8c5eef8aada35cbf85b0bfd109d31d0311968b7b498ce25bc74baec",
        "460bcb61aa416e27bf62df3c2f4a2c2509ae98f7fe00af4ce5ae57b8bf4fc968"
    ],
    "README_MACOS.md": [
        "d48e890c8210e4504793994776f12ad1dc0555c3b9035fcd4955918f7078d025",
        "95be3dab93679ae6895386f72ad423bdea9c6b47eaf5cade521db48bc60bcd45"
    ],
    "app/routes.py": [
        "76043a0dc75bcf79afa647cc83a30f1eda5f9058e96f4a5b6721e56cf5ffbbb9",
        "b48ddca9bc5444bda2910ed524dd161f77508f175d058614e97e0c38a11df48c"
    ],
    "app/templates/login.html": [
        "84699bbcfcdc7430983caa7be6c927ec1badf87f19f041d1ee969b988789324e",
        "acb9f401ab113a10a03637a3b5d8bdeb9f161ff66528a8094f8765d7a45ad3ff"
    ],
    "check_run.py": [
        "2174008d22127d166ad76235f272153aac683e644b04dcee45233c7d7cdd2983",
        "3ff4a79def776abf911c02b632da5d2ad45411c162ba567523937524e57dabdf"
    ],
    "tests/test_local.py": [
        "f60088d66bae090dbd60b0d52adc5d735ee546bb012151e2f96e1a482b8afe85",
        "4db2306be89889aba90abe204c16d2036151c28d9339b2beb8ad0df78e7b09fb"
    ],
    "tests/test_db.py": [
        "3bba09d9b7fa3e373d94b2bcb10b7fb9c5a8710fa7cd4f80be79227a81158d79",
        "efe968d54e877d7c775fd914ab08edd9c76e897e11137e88cc8f3139dbc11fbc"
    ],
    "tests/test_docker.py": [
        "1e3cb734e2b8e08f8084a46ba3da5f155e8c3bdf4a1bc4da0ed9437162bdebe6",
        "03d2c4c8f449e852a50939bda0caecb914a771e1bbb153d0a9a51c9ca00a8f18"
    ]
}
GUARDS = {
    "macos.py": "b0778e2afbf51fae9b194dbaf70d36f8df91f18e3abb24d2ccda041e9f637ed9",
    "common.sh": "e5bb3e64d68c1a5e49d3c7e8283013efb7766c69b384f0fc46c1442708f5ecb8",
    "app/__init__.py": "2cc1bc74e752bfef914a966cac800c0f9d88661887d71a9f055a6ef8370672b8",
    "app/models.py": "e8ede7cd175ad8a7478169b5ef3bba39ea06bbff934a0a9cab05556952fececb",
    "compose.yaml": "9e50ec1f6d04b5641ac467eb3c31b47834963dc98c7c19415a2f0a542aa5c00c",
    "sandbox.py": "c6f66baa6d96f2493c01b4e39201df9e6d53718193cc588d1004d31ad079c1ab",
    "web.py": "6f4829f8ce3ee5d616c1f87fa5b406a3a58f8488df5627aee744a6e90b36772c",
    "worker.py": "f5185ade7ade4e7579fb6c86576b2579da493f141df65c9fd74de843c09df6f0",
    "requirements-macos.lock": "72c3640eb138d1502f7e4e35eec3f513a8425ae5cc00a39b6e69e92eb2bd6e52"
}


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def regular(folder, name):
    path = folder / name
    require(path.is_file() and path.resolve() == path, f"Отсутствует файл или обнаружена ссылка: {path}")
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inspect_files():
    for name, expected in GUARDS.items():
        require(digest(regular(ROOT, name)) == expected, f"Несовместимая версия: {name}")
    states = set()
    for name, versions in CHANGES.items():
        current = digest(regular(ROOT, name))
        require(current in versions, f"Файл изменён вручную или версия несовместима: {name}")
        states.add(versions.index(current))
        if not ROLLBACK:
            require(digest(regular(PACKAGE, name)) == versions[1], f"Повреждено обновление: {name}")
    require(len(states) == 1 or ROLLBACK, "Неполная замена файлов. Используйте --rollback.")
    return states


def save_backup():
    if not BACKUP.exists() and not ROLLBACK:
        with tempfile.TemporaryDirectory(dir=BACKUP.parent) as tmp:
            out = Path(tmp) / "files"
            for name, (old, _) in CHANGES.items():
                source = regular(ROOT, name)
                dest = out / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(source.read_bytes())
                require(digest(dest) == old, f"Ошибка резервного копирования: {name}")
            out.rename(BACKUP)
    for name, (old, _) in CHANGES.items():
        require(digest(regular(BACKUP, name)) == old, f"Неверная резервная копия: {name}")
    print("Резервная копия:", BACKUP, flush=True)


def install(folder, version):
    for name, hashes in CHANGES.items():
        dest = regular(ROOT, name)
        current = digest(dest)
        require(current in hashes, f"Обнаружено стороннее изменение: {name}")
        if current == hashes[version]:
            continue
        data = regular(folder, name).read_bytes()
        require(hashlib.sha256(data).hexdigest() == hashes[version], f"Контрольная сумма: {name}")
        mode = stat.S_IMODE(dest.stat().st_mode) & 0o777
        with tempfile.NamedTemporaryFile(dir=dest.parent, delete=False) as f:
            tmp = Path(f.name)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        try:
            tmp.chmod(mode)
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    for name, hashes in CHANGES.items():
        require(digest(regular(ROOT, name)) == hashes[version], f"Ошибка записи: {name}")


def stop_services(mac):
    # Same cooperative stop as stop.sh, without shutting down PostgreSQL.
    mac.STOP.touch()
    deadline = time.monotonic() + 150
    while any(mac.active(part) for part in mac.PARTS):
        require(time.monotonic() < deadline, "Не удалось дождаться штатной остановки служб.")
        time.sleep(0.5)


def preflight(mac):
    mac.docker()
    mac.assets()
    mac.run("docker", "image", "inspect", "--format", "{{.Id}}", mac.JUDGE, output=True)
    mac.run("docker", "volume", "inspect", "--format", "{{.Name}}", mac.VOLUME, output=True)
    require(mac.run(*mac.COMPOSE, "ps", "-a", "-q", "db", output=True),
            "Нет установленного контейнера PostgreSQL. Изменений нет.")
    if not mac.run(*mac.COMPOSE, "ps", "-q", "db", output=True):
        mac.run(*mac.COMPOSE, "start", "db")
    deadline = time.monotonic() + 90
    while sp.run([*mac.COMPOSE, "exec", "-T", "db", "pg_isready", "-q", "-U", "lab52", "-d", "lab52"]).returncode:
        require(time.monotonic() < deadline, "PostgreSQL не готов.")
        time.sleep(1)
    require(mac.run(*mac.COMPOSE, "port", "db", "5432", output=True) == "127.0.0.1:55432",
            "Неожиданный адрес PostgreSQL.")
    mac.flask("db", "current")


def verify_running(mac, version):
    require(all(mac.active(part) for part in mac.PARTS) and mac.ready(), "Службы недоступны.")
    # Only the local, ephemeral HTTPS server. No login or credentials are sent.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection("127.0.0.1", 5052, context=ctx, timeout=5)
    try:
        conn.request("GET", "/register")
        response = conn.getresponse()
        html = response.read().decode()
        require(response.status == 200 and 'name="phone"' in html and
                (r'pattern="\+7[0-9]{10}"' in html) == bool(version), "Проверка формы не прошла.")
    finally:
        conn.close()


def apply(mac):
    states = inspect_files()
    goal = 0 if ROLLBACK else 1
    preflight(mac)
    if states == {goal}:
        mac.start()
        verify_running(mac, goal)
        print("Нужная версия уже установлена.")
        return
    save_backup()
    try:
        stop_services(mac)
        install(BACKUP if ROLLBACK else PACKAGE, goal)
        mac.run(sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_local.py")
        mac.start()
        verify_running(mac, goal)
    except BaseException:
        print("Ошибка. Восстанавливаю предыдущую версию.", file=sys.stderr)
        stop_services(mac)
        install(BACKUP, 0)
        mac.start()
        verify_running(mac, 0)
        print("Файлы восстановлены, службы запущены.", file=sys.stderr)
        raise
    print("Восстановление завершено." if ROLLBACK else "Обновление успешно завершено.")


def interrupted(signum, frame):
    raise InterruptedError(f"Сигнал {signum}")


def main():
    require(sys.version_info[:2] == (3, 12) and Path(sys.prefix).resolve() == ROOT / ".venv-macos",
            "Используйте установленную .venv-macos с Python 3.12.")
    require(ROOT != PACKAGE and ROOT not in PACKAGE.parents, "Распакуйте обновление вне проекта.")
    require((ROOT / ".run").is_dir() and not (ROOT / ".run").is_symlink(), "Неверный каталог .run.")
    regular(ROOT, ".env")
    inspect_files()
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    import macos as mac
    from dotenv import dotenv_values
    require(dotenv_values(ROOT / ".env").get("LOCAL_HTTP", "0") == "0", "Для обновления нужен HTTPS.")
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, interrupted)
    with (mac.RUN / "macos.lock").open("a") as lockfile:
        require(mac.lock(lockfile), "Дождитесь завершения другой команды проекта.")
        apply(mac)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, sp.CalledProcessError, ImportError) as error:
        sys.exit(f"Обновление не завершено: {error}\nРезервная копия при замене: {BACKUP}")
PYTHON
