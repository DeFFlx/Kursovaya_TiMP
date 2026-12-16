"""Tests use a private, random PostgreSQL schema. Public tables are never truncated."""
import json
import os
import re
import uuid
import pytest
from sqlalchemy.schema import CreateSchema, DropSchema
from app import create_app, db, box
from app.models import (Course, Enrollment, Event, Example, Grade, Lab, Role,
                        Session, Submission, User)
from app.seed import init_roles, hasher
from worker import process_one

ORIGIN = "https://localhost"
PASSWORD = "example-test-only"


@pytest.fixture
def site():
    schema = "check_" + uuid.uuid4().hex
    main = create_app()
    with main.app_context():
        with db.engine.begin() as conn:
            conn.execute(CreateSchema(schema))
    app = create_app(schema)
    try:
        with app.app_context():
            db.create_all()
            init_roles()
            for login, kind in [("root", "admin"), ("tutor", "teacher"), ("other", "teacher"),
                                ("alice", "student"), ("bob", "student")]:
                db.session.add(User(login=login, role=Role.query.filter_by(name=kind).one(),
                                    password_hash=hasher.hash(PASSWORD)))
            db.session.flush()
            course = Course(title="Test", description="Demo", teacher_id=2)
            db.session.add(course)
            db.session.flush()
            lab = Lab(title="Sum", prompt="Sum two integers", course=course)
            db.session.add(lab)
            db.session.flush()
            db.session.add(Example(lab=lab, stdin="2 3\n", expected="5"))
            db.session.add(Enrollment(student_id=4, course_id=1))
            db.session.add(Submission(student_id=4, lab_id=1, code="print(5)", status="ok"))
            db.session.commit()
        yield app
    finally:
        with app.app_context():
            db.engine.dispose()
        with main.app_context():
            with db.engine.begin() as conn:
                conn.execute(DropSchema(schema, cascade=True))


def get(c, path):
    return c.get(path, base_url=ORIGIN)


def post(c, path, **form):
    r = get(c, "/me" if c.get_cookie("lab52") and path not in ("/login", "/register") else "/login")
    form["csrf_token"] = re.search('name="csrf_token" value="([^"]+)"', r.text)[1]
    return c.post(path, data=form, base_url=ORIGIN, headers={"Referer": ORIGIN + "/"})


def client(app, login):
    c = app.test_client()
    assert post(c, "/login", login=login, password=PASSWORD).status_code == 303
    return c


def test_register(site):
    c = site.test_client()
    assert get(c, "/").status_code == 200
    assert get(c, "/admin").status_code == 401
    assert post(c, "/register", login="newuser", role="admin", password=PASSWORD,
                phone="+70000000000").status_code == 303
    with site.app_context():
        u = User.query.filter_by(login="newuser").one()
        assert u.kind == "student" and u.password_hash.startswith("$argon2id$")
        assert u.phone != "+70000000000" and box().decrypt(u.phone.encode()) == b"+70000000000"
    c = client(site, "newuser")
    assert "+70000000000" in get(c, "/me").text
    assert post(c, "/course/1/join").status_code == 303
    assert get(c, "/lab/1").status_code == 200


def test_session(site):
    c = client(site, "alice")
    old = c.get_cookie("lab52").value
    assert post(c, "/logout").status_code == 303
    c.set_cookie("lab52", old)
    assert get(c, "/me").status_code == 401
    with site.app_context():
        assert Session.query.one().revoked
        assert Event.query.filter_by(action="logout").count() == 1


def test_boundaries(site):
    c = client(site, "bob")
    for path in ("/attempt/1", "/lab/1", "/events", "/stats", "/admin"):
        assert get(c, path).status_code == 403
    assert post(c, "/attempt/1/grade", mark="5").status_code == 403
    t = client(site, "other")
    assert get(t, "/attempt/1").status_code == 403
    assert post(t, "/attempt/1/grade", mark="5").status_code == 403
    assert get(t, "/course/1/edit").status_code == 403
    with site.app_context():
        assert Grade.query.count() == 0
        assert Event.query.filter_by(action="http.403").count() >= 5


def test_input(site):
    c = site.test_client()
    assert c.post("/login", base_url=ORIGIN).status_code == 400
    assert post(c, "/login", login="alice' OR '1'='1", password=PASSWORD).status_code == 401
    c = client(site, "alice")
    value = "<script>demo</script>"
    assert post(c, "/lab/1", code=value, student_id="5").status_code == 303
    html = get(c, "/attempt/2").text
    assert value not in html and "&lt;script&gt;demo" in html
    assert post(c, "/lab/1", code="x"*16385).status_code == 400
    with site.app_context():
        assert db.session.get(Submission, 2).student_id == 4


def test_crud(site):
    c = client(site, "tutor")
    assert post(c, "/course/new", title="B", description="first").status_code == 303
    assert post(c, "/course/2/edit", title="C", description="second").status_code == 303
    assert post(c, "/course/2/new", title="L", prompt="task").status_code == 303
    assert post(c, "/lab/2/edit", title="L2", prompt="task").status_code == 303
    assert post(c, "/lab/2/case", stdin="1", expected="2").status_code == 303
    assert post(c, "/case/2/edit", stdin="2", expected="3").status_code == 303
    assert post(c, "/case/2/delete").status_code == 303
    assert post(c, "/case/1/delete").status_code == 409
    with site.app_context():
        assert db.session.get(Course, 2).title == "C"
        assert db.session.get(Lab, 2).title == "L2"
        assert Example.query.count() == 1


def test_grades(site):
    t = client(site, "tutor")
    assert post(t, "/attempt/1/grade", mark="6").status_code == 400
    for mark in ("4", "5"):
        assert post(t, "/attempt/1/grade", mark=mark, comment="reviewed").status_code == 303
    c = client(site, "alice")
    assert "reviewed" in get(c, "/attempt/1").text
    assert ">5<" in get(c, "/grades").text
    with site.app_context():
        assert Grade.query.one().mark == 5


def test_admin(site):
    a = client(site, "root")
    b = client(site, "bob")
    assert post(a, "/admin/5", role="teacher", blocked="on").status_code == 303
    assert get(b, "/me").status_code == 401
    assert post(b, "/login", login="bob", password=PASSWORD).status_code == 401
    assert post(a, "/admin/1", role="student").status_code == 403
    assert "user.teacher.blocked" in get(a, "/events").text


def test_analytics(site):
    def chart_data(response):
        assert response.status_code == 200
        # Jinja escapes non-ASCII text in the JSON attributes consumed by Chart.js.
        return [json.loads(value) for value in re.findall(
            r"<canvas data-values='([^']+)'", response.text)]

    t = client(site, "tutor")
    charts = chart_data(get(t, "/stats?course=1&lab=1&since=2020-01-01"))
    assert len(charts) == 2  # one ungraded submission: outcomes and timeline
    assert charts[0] == [["Принято", 1]]
    assert len(charts[1]) == 1 and charts[1][0][1] == 1
    assert chart_data(get(t, "/stats?until=2000-01-01")) == []
    assert chart_data(get(client(site, "other"), "/stats?course=1")) == []
    assert get(t, "/stats?since=invalid").status_code == 400


@pytest.mark.skipif(os.getenv("LIVE_JUDGE") != "1", reason="Docker required")
def test_worker(site):
    c = client(site, "alice")
    assert post(c, "/lab/1", code="print(sum(map(int,input().split())))").status_code == 303
    with site.app_context():
        assert process_one()
        assert db.session.get(Submission, 2).status == "ok"
    assert "100%" in get(c, "/attempt/2").text
