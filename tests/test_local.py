import re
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


def test_phone_form(app):
    html = app.test_client().get("/register", base_url="https://localhost").text
    field = re.search(r'<input [^>]*name="phone"[^>]*>', html)[0]
    assert 'type="tel"' in field and "required" not in field
    assert r'pattern="\+7[0-9]{10}"' in field
    assert 'aria-describedby="phone-hint"' in field and "десять цифр" in html


def test_phone_rejected_directly(app, monkeypatch):
    # Submit real HTTPS forms with CSRF, replacing only the database audit sink.
    events = []
    monkeypatch.setattr("app.routes.audit", events.append)
    client = app.test_client()
    origin = "https://localhost"
    html = client.get("/register", base_url=origin).text
    token = re.search('name="csrf_token" value="([^"]+)"', html)[1]
    invalid = ["9001234567", "79001234567", "89001234567", "+19001234567",
               "+7900123456", "+790012345678", "+790012345678901234",
               "+7 9001234567", "+7900-1234567", "+790012345a", "+7１２３４５６７８９０",
               "  ", " +79001234567", "+79001234567 ", "+79001234567\n",
               "+79001234567\x00", ["+79001234567", "bad"]]
    for value in invalid:
        response = client.post("/register", base_url=origin, headers={"Referer": origin + "/"},
                               data=dict(login="phonecheck", password="sample-password",
                                         csrf_token=token, phone=value))
        assert response.status_code == 400, repr(value)
        assert "Неверный формат телефона" in response.text and 'role="alert"' in response.text
    assert events == ["http.400"] * len(invalid)


def test_crypto(app):
    secret = "sample-password"
    a, b = hasher.hash(secret), hasher.hash(secret)
    assert a != b and a.startswith("$argon2id$") and hasher.verify(a, secret)
    with app.app_context():
        value = box().encrypt(b"1234567890")
        assert b"1234567890" not in value and box().decrypt(value) == b"1234567890"


def test_command():
    args = command("example")
    assert [a for a in args if a.startswith("--network")] == ["--network=none"]
    assert {"--read-only", "--cap-drop=ALL", "--memory=64m",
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
