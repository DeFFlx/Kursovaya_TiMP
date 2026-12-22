import re
import secrets
from datetime import timedelta, date
from functools import wraps
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from flask import (Blueprint, abort, current_app, flash, redirect, render_template as page,
                   request, session)
from flask_login import current_user as me, login_user, logout_user, login_required
from sqlalchemy.exc import IntegrityError, OperationalError
from . import audit, box, digest
from .models import (db, now, Course, Enrollment, Event, Example, Grade, Lab,
                     Role, Session, Submission, User)

bp = Blueprint("web", __name__)
hasher = PasswordHasher()
# Even an unknown login performs one Argon2 verification.
dummy_hash = hasher.hash(secrets.token_urlsafe(32))
labels = dict(student="Студент", teacher="Преподаватель", admin="Администратор",
              queued="В очереди", running="Выполняется", ok="Принято", wrong="Неверный ответ",
              error="Ошибка программы", timeout="Время истекло", output="Превышен вывод",
              infra="Сбой среды")


def roles(*allowed):
    def decorate(fn):
        @wraps(fn)
        @login_required
        def wrapper(*args, **kwargs):
            if me.kind not in allowed:
                abort(403)
            return fn(*args, **kwargs)
        return wrapper
    return decorate


def field(name, limit, required=True, strip=True):
    value = request.form.get(name, "")
    if strip:
        value = value.strip()
    if (required and not value.strip()) or len(value.encode()) > limit or "\x00" in value:
        abort(400)
    return value


def number(value):
    if not re.fullmatch(r"[1-9][0-9]{0,8}", value):
        abort(400)
    return int(value)


def get(model, key, lock=False):
    if key > 2147483647:
        abort(404)
    return db.get_or_404(model, key, **({"with_for_update": True} if lock else {}))


def course_for_access(key):
    if request.method == "POST":
        return db.get_or_404(Course, key, with_for_update={"read": True})
    return get(Course, key)


def save(action, target, url):
    audit(action, target)
    try:
        db.session.commit()
    except IntegrityError:
        abort(409)
    return redirect(url, 303)


def owner(course):
    if me.kind != "admin" and (me.kind != "teacher" or course.teacher_id != me.id):
        abort(403)


def membership(course):
    if me.kind == "student":
        lock = {"read": True} if request.method == "POST" else None
        if not db.session.get(Enrollment, (me.id, course.id), with_for_update=lock):
            abort(403)
    else:
        owner(course)


def revoke(uid):
    Session.query.filter_by(user_id=uid, revoked=False).update({"revoked": True})


@bp.get("/")
@bp.get("/courses")
def home():
    q = Course.query
    if not me.is_authenticated or me.kind == "student":
        q = q.filter_by(archived=False)
    elif me.kind == "teacher":
        q = q.filter_by(teacher_id=me.id)
    return page("home.html", courses=q.order_by(Course.id).all())


@bp.route("/register", methods=["GET", "POST"])
def register():
    if me.is_authenticated:
        abort(403)
    if request.method == "POST":
        name = field("login", 32).lower()
        password = field("password", 128, strip=False)
        if not re.fullmatch("[a-z][a-z0-9_]{2,31}", name) or len(password) < 10:
            abort(400)
        phones = request.form.getlist("phone")
        phone = phones[0] if phones else ""
        if len(phones) > 1 or (phone and not re.fullmatch(r"\+7[0-9]{10}", phone)):
            audit("http.400")
            db.session.commit()
            return page("login.html", register=True, phone_error=True), 400
        user = User(login=name, password_hash=hasher.hash(password),
                    role=Role.query.filter_by(name="student").one(),
                    phone=box().encrypt(phone.encode()).decode() if phone else None)
        db.session.add(user)
        return save("register", None, "/login")
    return page("login.html", register=True)


@bp.route("/login", methods=["GET", "POST"])
def signin():
    if me.is_authenticated:
        return redirect("/me")
    if request.method == "POST":
        user = User.query.filter_by(login=field("login", 32).lower()).with_for_update(read=True).first()
        password = field("password", 128, strip=False)
        try:
            valid = hasher.verify(user.password_hash if user else dummy_hash, password)
        except VerificationError:
            valid = False
        if not user or not valid or user.blocked:
            blocked = bool(user and valid and user.blocked)
            audit("login.failed.blocked" if blocked else "login.failed")
            db.session.commit()
            return page("login.html", failed=True, blocked=blocked), 401
        session.clear()
        session.permanent = True
        session["sid"] = secrets.token_urlsafe(32)
        login_user(user)
        db.session.add(Session(id=digest(), user_id=user.id,
                               expires=now() + current_app.permanent_session_lifetime))
        return save("login.ok", user.id, "/me")
    return page("login.html")


@bp.post("/logout")
@login_required
def logout():
    audit("logout")
    db.session.get(Session, digest()).revoked = True
    logout_user()
    session.clear()
    db.session.commit()
    return redirect("/", 303)


