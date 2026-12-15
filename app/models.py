from datetime import datetime, timezone
from flask_login import UserMixin
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()
C, I, T, B = db.Column, db.Integer, db.Text, db.Boolean


def now():
    return datetime.now(timezone.utc)


def timestamp():
    return C(db.DateTime(timezone=True), nullable=False, default=now)


def fk(table, nullable=False):
    return C(I, db.ForeignKey(table + ".id"), nullable=nullable, index=True)


class Role(db.Model):
    id = C(I, primary_key=True)
    name = C(T, unique=True, nullable=False)
    __table_args__ = (db.CheckConstraint("name IN ('student','teacher','admin')"),)


class User(UserMixin, db.Model):
    __tablename__ = "account"
    id = C(I, primary_key=True)
    login = C(T, unique=True, nullable=False)
    password_hash = C(T, nullable=False)
    phone = C(T)
    blocked = C(B, nullable=False, default=False)
    role_id = fk("role")
    role = db.relationship(Role)

    @property
    def kind(self):
        return self.role.name


class Session(db.Model):
    __tablename__ = "web_session"
    id = C(T, primary_key=True)
    user_id = fk("account")
    expires = C(db.DateTime(timezone=True), nullable=False)
    revoked = C(B, nullable=False, default=False)


class Course(db.Model):
    id = C(I, primary_key=True)
    title = C(T, nullable=False)
    description = C(T, nullable=False)
    teacher_id = fk("account")
    teacher = db.relationship(User)
    archived = C(B, nullable=False, default=False)
    labs = db.relationship("Lab", back_populates="course", order_by="Lab.id")


class Enrollment(db.Model):
    student_id = C(I, db.ForeignKey("account.id"), primary_key=True)
    course_id = C(I, db.ForeignKey("course.id"), primary_key=True)


class Lab(db.Model):
    id = C(I, primary_key=True)
    course_id = fk("course")
    course = db.relationship(Course, back_populates="labs")
    title = C(T, nullable=False)
    prompt = C(T, nullable=False)
    cases = db.relationship("Example", back_populates="lab", order_by="Example.id")


class Example(db.Model):
    id = C(I, primary_key=True)
    lab_id = fk("lab")
    lab = db.relationship(Lab, back_populates="cases")
    stdin = C(T, nullable=False)
    expected = C(T, nullable=False)


class Submission(db.Model):
    id = C(I, primary_key=True)
    student_id = fk("account")
    student = db.relationship(User)
    lab_id = fk("lab")
    lab = db.relationship(Lab)
    code = C(T, nullable=False)
    created = timestamp()
    started = C(db.DateTime(timezone=True))
    status = C(T, nullable=False, default="queued", index=True)
    synthetic = C(B, nullable=False, default=False)
    results = db.relationship("Result", order_by="Result.example_id")
    grade = db.relationship("Grade", uselist=False)
    __table_args__ = (
        db.CheckConstraint("octet_length(code) BETWEEN 1 AND 16384"),
        db.CheckConstraint("status IN ('queued','running','ok','wrong','error','timeout','output','infra')"),
        db.Index("attempt_owner", "student_id", "lab_id", "created"),
    )


class Result(db.Model):
    submission_id = C(I, db.ForeignKey("submission.id"), primary_key=True)
    example_id = C(I, db.ForeignKey("example.id"), primary_key=True)
    verdict = C(T, nullable=False)
    __table_args__ = (db.CheckConstraint("verdict IN ('ok','wrong','error','timeout','output','infra')"),)


class Grade(db.Model):
    submission_id = C(I, db.ForeignKey("submission.id"), primary_key=True)
    teacher_id = fk("account")
    mark = C(I, nullable=False)
    comment = C(T, nullable=False)
    changed = timestamp()
    __table_args__ = (db.CheckConstraint("mark BETWEEN 2 AND 5"),)


class Event(db.Model):
    id = C(I, primary_key=True)
    actor_id = fk("account", True)
    action = C(T, nullable=False)
    target = C(I)
    created = timestamp()
