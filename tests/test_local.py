from pathlib import Path
import pytest
from app import create_app, box, db
from app.routes import hasher
from sandbox import command, verdict


@pytest.fixture
def app():
    return create_app()


def test_templates(app):
    names = app.jinja_env.list_templates()
    assert len(names) >= 11
    for name in names:
        app.jinja_env.get_template(name)


def test_headers(app):
    r = app.test_client().get("/login", base_url="https://localhost")
    assert r.status_code == 200 and b"csrf_token" in r.data
    assert all(f in r.headers["Set-Cookie"] for f in ("HttpOnly", "Secure", "SameSite=Lax"))
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]


def test_crypto(app):
    secret = "sample-password"
    a, b = hasher.hash(secret), hasher.hash(secret)
    assert a != b and a.startswith("$argon2id$") and hasher.verify(a, secret)
    with app.app_context():
        value = box().encrypt(b"1234567890")
        assert b"1234567890" not in value and box().decrypt(value) == b"1234567890"


def test_command():
    args = command("example")
    assert {"--network=none", "--read-only", "--cap-drop=ALL", "--memory=64m",
            "--pids-limit=16", "--cpus=0.5", "--user", "65534:65534"} <= set(args)
    assert not set(args).intersection({"-v", "--mount", "--privileged", "--env"})


def test_limits():
    with pytest.raises(ValueError):
        verdict("x"*16385, "", "")
    with pytest.raises(ValueError):
        verdict("x", "a"*4097, "")


def test_schema(app):
    assert len(db.metadata.tables) == 11
    migration = Path("migrations/versions/0001_initial.py").read_text()
    for table in db.metadata.tables:
        assert "CREATE TABLE " + table + " (" in migration


def test_assets():
    for name in ["bootstrap.min.css", "chart.umd.js"]:
        assert (Path("app/static/vendor") / name).stat().st_size > 100000
