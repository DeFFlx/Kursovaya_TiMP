"""Local macOS launcher. No user submissions are executed by this script."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import socket
import ssl
import subprocess as sp
import sys
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
RUN = ROOT / ".run"
LOGS = ROOT / "logs"
STOP = RUN / "stop"
PY = sys.executable
PROJECT = "timp-lab52"
VOLUME = PROJECT + "_pgdata"
COMPOSE = ("docker", "compose", "-p", PROJECT, "-f", "compose.yaml", "--env-file", ".env")
JUDGE = "timp52-judge:1"
PARTS = ("worker", "web")
ASSETS = {
    "chart.js@4.4.9/dist/chart.umd.js": "de315773454b6076b63990bfa05ce5155a37f71992c87d7bb5f9a2ea698697ef",
    "bootstrap@5.3.8/dist/css/bootstrap.min.css": "d85327d99c7a3ee1f9b5d0500d1370acea3ad2db39c163c2f51f232baedbdede",
}


def run(*args, output=False, **kwargs):
    result = sp.run(args, check=True, text=True, stdout=sp.PIPE if output else None, **kwargs)
    if output:
        return result.stdout.strip()


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def docker():
    run("docker", "compose", "version")
    endpoint = os.getenv("DOCKER_HOST")
    if os.getenv("DOCKER_CONTEXT") or not endpoint:
        endpoint = run("docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}", output=True)
    require(endpoint.startswith("unix://"), "Выберите локальный контекст Docker Desktop.")
    engine = run("docker", "info", "--format", "{{.OSType}}/{{.Architecture}}", output=True)
    require(engine in ("linux/x86_64", "linux/amd64"), "Нужен Docker Engine Linux x86-64.")


def assets(download=False):
    vendor = ROOT / "app" / "static" / "vendor"
    if download:
        vendor.mkdir(exist_ok=True)
    for path, digest in ASSETS.items():
        dest = vendor / Path(path).name
        if not dest.exists() and download:
            tmp = dest.with_suffix(".part")
            try:
                run("/usr/bin/curl", "-q", "-fsSL", "--proto", "=https", "--retry", "2",
                    "-o", tmp, "https://cdn.jsdelivr.net/npm/" + path)
                require(hashlib.sha256(tmp.read_bytes()).hexdigest() == digest,
                        "Неверная контрольная сумма " + dest.name)
                tmp.replace(dest)
            finally:
                tmp.unlink(missing_ok=True)
        require(dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == digest,
                f"Проверьте {dest.name} и повторите sh prepare.sh с интернетом.")


def config():
    from dotenv import dotenv_values
    env = ROOT / ".env"
    require(env.is_file() and not env.is_symlink(), "Нужен локальный .env из sh setup.sh.")
    env.chmod(0o600)
    values = dotenv_values(env)
    for key in ("DB_PASSWORD", "SECRET_KEY", "DEMO_PASSWORD", "FERNET_KEY"):
        require(values.get(key), f"В .env отсутствует {key}. Восстановите исходные ключи.")
    require(values.get("LOCAL_HTTP", "0") == "0", "Для показа требуется LOCAL_HTTP=0 (HTTPS).")


def database():
    run(*COMPOSE, "up", "-d", "--pull", "never", "--wait", "--wait-timeout", "120", "db")
    binding = run(*COMPOSE, "port", "db", "5432", output=True)
    require(binding == "127.0.0.1:55432", "Неверный адрес PostgreSQL. Ожидается 127.0.0.1:55432.")


def prepare(extras):
    docker()
    if not (ROOT / ".env").exists():
        volumes = run("docker", "volume", "ls", "--format", "{{.Name}}", output=True)
        require(VOLUME not in volumes.splitlines(),
                "Найден существующий том PostgreSQL без .env. Восстановите его исходный .env.")
    run(PY, "config_init.py")
    run(PY, "-m", "pip", "install", "--only-binary=:all:", "-r", "requirements-macos.lock")
    config()
    assets(download=True)
    if extras:
        run(PY, "-m", "pip", "install", "--only-binary=:all:", "nodejs-wheel==24.13.0")
        run(PY, "postman_check.py", "--prepare-only")
        run(PY, "-m", "playwright", "install", "--only-shell", "chromium")
    run(PY, "-m", "pip", "check")
    for image in ("postgres:16-alpine", "python:3.12-alpine"):
        if sp.run(["docker", "image", "inspect", image], stdout=sp.DEVNULL,
                  stderr=sp.DEVNULL).returncode:
            run("docker", "pull", image)
    database()


def flask(*args):
    run(PY, "-m", "flask", "--app", "app", *args)


def setup(extras):
    prepare(extras)
    run("docker", "build", "-t", JUDGE, ".")
    flask("db", "upgrade")
    flask("init-db")
    flask("db", "check")


def seed(demo_only=False):
    flask("seed-demo")
    if not demo_only:
        flask("populate")
    print("Учебные аккаунты готовы. Пароль хранится в .env в поле DEMO_PASSWORD.")


def lock(file):
    import fcntl
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def active(part):
    with (RUN / (part + ".lock")).open("a") as handle:
        return not lock(handle)


def launch(part):
    # The child inherits the open file description, hence the lock for its lifetime.
    # Closing our own descriptor must not explicitly unlock or signal an unrelated PID.
    with (RUN / (part + ".lock")).open("a") as handle:
        if not lock(handle):
            print(part, "уже работает.")
            return
        with (LOGS / (part + ".out.log")).open("ab") as out, \
                (LOGS / (part + ".err.log")).open("ab") as err:
            sp.Popen([PY, "-u", part + ".py"], stdin=sp.DEVNULL, stdout=out, stderr=err,
                     start_new_session=True, pass_fds=(handle.fileno(),))


def ready(port=5052):
    # The built-in certificate is ephemeral. This probe sends no cookies or credentials.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=2)
    try:
        conn.request("GET", "/login")
        response = conn.getresponse()
        return response.status == 200 and b"csrf_token" in response.read()
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def start():
    assets()
    run("docker", "image", "inspect", "--format", "{{.Id}}", JUDGE)
    flask("db", "current")
    if STOP.exists():
        require(not any(active(p) for p in PARTS), "Ещё идёт остановка. Повторите sh stop.sh.")
        STOP.unlink()
    if not active("web"):
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("127.0.0.1", 5052))
    for part in PARTS:
        launch(part)
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        time.sleep(0.5)
        for part in PARTS:
            require(active(part), f"{part} завершился. Проверьте logs/{part}.err.log.")
        if ready():
            print("Flask и Worker запущены. Откройте https://127.0.0.1:5052/")
            return
    raise RuntimeError("HTTPS не ответил. Проверьте logs/web.err.log и выполните sh stop.sh.")


def stop():
    STOP.touch()
    deadline = time.monotonic() + 150
    while any(active(part) for part in PARTS):
        require(time.monotonic() < deadline, "Процессы ещё заняты. Повторите sh stop.sh.")
        time.sleep(0.5)
    docker()
    run(*COMPOSE, "stop", "db")
    print("Процессы и база остановлены. Том PostgreSQL сохранён.")


def reset():
    print("Будут удалены ВСЕ данные timp-lab52 на этом Mac, включая сдачи и оценки.")
    if not sys.stdin.isatty() or input("Для удаления введите RESET LAB52: ") != "RESET LAB52":
        print("Отменено.")
        return
    docker()
    labels = json.loads(run("docker", "volume", "inspect", VOLUME,
                            "--format", "{{json .Labels}}", output=True))
    require(labels and labels.get("com.docker.compose.project") == PROJECT
            and labels.get("com.docker.compose.volume") == "pgdata",
            "Принадлежность тома не подтверждена.")
    stop()
    run(*COMPOSE, "down")
    run("docker", "volume", "rm", VOLUME)
    print("Данные удалены. Для новой базы выполните sh setup.sh --demo.")


def archive(names):
    previous = LOGS / ("previous-" + uuid4().hex)
    for name in names:
        path = LOGS / name
        if path.is_file():
            previous.mkdir(exist_ok=True)
            path.rename(previous / name)


def test(local=False, capture=False):
    if local:
        archive(["local.xml", "verified.json"])
        run(PY, "-m", "pytest", "-q", "tests/test_local.py", "--junitxml=logs/local.xml")
        return
    run("docker", "image", "inspect", "--format", "{{.Id}}", JUDGE)
    if capture:
        from export_evidence import FILES
        require(active("worker"), "Сначала выполните sh start.sh.")
        archive([*FILES, "verified.json"])
    else:
        archive(["tests.xml", "verified.json"])
    try:
        run(PY, "-m", "pytest", "-v", "--tb=short", "--junitxml=logs/tests.xml",
            env=dict(os.environ, LIVE_JUDGE="1"))
        if capture:
            run(PY, "capture.py")
    finally:
        if capture:
            run(PY, "export_evidence.py")


def recheck():
    # Fail before touching any existing reports or restarting if Newman is missing.
    run(PY, "postman_check.py", "--offline", "--prepare-only")
    archive(["local.xml", "tests.xml", "postman.json", "before.json", "after.json", "verified.json"])
    try:
        run(PY, "check_run.py", "before")
        stop()
        docker()
        database()
        start()
        run(PY, "check_run.py", "after")
        test(local=True)
        test()
        run(PY, "postman_check.py", "--offline")
        run(PY, "check_run.py", "reports")
        (LOGS / "verified.json").write_text(json.dumps({
            "port": "127.0.0.1:55432", "newmanExit": 0, "reportsChecked": True,
            "restartChecked": True}), encoding="utf-8")
    finally:
        run(PY, "export_evidence.py", "-TestsOnly")


def dispatch(args):
    command = args.command
    if command == "stop":
        stop()
        return
    if command in ("setup", "prepare") or (command == "verify" and not args.offline):
        require(not any(active(p) for p in PARTS), "Перед установкой выполните sh stop.sh.")
    if command == "prepare":
        prepare(args.extras)
        return
    if command == "setup":
        setup(args.extras)
        if args.demo:
            seed()
        return
    if command == "verify" and not args.offline:
        setup(True)
        seed()
        start()
        test(capture=True)
        return
    config()
    if command == "reset":
        reset()
        return
    if command == "test" and args.local_only:
        test(local=True)
        return
    docker()
    database()
    if command == "seed":
        seed(args.demo_only)
    elif command == "start":
        start()
    elif command == "test":
        test(capture=args.capture)
    elif command == "recheck":
        recheck()
    elif command == "verify":
        start()
        from check_run import snapshot
        state = snapshot()
        require(state["synthetic"] >= 5000, "Для полной демонстрации выполните sh seed.sh.")
        require(state["revision"] == "0001", "Проверьте версию миграции Alembic.")
        print("Синтетические сдачи:", state["synthetic"], "Ревизия:", state["revision"])
        run(PY, "macos_checks.py")
        test()
        require(active("worker") and active("web") and ready(), "Службы недоступны после тестов.")
        print("Проверка без загрузок завершена. Приложение оставлено запущенным.")


def options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "stop", "recheck", "reset"):
        commands.add_parser(name)
    commands.add_parser("prepare").add_argument("--extras", action="store_true")
    setup_parser = commands.add_parser("setup")
    setup_parser.add_argument("--extras", action="store_true")
    setup_parser.add_argument("--demo", action="store_true")
    commands.add_parser("seed").add_argument("--demo-only", action="store_true")
    commands.add_parser("verify").add_argument("--offline", action="store_true")
    tests = commands.add_parser("test").add_mutually_exclusive_group()
    tests.add_argument("--local-only", action="store_true")
    tests.add_argument("--capture", action="store_true")
    return parser.parse_args(argv)


def main():
    args = options(sys.argv[1:])
    require(sys.platform == "darwin" and platform.machine() == "x86_64", "Нужна macOS Intel.")
    require(sys.version_info[:2] == (3, 12) and Path(sys.prefix).resolve() == ROOT / ".venv-macos",
            "Используйте sh setup.sh и Python 3.12 в .venv-macos.")
    os.chdir(ROOT)
    os.umask(0o077)
    RUN.mkdir(exist_ok=True)
    LOGS.mkdir(exist_ok=True)
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(RUN / "browsers")
    with (RUN / "macos.lock").open("a") as handle:
        require(lock(handle), "Другая команда уже выполняется.")
        dispatch(args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, sp.CalledProcessError, ImportError) as error:
        sys.exit(f"Ошибка запуска: {error}")
