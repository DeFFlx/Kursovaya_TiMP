import os
import pytest
from sandbox import verdict

pytestmark = pytest.mark.skipif(os.getenv("LIVE_JUDGE") != "1", reason="Docker required")


@pytest.mark.parametrize("source,answer,status", [
    ("print(sum(map(int,input().split())))", "5", "ok"),
    ("print(9)", "5", "wrong"),
    ("raise ValueError()", "", "error"),
    ("while True: pass", "", "timeout"),
    ("print('a'*10000)", "", "output"),
    ("import socket; print([n for _,n in socket.if_nameindex()])", "['lo']", "ok"),
    ("import os; print(os.getuid(), any(k in os.environ for k in ('DB_PASSWORD','FERNET_KEY','SECRET_KEY')), os.path.exists('/var/run/docker.sock'))",
     "65534 False False", "ok"),
], ids=["sum", "wrong", "error", "timeout", "output", "network", "secrets"])
def test_isolation(source, answer, status):
    assert verdict(source, "2 3\n", answer) == status
