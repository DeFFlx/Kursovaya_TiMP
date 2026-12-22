"""Exercise the real local UI in Edge or Chromium. Dedicated browser profile, no personal cookies."""
import json
import os
import sys
import threading
import time
from pathlib import Path
from playwright.sync_api import sync_playwright
from werkzeug.serving import make_server
from app import create_app
from app.models import Submission, Grade, Result, Course, Lab, db, User


out = Path("logs")
app = create_app()
base = "https://127.0.0.1:5053"


def capture(page):
    def go(path):
        page.goto(base + path)
        page.wait_for_load_state("networkidle")

    def snap(name):
        page.screenshot(path=str(out / (name+".png")), full_page=False)

    def signin(login):
        go("/login")
        page.fill("[name=login]", login)
        page.fill("[name=password]", os.environ["DEMO_PASSWORD"])
        page.locator("main button").click()
        page.wait_for_url(base+"/me")

    def logout():
        page.locator("header button").click()
        page.wait_for_url(base+"/")

    with app.app_context():
        q = Submission.query.filter_by(synthetic=True)
        stats = {"synthetic": q.count(), "students": q.with_entities(Submission.student_id).distinct().count(),
                 "grades": Grade.query.join(Submission).filter(Submission.synthetic.is_(True)).count(),
                 "results": Result.query.join(Submission).filter(Submission.synthetic.is_(True)).count(),
                 "by_status": dict(q.with_entities(Submission.status, db.func.count()).group_by(Submission.status).all()),
                 "by_grade": dict(q.join(Grade).with_entities(Grade.mark, db.func.count()).group_by(Grade.mark).all())}
        print(stats)
        (out/"counts.json").write_text(json.dumps(stats, indent=2))
        assert stats["synthetic"] >= 5000 and stats["results"] == 3*stats["synthetic"]
        lab = Lab.query.join(Course).join(User).filter(User.login=="teacher", Lab.title=="Сумма чисел").first()
        key = lab.id
    go("/")
    snap("catalog")
    signin("student")
    snap("cabinet")
    go(f"/lab/{key}")
    page.fill("[name=code]", "a, b = map(int, input().split())\nprint(a + b)")
    snap("submission")
    page.locator("main button").click()
    page.wait_for_url("**/attempt/*")
    path = page.url[len(base):]
    for _ in range(45):
        status = page.locator("#verdict").get_attribute("data-status")
        if status not in ("queued", "running"):
            break
        time.sleep(1)
    snap("result")
    logout()
    signin("student1")
    assert page.goto(base+path).status == 403
    snap("forbidden")
    logout()
    signin("teacher")
    go(path)
    if status == "ok":
        page.fill("[name=mark]", "5")
        page.fill("[name=comment]", "Все три примера пройдены. Решение принято.")
        page.locator("main button").click()
        page.get_by_text("Оценка · 5").wait_for()
        snap("grade")
    logout()
    signin("admin")
    go("/stats")
    assert page.evaluate("document.querySelectorAll('canvas').length===3 && !!window.Chart")
    snap("analytics")
    go("/events")
    snap("events")
    if status != "ok":
        raise RuntimeError("Submission verdict: " + status)
    print("UI checks passed:", path)


if __name__ == "__main__":
    server = make_server("127.0.0.1", 5053, app, threaded=True, ssl_context="adhoc")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            channel = None if sys.platform == "darwin" else "msedge"
            browser = pw.chromium.launch(channel=channel, headless=True, chromium_sandbox=True)
            page = browser.new_page(ignore_https_errors=True, viewport={"width":1440,"height":1080})
            page.set_default_timeout(12000)
            capture(page)
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
