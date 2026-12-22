"""Tests use a private, random PostgreSQL schema. Public tables are never truncated."""
import json
import os
import re
import uuid
import pytest
from sqlalchemy.schema import CreateSchema, DropSchema
from sqlalchemy.exc import IntegrityError
from app import create_app, db, box
from app.models import (Course, Enrollment, Event, Example, Grade, Lab, Role,
                        Result, Session, Submission, User)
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


def test_register_phone(site):
    c = site.test_client()
    assert post(c, "/register", login="badphone", password=PASSWORD, phone="79001234567").status_code == 400
    for login, form in (("absent", {}), ("empty", {"phone": ""}), ("valid", {"phone": "+79001234567"})):
        assert post(c, "/register", login=login, password=PASSWORD, **form).status_code == 303
    with site.app_context():
        assert User.query.filter_by(login="badphone").first() is None
        for login in ("absent", "empty"):
            assert User.query.filter_by(login=login).one().phone is None
        stored = User.query.filter_by(login="valid").one().phone
        assert stored != "+79001234567"
        assert box().decrypt(stored.encode()) == b"+79001234567"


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
    assert get(client(site, "other"), "/stats?course=1").status_code == 403
    assert get(t, "/stats?since=invalid").status_code == 400


@pytest.mark.skipif(os.getenv("LIVE_JUDGE") != "1", reason="Docker required")
def test_worker(site):
    with site.app_context():
        extra = Lab(title="Other", prompt="Other", course_id=1)
        db.session.add(Example(lab=extra, stdin="2 3\n", expected="not a sum"))
        db.session.commit()
    c = client(site, "alice")
    assert post(c, "/lab/1", code="print(sum(map(int,input().split())))").status_code == 303
    with site.app_context():
        assert process_one()
        assert db.session.get(Submission, 2).status == "ok"
        assert [(r.submission_id, r.example_id) for r in Result.query] == [(2, 1)]
    assert "100%" in get(c, "/attempt/2").text


def test_login_rejections_and_unblock(site):
    invalid = "Неверный логин или пароль. Проверьте введённые данные"
    denied = "Ваша учётная запись заблокирована. Обратитесь к администратору"
    admin = client(site, "root")
    alice = client(site, "alice")
    cookie = alice.get_cookie("lab52").value

    def reject(name, password, message):
        c = site.test_client()
        r = post(c, "/login", login=name, password=password)
        assert r.status_code == 401 and message in r.text
        assert (denied in r.text) == (message == denied)
        assert password not in r.text and "$argon2" not in r.text
        assert get(c, "/me").status_code == 401
        return re.sub('name="csrf_token" value="[^"]+"', '', r.text)

    a = reject("absent", PASSWORD, invalid)
    assert a == reject("alice", "wrong-pass", invalid)
    assert post(admin, "/admin/4", role="student", blocked="on").status_code == 303
    assert get(alice, "/me").status_code == 401
    assert a == reject("alice", "wrong-pass", invalid)
    reject("alice", PASSWORD, denied)
    assert post(admin, "/admin/4", role="student").status_code == 303
    alice.set_cookie("lab52", cookie)
    assert get(alice, "/me").status_code == 401
    assert get(client(site, "alice"), "/me").status_code == 200
    with site.app_context():
        failed = Event.query.filter(Event.action.like("login.failed%")).all()
        assert [e.action for e in sorted(failed, key=lambda e: e.id)] == [
            "login.failed", "login.failed", "login.failed", "login.failed.blocked"]
        assert all(e.actor_id is None and e.target is None for e in failed)
        assert Session.query.filter_by(user_id=4, revoked=False).count() == 1


def test_stats_scope(site):
    with site.app_context():
        db.session.add(Course(title="Empty", description="empty", teacher_id=3))
        db.session.add(Course(title="Another", description="empty", teacher_id=3))
        db.session.flush()
        db.session.add(Lab(title="Local", prompt="text", course_id=2))
        db.session.commit()
    other = client(site, "other")
    for args in ("course=1", "lab=1", "course=1&lab=1&since=&until=",
                 "course=2&lab=1", "course=1&lab=2"):
        r = get(other, "/stats?" + args)
        assert r.status_code == 403
        assert all(s not in r.text for s in ("Test", "Sum", "<canvas", "data-values", "Всего сдач"))
    for args in ("course=2", "lab=2", "course=2&lab=2", ""):
        r = get(other, "/stats?" + args)
        assert r.status_code == 200 and "<h2>0</h2>" in r.text
        assert "<canvas" not in r.text and "Test" not in r.text
    for args in ("course=3&lab=2", "course=-1", "lab=x", "course=0",
                 "course=2&course=1", "lab=&lab=1", "course=1234567890123"):
        assert get(other, "/stats?" + args).status_code == 400
    for args in ("course=999", "lab=999"):
        assert get(other, "/stats?" + args).status_code == 404
    admin = client(site, "root")
    assert get(admin, "/stats?course=1&lab=2").status_code == 400
    assert get(admin, "/stats?course=2").status_code == 200
    assert "<canvas" in get(admin, "/stats?lab=1").text


