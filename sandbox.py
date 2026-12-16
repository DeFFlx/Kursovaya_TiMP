"""Only the worker imports this module. No untrusted arguments on the command line."""
import json
import subprocess as sp
import threading
import time
import uuid

LIMIT = 8192
IMAGE = "timp52-judge:1"


def command(name):
    return ["docker", "run", "--pull=never", "--rm", "-i", "--name", name,
            "--label", "timp52=judge", "--network=none", "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=4m,mode=1777",
            "--user", "65534:65534", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--pids-limit=16", "--cpus=0.5", "--memory=64m", "--memory-swap=64m",
            "--ulimit", "nofile=64:64", "--log-driver=none", IMAGE]


def remove_container(name):
    """Reconcile automatic removal and a forced stop using actual Docker state."""
    for delay in (0, .1, .3, .6):
        time.sleep(delay)
        try:
            removed = sp.run(["docker", "rm", "-f", name], capture_output=True, timeout=3)
            if removed.returncode == 0:
                return
            # --rm can already be in progress. Never infer absence from an error.
            state = sp.run(["docker", "container", "ls", "-a", "--format", "{{.Names}}",
                            "--filter", "name=" + name], capture_output=True, timeout=3)
            if state.returncode == 0 and name.encode() not in state.stdout.splitlines():
                return
        except (OSError, sp.TimeoutExpired):
            continue
    raise RuntimeError("Docker did not confirm removal of " + name)


def verdict(code, stdin, expected):
    if len(code.encode()) > 16384 or len(stdin.encode()) > 4096:
        raise ValueError("input limit")
    name = "timp52-" + uuid.uuid4().hex
    payload = json.dumps(dict(code=code, stdin=stdin), ensure_ascii=False).encode()
    output = bytearray()
    exceeded = threading.Event()

    def read(stream, keep):
        size = 0
        while chunk := stream.read1(4096):
            size += len(chunk)
            if size > LIMIT:
                exceeded.set()
                break
            if keep:
                output.extend(chunk)

    def send(stream):
        try:
            with stream:
                stream.write(payload)
        except OSError:
            pass

    proc = None
    try:
        proc = sp.Popen(command(name), stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE)
        threads = [threading.Thread(target=read, args=(proc.stdout, True), daemon=True),
                   threading.Thread(target=read, args=(proc.stderr, False), daemon=True),
                   threading.Thread(target=send, args=(proc.stdin,), daemon=True)]
        for t in threads:
            t.start()
        deadline = time.monotonic() + 5
        while proc.poll() is None:
            if exceeded.wait(.03):
                return "output"
            if time.monotonic() >= deadline:
                return "timeout"
        for t in threads:
            t.join(1)
        if exceeded.is_set():
            return "output"
        if proc.returncode in (125, 126, 127):
            return "infra"
        if proc.returncode:
            return "error"
        answer = output.decode("utf-8", "replace").replace("\r\n", "\n").rstrip()
        return "ok" if answer == expected.rstrip() else "wrong"
    except OSError:
        return "infra"
    finally:
        if proc:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=3)
            remove_container(name)