@bp.get("/me")
@login_required
def profile():
    q = Course.query
    if me.kind == "student":
        q = q.join(Enrollment).filter(Enrollment.student_id == me.id)
    elif me.kind == "teacher":
        q = q.filter_by(teacher_id=me.id)
    phone = box().decrypt(me.phone.encode()).decode() if me.phone else ""
    return page("home.html", profile=True, courses=q.order_by(Course.id).all(), phone=phone)


@bp.route("/course/new", methods=["GET", "POST"])
@bp.route("/course/<int:key>/edit", methods=["GET", "POST"])
@roles("teacher", "admin")
def edit_course(key=None):
    course = get(Course, key, request.method == "POST") if key is not None else Course()
    if key is not None:
        owner(course)
    if request.method == "POST":
        teacher = me if me.kind == "teacher" else db.get_or_404(
            User, number(field("teacher", 9)), with_for_update={"read": True})
        if teacher.kind != "teacher" or teacher.blocked:
            abort(400)
        course.teacher_id = teacher.id
        course.title = field("title", 160)
        course.description = field("description", 2000)
        course.archived = "archived" in request.form
        db.session.add(course)
        db.session.flush()
        return save("course.save", course.id, "/me")
    teachers = User.query.join(Role).filter(Role.name == "teacher", User.blocked.is_(False)).all()
    return page("edit.html", kind_item="course", obj=course, teachers=teachers)


@bp.post("/course/<int:key>/join")
@roles("student")
def join(key):
    course = get(Course, key, True)
    if course.archived:
        abort(403)
    if not db.session.get(Enrollment, (me.id, key)):
        db.session.add(Enrollment(student_id=me.id, course_id=key))
    return save("course.join", key, "/me")


def mutable(lab):
    if Submission.query.filter_by(lab_id=lab.id).first():
        abort(409)


@bp.route("/course/<int:key>/new", methods=["GET", "POST"])
@bp.route("/lab/<int:key>/edit", methods=["GET", "POST"])
@roles("teacher", "admin")
def edit_lab(key):
    if request.path.endswith("/new"):
        course = get(Course, key, request.method == "POST")
        lab = Lab(course_id=course.id)
    else:
        lab = get(Lab, key, True)
        course = course_for_access(lab.course_id)
        owner(course)
        mutable(lab)
    owner(course)
    if request.method == "POST":
        lab.title = field("title", 160)
        lab.prompt = field("prompt", 6000)
        db.session.add(lab)
        db.session.flush()
        return save("lab.save", lab.id, f"/lab/{lab.id}")
    return page("edit.html", obj=lab, kind_item="lab")


@bp.route("/lab/<int:key>/case", methods=["GET", "POST"])
@bp.route("/case/<int:key>/edit", methods=["GET", "POST"])
@roles("teacher", "admin")
def edit_case(key):
    item = Example(lab_id=key) if request.path.endswith("/case") else get(Example, key)
    lab = get(Lab, item.lab_id, True)
    owner(course_for_access(lab.course_id))
    mutable(lab)
    if request.method == "POST":
        if not item.id and len(lab.cases) >= 10:
            abort(409)
        item.stdin = field("stdin", 4096, False, False).replace("\r\n", "\n")
        item.expected = field("expected", 4096, False, False).replace("\r\n", "\n")
        db.session.add(item)
        db.session.flush()
        return save("case.save", item.id, f"/lab/{lab.id}")
    return page("edit.html", obj=item, kind_item="case")


@bp.post("/case/<int:key>/delete")
@roles("teacher", "admin")
def drop_case(key):
    item = get(Example, key)
    lab = get(Lab, item.lab_id, True)
    owner(course_for_access(lab.course_id))
    mutable(lab)
    db.session.delete(item)
    return save("case.delete", key, f"/lab/{lab.id}")


@bp.route("/lab/<int:key>", methods=["GET", "POST"])
@login_required
def laboratory(key):
    lab = get(Lab, key, request.method == "POST")
    course = course_for_access(lab.course_id)
    membership(course)
    if request.method == "POST":
        if me.kind != "student" or course.archived:
            abort(403)
        if not lab.cases:
            abort(409)
        code = field("code", 16384, strip=False)
        attempt = Submission(student_id=me.id, lab_id=key, code=code)
        db.session.add(attempt)
        db.session.flush()
        return save("submission.create", attempt.id, f"/attempt/{attempt.id}")
    return page("lab.html", lab=lab, locked=bool(Submission.query.filter_by(lab_id=key).first()))


@bp.get("/history")
@bp.get("/grades")
@login_required
def history():
    q = Submission.query.join(Lab).join(Course)
    if me.kind == "student":
        q = q.filter(Submission.student_id == me.id)
    if me.kind == "teacher":
        q = q.filter(Course.teacher_id == me.id)
    if request.path == "/grades":
        q = q.join(Grade)
    if request.args.get("lab"):
        q = q.filter(Submission.lab_id == number(request.args["lab"]))
    return page("history.html", items=db.paginate(q.statement.order_by(
        Submission.created.desc(), Submission.id.desc()), per_page=20))


