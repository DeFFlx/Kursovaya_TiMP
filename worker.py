import time
from datetime import timedelta
from pathlib import Path
from app import create_app
from app.models import db, Submission, Result, Event, now
from sandbox import verdict


def process_one():
    stale = Submission.query.filter(Submission.status == "running",
                                    Submission.started < now()-timedelta(minutes=5))
    for job in stale.with_for_update(skip_locked=True):
        job.status = "infra"
        db.session.add(Event(action="judge.stale", target=job.id))
    item = Submission.query.filter_by(status="queued").order_by(
        Submission.id).with_for_update(skip_locked=True).first()
    if not item:
        db.session.commit()
        return False
    item.status, item.started = "running", now()
    key, code = item.id, item.code
    cases = [(c.id, c.stdin, c.expected) for c in item.lab.cases]
    db.session.add(Event(action="judge.start", target=key))
    db.session.commit()
    outcomes = []
    for case_id, data, expected in cases:
        try:
            value = verdict(code, data, expected)
        except Exception:
            value = "infra"
        outcomes.append(Result(submission_id=key, example_id=case_id, verdict=value))
        if value == "infra":
            break
    item = db.session.get(Submission, key, with_for_update=True)
    if item.status == "running":
        db.session.add_all(outcomes)
        item.status = next((v for v in ("infra", "timeout", "output", "error", "wrong")
                            if any(r.verdict == v for r in outcomes)), "ok" if cases else "infra")
        db.session.add(Event(action="judge." + item.status, target=key))
    db.session.commit()
    return True


if __name__ == "__main__":
    app = create_app()
    while not Path(".run/stop").exists():
        with app.app_context():
            if not process_one():
                time.sleep(1)
