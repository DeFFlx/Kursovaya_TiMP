"""Verify read-only database checkpoints and the current run's reports."""
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from app import create_app, db
from sqlalchemy import text

LOGS = Path(__file__).resolve().parent / "logs"


def snapshot():
    with create_app().app_context(), db.engine.connect() as conn:
        conn.exec_driver_sql("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
        counts = conn.execute(text("""
            SELECT count(*) AS total, count(*) FILTER (WHERE synthetic) AS synthetic,
                   count(*) FILTER (WHERE NOT synthetic) AS regular,
                   (SELECT count(*) FROM public.grade) AS grades,
                   (SELECT count(*) FROM public.result) AS results,
                   (SELECT version_num FROM public.alembic_version) AS revision,
                   count(*) FILTER (WHERE status IN ('queued','running')) AS pending
            FROM public.submission
        """)).mappings().one()
        # The checkpoint contains only internal IDs, statuses and numeric marks.
        rows = conn.execute(text("""
            SELECT s.id, s.lab_id, s.student_id, s.status, g.teacher_id, g.mark,
                   count(r.example_id), count(*) FILTER (WHERE r.verdict='ok')
            FROM public.submission s
            LEFT JOIN public.grade g ON g.submission_id=s.id
            LEFT JOIN public.result r ON r.submission_id=s.id
            WHERE NOT s.synthetic
            GROUP BY s.id, g.teacher_id, g.mark ORDER BY s.id
        """))
        return dict(counts, regular_rows=[list(row) for row in rows])


def checkpoint(stage):
    state = snapshot()
    print(stage, {k: v for k, v in state.items() if k != "regular_rows"})
    (LOGS / (stage + ".json")).write_text(json.dumps(state, indent=2), encoding="utf-8")
    if state["pending"]:
        raise RuntimeError("Wait for pending attempts to finish before checking persistence")
    if state["synthetic"] < 5000:
        raise RuntimeError("Incomplete synthetic dataset")
    if stage == "after":
        if state != json.loads((LOGS / "before.json").read_text(encoding="utf-8")):
            raise RuntimeError("Database checkpoints differ. Inspect the two JSON files")
        print("Restart: counters and", len(state["regular_rows"]), "regular attempts match")


def validate_reports(logs):
    for filename, minimum in (("local.xml", 9), ("tests.xml", 33)):
        suite = ET.parse(logs / filename)
        cases = list(suite.iter("testcase"))
        if len(cases) < minimum or any(c.find(t) is not None for c in cases
                                       for t in ("failure", "error", "skipped")):
            raise RuntimeError("Incomplete pytest run: " + filename)
        names = {case.get("name") for case in cases}
        if not {"test_phone_form", "test_phone_rejected_directly", "test_command"}.issubset(names):
            raise RuntimeError("Missing registration or sandbox checks: " + filename)
        if filename == "tests.xml" and not {"test_worker", "test_competing_changes",
                "test_register_phone", "test_isolation[network]",
                "test_seed_integrity", "test_stats_scope", "test_login_rejections_and_unblock"
                }.issubset(names):
            raise RuntimeError("Missing regression or worker test")
        print(filename, len(cases), "passed")
    report = json.loads((logs / "postman.json").read_text(encoding="utf-8"))
    collection = json.loads((LOGS.parent / "courses.postman_collection.json").read_text(encoding="utf-8"))
    if report["failures"] or report["passed"] != 16 or len(report["executions"]) != 16:
        raise RuntimeError("Incomplete Newman run")
    for item, run in zip(collection["item"], report["executions"], strict=True):
        checks = run["checks"]
        if (item["name"] != run["name"] or not checks or not all(c["ok"] for c in checks)
                or "HTTP " + str(run["status"]) not in {c["name"] for c in checks}):
            raise RuntimeError("Newman response or assertion mismatch")
    print("Newman JSON verified: 16/16")


if __name__ == "__main__":
    if sys.argv[1:] in (["before"], ["after"]):
        checkpoint(sys.argv[1])
    elif sys.argv[1:] == ["reports"]:
        validate_reports(LOGS)
    else:
        raise SystemExit("Use before, after or reports")