def test_roles_reassignment_and_grades(site):
    admin, old, new = (client(site, n) for n in ("root", "tutor", "bob"))
    assert post(old, "/attempt/1/grade", mark="4", comment="Kept").status_code == 303
    assert post(admin, "/admin/4", role="teacher").status_code == 409
    assert post(admin, "/admin/2", role="student").status_code == 409
    assert post(admin, "/admin/5", role="teacher").status_code == 303
    assert get(new, "/me").status_code == 401
    new = client(site, "bob")
    html = get(new, "/me").text
    assert "/course/new" in html and "Создайте" in html
    assert post(new, "/course/new", title="Mine", description="New").status_code == 303
    def assign(uid):
        return post(admin, "/course/1/edit", teacher=str(uid), title="Test", description="Demo")
    assert assign(4).status_code == 400
    assert assign(5).status_code == 303
    assert get(old, "/stats?course=1").status_code == 403
    assert post(old, "/attempt/1/grade", mark="2").status_code == 403
    assert get(new, "/stats?course=1").status_code == 200
    assert post(admin, "/admin/2", role="student").status_code == 409
    with site.app_context():
        g = Grade.query.one()
        assert (g.mark, g.teacher_id, g.comment) == (4, 2, "Kept")
        assert Enrollment.query.count() == Submission.query.count() == 1
    html = get(admin, "/admin").text
    for uid in (2, 4, 5):
        row = html.split(f'action="/admin/{uid}"')[1].split('</form>')[0]
        assert 'disabled' in row and 'name="blocked"' in row
    assert post(new, "/attempt/1/grade", mark="5").status_code == 303
    with site.app_context():
        assert Grade.query.one().teacher_id == 5


def test_frozen_assignment_and_membership(site):
    tutor, bob, alice = (client(site, n) for n in ("tutor", "bob", "alice"))
    for url, form in [("/lab/1/edit", dict(title="changed", prompt="changed")),
                      ("/lab/1/case", dict(expected="0")), ("/case/1/edit", dict(expected="0")),
                      ("/case/1/delete", {})]:
        assert post(tutor, url, **form).status_code == 409
    assert post(bob, "/lab/1", code="print(5)", student_id="4").status_code == 403
    assert post(tutor, "/lab/1", code="print(5)").status_code == 403
    assert post(tutor, "/course/1/edit", title="T", description="D", archived="on").status_code == 303
    assert post(bob, "/course/1/join").status_code == 403
    assert post(alice, "/lab/1", code="print(5)").status_code == 403
    with site.app_context():
        assert Submission.query.count() == 1
        assert Lab.query.one().title == "Sum" and Example.query.one().expected == "5"


def test_competing_changes(site):
    # A second transaction tries to change the decision inputs at the exact
    # point between authorization and INSERT. It always rolls back.
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session as OrmSession
    attempts = []

    def competing(session, context, instances):
        for obj in session.new:
            if isinstance(obj, Enrollment):
                sql = "UPDATE account SET role_id=2 WHERE id=5"
            elif isinstance(obj, Grade):
                sql = "UPDATE course SET teacher_id=3 WHERE id=1"
            elif isinstance(obj, Submission):
                sql = "DELETE FROM enrollment WHERE student_id=4 AND course_id=1"
            else:
                continue
            with db.engine.connect() as conn:
                conn.exec_driver_sql("SET LOCAL lock_timeout='150ms'")
                try:
                    assert conn.exec_driver_sql(sql).rowcount == 1
                except OperationalError as e:
                    assert e.orig.pgcode == "55P03"
                    attempts.append(True)
                else:
                    attempts.append(False)

    bob, tutor, alice = (client(site, n) for n in ("bob", "tutor", "alice"))
    event.listen(OrmSession, "before_flush", competing)
    try:
        assert post(bob, "/course/1/join").status_code == 303
        assert post(tutor, "/attempt/1/grade", mark="4").status_code == 303
        assert post(alice, "/lab/1", code="print(5)").status_code == 303
    finally:
        event.remove(OrmSession, "before_flush", competing)
    assert attempts == [True, True, True]


def test_postgres_constraints(site):
    with site.app_context():
        db.session.add(Result(submission_id=1, example_id=1, verdict="ok"))
        db.session.flush()
        for row, sqlstate in [
            (Enrollment(student_id=4, course_id=1), "23505"),
            (Result(submission_id=1, example_id=1, verdict="ok"), "23505"),
            (Grade(submission_id=1, teacher_id=2, mark=1, comment=""), "23514"),
            (Grade(submission_id=1, teacher_id=2, mark=6, comment=""), "23514"),
            (Submission(student_id=4, lab_id=1, status="invalid", code="x"), "23514"),
            (Submission(student_id=4, lab_id=1, code=""), "23514"),
            (Submission(student_id=4, lab_id=1, code="я"*8193), "23514"),
            (Submission(student_id=4, lab_id=999, code="x"), "23503"),
        ]:
            with pytest.raises(IntegrityError) as error, db.session.begin_nested():
                db.session.add(row)
                db.session.flush()
            assert error.value.orig.pgcode == sqlstate
        with pytest.raises(IntegrityError) as error, db.session.begin_nested():
            db.session.execute(db.delete(Submission).where(Submission.id == 1))
        assert error.value.orig.pgcode == "23503"


def test_seed_integrity(site, monkeypatch):
    from app.seed import generate
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    with site.app_context():
        generate()
        assert Submission.query.filter_by(synthetic=True).count() == 5000
        assert Result.query.count() == 15000
        assert Grade.query.count() == 5000
        assert not db.session.scalar(db.select(db.func.count()).select_from(Result)
            .join(Example).join(Submission, Submission.id == Result.submission_id)
            .where(Example.lab_id != Submission.lab_id))
        for row in db.session.execute(db.select(Submission.student_id, Course.id,
                Grade.teacher_id, Course.teacher_id).select_from(Submission)
                .join(Lab).join(Course).join(Grade, Grade.submission_id == Submission.id)
                .distinct()):
            student, course, grader, teacher = row
            assert grader == teacher and db.session.get(User, grader).kind == "teacher"
            assert db.session.get(User, student).kind == "student"
            assert db.session.get(Enrollment, (student, course))
