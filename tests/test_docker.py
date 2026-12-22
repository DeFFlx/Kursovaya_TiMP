import os
import pytest
from sandbox import verdict

pytestmark = pytest.mark.skipif(os.getenv("LIVE_JUDGE") != "1", reason="Docker required")


# Executed by the same isolated runner as the other Docker tests. The Linux
# kernel can expose unused tunnel devices even when the network is "none".
NETWORK_PROBE = r"""
import errno
import socket
from pathlib import Path

RTF_REJECT = 0x0200


def check_routes(path, ipv6):
    lines = path.read_text().splitlines()
    if not ipv6:
        if not lines or lines.pop(0).split()[:4] != ["Iface", "Destination", "Gateway", "Flags"]:
            raise ValueError("Invalid IPv4 route table")
    for line in lines:
        fields = line.split()
        if len(fields) != (10 if ipv6 else 11):
            raise ValueError("Invalid route entry")
        device, flags = (fields[9], fields[8]) if ipv6 else (fields[0], fields[3])
        # Linux includes explicit unreachable entries, notably ::/0 on lo.
        if int(flags, 16) & RTF_REJECT:
            continue
        if device != "lo":
            raise RuntimeError("External route in " + str(path))


def check_network(family, address, table):
    ipv6 = family == socket.AF_INET6
    try:
        sock = socket.socket(family, socket.SOCK_STREAM)
    except OSError as exc:
        # A kernel built without IPv6 cannot create an IPv6 socket.
        if ipv6 and exc.errno == errno.EAFNOSUPPORT:
            if table.exists():
                check_routes(table, ipv6)
            return
        raise
    with sock:
        check_routes(table, ipv6)
        sock.settimeout(1)
        try:
            sock.connect((address, 443))
        except OSError as exc:
            if exc.errno != errno.ENETUNREACH:
                raise
            return
        raise RuntimeError("Unexpected external TCP connection")


# Numeric documentation addresses require neither DNS nor an Internet service.
check_network(socket.AF_INET, "192.0.2.1", Path("/proc/net/route"))
check_network(socket.AF_INET6, "2001:db8::1", Path("/proc/net/ipv6_route"))
print("isolated")
"""


@pytest.mark.parametrize("source,answer,status", [
    ("print(sum(map(int,input().split())))", "5", "ok"),
    ("print(9)", "5", "wrong"),
    ("raise ValueError()", "", "error"),
    ("while True: pass", "", "timeout"),
    ("print('a'*10000)", "", "output"),
    (NETWORK_PROBE, "isolated", "ok"),
    ("import os; print(os.getuid(), any(k in os.environ for k in ('DB_PASSWORD','FERNET_KEY','SECRET_KEY')), os.path.exists('/var/run/docker.sock'))",
     "65534 False False", "ok"),
], ids=["sum", "wrong", "error", "timeout", "output", "network", "secrets"])
def test_isolation(source, answer, status):
    assert verdict(source, "2 3\n", answer) == status
