"""Initial PostgreSQL schema."""
from alembic import op
revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.execute("""CREATE TABLE role (
	id SERIAL NOT NULL, 
	name TEXT NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (name IN ('student','teacher','admin')), 
	UNIQUE (name)
)""")
    op.execute("""CREATE TABLE account (
	id SERIAL NOT NULL, 
	login TEXT NOT NULL, 
	password_hash TEXT NOT NULL, 
	phone TEXT, 
	blocked BOOLEAN NOT NULL, 
	role_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (login), 
	FOREIGN KEY(role_id) REFERENCES role (id)
)""")
    op.execute("""CREATE INDEX ix_account_role_id ON account (role_id)""")
    op.execute("""CREATE TABLE course (
	id SERIAL NOT NULL, 
	title TEXT NOT NULL, 
	description TEXT NOT NULL, 
	teacher_id INTEGER NOT NULL, 
	archived BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(teacher_id) REFERENCES account (id)
)""")
    op.execute("""CREATE INDEX ix_course_teacher_id ON course (teacher_id)""")
    op.execute("""CREATE TABLE event (
	id SERIAL NOT NULL, 
	actor_id INTEGER, 
	action TEXT NOT NULL, 
	target INTEGER, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(actor_id) REFERENCES account (id)
)""")
    op.execute("""CREATE INDEX ix_event_actor_id ON event (actor_id)""")
    op.execute("""CREATE TABLE web_session (
	id TEXT NOT NULL, 
	user_id INTEGER NOT NULL, 
	expires TIMESTAMP WITH TIME ZONE NOT NULL, 
	revoked BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES account (id)
)""")
    op.execute("""CREATE INDEX ix_web_session_user_id ON web_session (user_id)""")
    op.execute("""CREATE TABLE enrollment (
	student_id INTEGER NOT NULL, 
	course_id INTEGER NOT NULL, 
	PRIMARY KEY (student_id, course_id), 
	FOREIGN KEY(student_id) REFERENCES account (id), 
	FOREIGN KEY(course_id) REFERENCES course (id)
)""")
    op.execute("""CREATE TABLE lab (
	id SERIAL NOT NULL, 
	course_id INTEGER NOT NULL, 
	title TEXT NOT NULL, 
	prompt TEXT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(course_id) REFERENCES course (id)
)""")
    op.execute("""CREATE INDEX ix_lab_course_id ON lab (course_id)""")
    op.execute("""CREATE TABLE example (
	id SERIAL NOT NULL, 
	lab_id INTEGER NOT NULL, 
	stdin TEXT NOT NULL, 
	expected TEXT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(lab_id) REFERENCES lab (id)
)""")
    op.execute("""CREATE INDEX ix_example_lab_id ON example (lab_id)""")
    op.execute("""CREATE TABLE submission (
	id SERIAL NOT NULL, 
	student_id INTEGER NOT NULL, 
	lab_id INTEGER NOT NULL, 
	code TEXT NOT NULL, 
	created TIMESTAMP WITH TIME ZONE NOT NULL, 
	started TIMESTAMP WITH TIME ZONE, 
	status TEXT NOT NULL, 
	synthetic BOOLEAN NOT NULL, 
	PRIMARY KEY (id), 
	CHECK (octet_length(code) BETWEEN 1 AND 16384), 
	CHECK (status IN ('queued','running','ok','wrong','error','timeout','output','infra')), 
	FOREIGN KEY(student_id) REFERENCES account (id), 
	FOREIGN KEY(lab_id) REFERENCES lab (id)
)""")
    op.execute("""CREATE INDEX attempt_owner ON submission (student_id, lab_id, created)""")
    op.execute("""CREATE INDEX ix_submission_lab_id ON submission (lab_id)""")
    op.execute("""CREATE INDEX ix_submission_status ON submission (status)""")
    op.execute("""CREATE INDEX ix_submission_student_id ON submission (student_id)""")
    op.execute("""CREATE TABLE grade (
	submission_id INTEGER NOT NULL, 
	teacher_id INTEGER NOT NULL, 
	mark INTEGER NOT NULL, 
	comment TEXT NOT NULL, 
	changed TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (submission_id), 
	CHECK (mark BETWEEN 2 AND 5), 
	FOREIGN KEY(submission_id) REFERENCES submission (id), 
	FOREIGN KEY(teacher_id) REFERENCES account (id)
)""")
    op.execute("""CREATE INDEX ix_grade_teacher_id ON grade (teacher_id)""")
    op.execute("""CREATE TABLE result (
	submission_id INTEGER NOT NULL, 
	example_id INTEGER NOT NULL, 
	verdict TEXT NOT NULL, 
	PRIMARY KEY (submission_id, example_id), 
	CHECK (verdict IN ('ok','wrong','error','timeout','output','infra')), 
	FOREIGN KEY(submission_id) REFERENCES submission (id), 
	FOREIGN KEY(example_id) REFERENCES example (id)
)""")

def downgrade():
    op.drop_table("result")
    op.drop_table("grade")
    op.drop_table("submission")
    op.drop_table("example")
    op.drop_table("lab")
    op.drop_table("enrollment")
    op.drop_table("web_session")
    op.drop_table("event")
    op.drop_table("course")
    op.drop_table("account")
    op.drop_table("role")