@bp.get("/attempt/<int:key>")
@login_required
def attempt(key):
    item = get(Submission, key)
    if me.kind == "student":
        if item.student_id != me.id:
            abort(403)
    else:
        owner(item.lab.course)
    passed = sum(r.verdict == "ok" for r in item.results)
    return page("attempt.html", item=item, passed=passed)


@bp.post("/attempt/<int:key>/grade")
@roles("teacher")
def grade(key):
    item = get(Submission, key, True)
    owner(course_for_access(item.lab.course_id))
    if item.status in ("queued", "running", "infra"):
        abort(409)
    mark = number(field("mark", 1))
    if not 2 <= mark <= 5:
        abort(400)
    item.grade = item.grade or Grade()
    item.grade.teacher_id = me.id
    item.grade.mark = mark
    item.grade.comment = field("comment", 2000, False)
    item.grade.changed = now()
    return save("grade.save", key, f"/attempt/{key}")


def role_links():
    # Same predicates for the form and the server-side prohibition.
    return {
        "назначен преподавателем курса": Course.teacher_id,
        "записан на курс": Enrollment.student_id,
        "есть сдачи": Submission.student_id,
        "выставлял оценки": Grade.teacher_id,
    }


@bp.get("/admin")
@roles("admin")
def admin():
    reasons = {}
    for reason, column in role_links().items():
        for uid in db.session.scalars(db.select(column).distinct()):
            reasons.setdefault(uid, []).append(reason)
    return page("admin.html", users=User.query.order_by(User.id).all(), reasons=reasons)


@bp.post("/admin/<int:key>")
@roles("admin")
def manage(key):
    if key == me.id:
        abort(403)
    if key > 2147483647:
        abort(404)
    # Two administrators can submit forms for each other. Do not deadlock
    # on the shared actor locks held until the end of each write request.
    try:
        user = db.get_or_404(User, key, with_for_update={"nowait": True})
    except OperationalError as error:
        if error.orig.pgcode == "55P03":
            abort(409)
        raise
    role = Role.query.filter_by(name=field("role", 10)).first_or_404()
    if role.id != user.role_id and any(db.session.scalar(db.select(column).where(
            column == key).limit(1)) for column in role_links().values()):
        abort(409)
    user.role = role
    user.blocked = "blocked" in request.form
    revoke(key)
    return save("user." + role.name + (".blocked" if user.blocked else ".active"), key, "/admin")


@bp.get("/events")
@roles("admin")
def events():
    return page("events.html", items=db.paginate(db.select(Event).order_by(Event.id.desc()), per_page=30))


@bp.get("/stats")
@roles("teacher", "admin")
def stats():
    f = db.func
    courses = Course.query
    if me.kind == "teacher":
        courses = courses.filter_by(teacher_id=me.id)
    filters = {}
    for name in ("course", "lab"):
        if len(request.args.getlist(name)) > 1:
            abort(400)
        if request.args.get(name):
            filters[name] = number(request.args[name])
    # Check explicit filters before aggregates. Lock the authorized courses
    # through rendering to avoid mixing data across a concurrent reassignment.
    courses = courses.order_by(Course.id).with_for_update(read=True).all()
    ids = [c.id for c in courses]
    if "course" in filters and filters["course"] not in ids:
        get(Course, filters["course"])  # 404 if absent
        abort(403)
    if "lab" in filters:
        lab = get(Lab, filters["lab"])
        if lab.course_id not in ids:
            abort(403)
        if "course" in filters and lab.course_id != filters["course"]:
            abort(400)
    labs = Lab.query.filter(Lab.course_id.in_(ids))
    q = db.session.query(Submission).join(Lab).outerjoin(Grade).filter(Lab.course_id.in_(ids))
    for name, col in [("course", Lab.course_id), ("lab", Lab.id)]:
        if name in filters:
            q = q.filter(col == filters[name])
    day = f.date(f.timezone("UTC", Submission.created))
    for key in ("since", "until"):
        if request.args.get(key):
            try:
                value = date.fromisoformat(request.args[key])
            except ValueError:
                abort(400)
            q = q.filter(day >= value if key == "since" else day <= value)
    total, students, avg = q.with_entities(f.count(Submission.id), f.count(
        db.distinct(Submission.student_id)), f.avg(Grade.mark)).one()

    def grouped(col, query):
        return [(str(k), n) for k, n in query.with_entities(col, f.count(Submission.id)).group_by(col).order_by(col)]

    charts = [("Оценки", grouped(Grade.mark, q.filter(Grade.mark.isnot(None)))),
              ("Результаты проверки", [(labels[k], v) for k, v in grouped(Submission.status, q)]),
              ("Сдачи по дням · UTC", grouped(day, q))]
    return page("stats.html", courses=courses, labs=labs.all(), total=total,
                students=students, avg=round(avg, 2) if avg is not None else "—", charts=charts)

