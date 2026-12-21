import os
from datetime import timedelta
from pathlib import Path
from hashlib import sha256
from cryptography.fernet import Fernet
from flask import Flask, session, request, render_template, current_app
from flask_login import LoginManager, current_user
from flask_migrate import Migrate
from flask_wtf import CSRFProtect
from sqlalchemy.engine import URL
from dotenv import load_dotenv
from .models import db, Session, User, Event, now

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
login = LoginManager()
csrf = CSRFProtect()


def digest():
    return sha256(session.get("sid", "").encode()).hexdigest()


@login.user_loader
def load_user(uid):
    # Serialize writes with role changes and blocking. Read the session after
    # taking the lock so a concurrent revocation is visible at READ COMMITTED.
    writing = request.method == "POST"
    if writing:
        user = db.session.get(User, int(uid), with_for_update={"read": True})
    record = db.session.get(Session, digest())
    if record and not record.revoked and record.expires > now() and str(record.user_id) == uid:
        if not writing:
            user = db.session.get(User, record.user_id)
        if user and not user.blocked:
            return user
    session.clear()
    return None


def audit(action, target=None):
    actor = current_user.id if current_user.is_authenticated else None
    db.session.add(Event(actor_id=actor, action=action, target=target))


def box():
    return Fernet(current_app.config["FERNET_KEY"])


def create_app(test_schema=None):
    app = Flask(__name__)
    secure = os.getenv("LOCAL_HTTP", "0") != "1"
    app.config.update(
        SECRET_KEY=os.environ["SECRET_KEY"], FERNET_KEY=os.environ["FERNET_KEY"],
        SQLALCHEMY_DATABASE_URI=URL.create("postgresql+psycopg2", username="lab52",
            password=os.environ["DB_PASSWORD"], host="127.0.0.1", port=55432, database="lab52"),
        SQLALCHEMY_ENGINE_OPTIONS={"hide_parameters": True, "connect_args": {"connect_timeout": 4}},
        SESSION_COOKIE_NAME="lab52", SESSION_COOKIE_SECURE=secure,
        SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(minutes=30), SESSION_REFRESH_EACH_REQUEST=False,
        MAX_CONTENT_LENGTH=128 * 1024, TRUSTED_HOSTS=["localhost", "127.0.0.1"],
    )
    if test_schema:
        import re
        assert re.fullmatch("check_[0-9a-f]{32}", test_schema)
        app.config["SQLALCHEMY_ENGINE_OPTIONS"]["connect_args"]["options"] = "-csearch_path=" + test_schema
        app.config.update(TESTING=True, SESSION_COOKIE_SECURE=True)
    db.init_app(app)
    Migrate(app, db)
    login.init_app(app)
    csrf.init_app(app)
    from .routes import bp, labels
    from .seed import commands
    app.register_blueprint(bp)
    app.jinja_env.globals["labels"] = labels
    commands(app)

    @app.after_request
    def headers(response):
        response.headers.update({
            "Content-Security-Policy": "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; object-src 'none'",
            "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
            "Referrer-Policy": "same-origin", "Cache-Control": "no-store",
        })
        return response

    def problem(e):
        db.session.rollback()
        if e.code in (400, 401, 403, 404, 409, 413):
            audit("http." + str(e.code))
            db.session.commit()
        return render_template("error.html", status=e.code), e.code

    for code in (400, 401, 403, 404, 405, 409, 413):
        app.register_error_handler(code, problem)
    return app
