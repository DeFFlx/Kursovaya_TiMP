"""Deterministic teaching data. No student programs run during seeding."""
import os
from datetime import timedelta
import click
from .models import (db, now, Course, Enrollment, Event, Example, Grade, Lab,
                     Role, Result, Submission, User)
from .routes import hasher

PROBLEMS = [
    ("Сумма чисел", "Выведите сумму двух целых чисел из одной строки.",
     [("2 3", "5"), ("-7 4", "-3"), ("0 0", "0")], "print(sum(map(int,input().split())))"),
    ("Квадрат", "Прочитайте одно целое число и выведите его квадрат.",
     [("3", "9"), ("-2", "4"), ("0", "0")], "print(int(input())**2)"),
    ("Обратный порядок", "Выведите символы введённой строки в обратном порядке.",
     [("код", "док"), ("abc", "cba"), ("x", "x")], "print(input()[::-1])"),
    ("Длина строки", "Выведите число символов строки без перевода строки.",
     [("кот", "3"), ("a b", "3"), ("", "0")], "print(len(input()))"),
]


def init_roles():
    for name in ("student", "teacher", "admin"):
        if not Role.query.filter_by(name=name).first():
            db.session.add(Role(name=name))
    db.session.commit()


def seed():
    init_roles()
    if Event.query.filter_by(action="seed.demo").first():
        return
    roles = {r.name: r for r in Role.query}
    password = os.environ["DEMO_PASSWORD"]
    if len(password) < 16:
        raise click.ClickException("DEMO_PASSWORD too short")

    def account(name, kind):
        if User.query.filter_by(login=name).first():
            raise click.ClickException("Demo login already in use")
        user = User(login=name, role=roles[kind], password_hash=hasher.hash(password))
        db.session.add(user)
        return user

    account("admin", "admin")
    teachers = [account(n, "teacher") for n in ("teacher", "mentor")]
    students = [account("student" if not i else f"student{i}", "student") for i in range(50)]
    for i, title in enumerate(("Python · Числа", "Python · Строки")):
        course = Course(title=title, description=("Целые числа, ввод и арифметика.",
                        "Индексы, срезы и длина последовательности.")[i], teacher=teachers[i])
        db.session.add(course)
        db.session.flush()
        for user in students:
            db.session.add(Enrollment(student_id=user.id, course_id=course.id))
        for name, prompt, tests, _ in PROBLEMS[i*2:i*2+2]:
            lab = Lab(title=name, prompt=prompt, course=course)
            db.session.add(lab)
            for data, answer in tests:
                db.session.add(Example(lab=lab, stdin=data+"\n", expected=answer))
    db.session.add(Event(action="seed.demo"))
    db.session.commit()


def generate():
    import random
    rng = random.Random(52)
    seed()
    if Submission.query.filter_by(synthetic=True).count():
        raise click.ClickException("Synthetic set already exists. Use clear-synthetic before regeneration.")
    students = [User.query.filter_by(login="student"+(str(i) if i else "")).one() for i in range(50)]
    labs = [Lab.query.join(Course).join(User).filter(
        Lab.title == t, User.login == ("teacher" if i < 2 else "mentor")).order_by(
            Lab.id).with_for_update(read=True, of=[Lab, Course]).first()
        for i, (t, *_rest) in enumerate(PROBLEMS)]
    if any(not user or user.kind != "student" for user in students):
        raise click.ClickException("Demo roles changed")
    if not all(labs) or any([(c.stdin, c.expected) for c in lab.cases] !=
                             [(v+"\n", a) for v, a in PROBLEMS[i][2]] for i, lab in enumerate(labs)):
        raise click.ClickException("Demo assignments changed")
    enrolled = {(e.student_id, e.course_id) for e in Enrollment.query.filter(
        Enrollment.course_id.in_({lab.course_id for lab in labs})).with_for_update(read=True)}
    if not all((u.id, lab.course_id) in enrolled for u in students for lab in labs):
        raise click.ClickException("Demo enrollments changed")
    base = now() - timedelta(days=60)
    attempts, outcomes, grades = [], [], []
    for i in range(5000):
        index = rng.randrange(4)
        lab = labs[index]
        status, code, mark = rng.choice([
            ("ok", PROBLEMS[index][3], 5), ("ok", PROBLEMS[index][3], 4),
            ("ok", PROBLEMS[index][3], 5), ("wrong", "print('???')", 3),
            ("error", "raise ValueError()", 2), ("timeout", "while True: pass", 2)])
        when = base + timedelta(minutes=rng.randrange(59*1440))
        attempt = Submission(student_id=students[i % 50].id, lab_id=lab.id, created=when,
                             synthetic=True, status=status, code=code)
        attempts.append(attempt)
        outcomes.append([case.id for case in lab.cases])
        grades.append((mark, lab.course.teacher_id))
    db.session.add_all(attempts)
    db.session.flush()
    db.session.execute(db.insert(Result), [
        dict(submission_id=a.id, example_id=c, verdict=a.status)
        for a, cases in zip(attempts, outcomes) for c in cases])
    db.session.execute(db.insert(Grade), [
        dict(submission_id=a.id, teacher_id=t, mark=m, comment="Учебный пример",
             changed=a.created+timedelta(minutes=30))
        for a, (m, t) in zip(attempts, grades)])
    db.session.add(Event(action="seed.synthetic"))
    db.session.commit()


def commands(app):
    app.cli.command("init-db")(init_roles)
    app.cli.command("seed-demo")(seed)

    @app.cli.command("populate")
    def populate():
        if not Submission.query.filter_by(synthetic=True).first():
            generate()
        count = Submission.query.filter_by(synthetic=True).count()
        click.echo(f"Synthetic submissions: {count}")
        if count < 5000:
            raise click.ClickException("Incomplete dataset")

    @app.cli.command("clear-synthetic")
    @click.confirmation_option(prompt="Delete only synthetic submissions and their grades/results?")
    def clear():
        ids = db.select(Submission.id).where(Submission.synthetic.is_(True))
        for model in (Grade, Result):
            model.query.filter(model.submission_id.in_(ids)).delete(synchronize_session=False)
        Submission.query.filter_by(synthetic=True).delete()
        db.session.add(Event(action="seed.clear"))
        db.session.commit()
