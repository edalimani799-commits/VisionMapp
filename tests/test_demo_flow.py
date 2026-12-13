"""
VisionMap AI – the whole demo story, step by step, as an automatic test (8 Dec).

Run from the project folder:   python tests/test_demo_flow.py
Works on a COPY of data/visionmap.db in a temporary folder: your real data is never changed.
Story: Admin makes a survey -> students answer -> the AI analysis waits for settled answers -> Admin closes,
reopens, archives, restores and deletes it. Plus: nobody but the Admin can do these steps.
"""
import hashlib
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="vmtest_")
os.makedirs(os.path.join(TMP, "data"))
shutil.copy(os.path.join(ROOT, "data", "visionmap.db"), os.path.join(TMP, "data", "visionmap.db"))
os.chdir(TMP)

import streamlit as st  # noqa: E402
st.session_state = {}

from utils.database import get_conn, init_db  # noqa: E402

init_db()
from utils import auto_ai  # noqa: E402
from utils import storage as S  # noqa: E402
from utils.student_data import student_surveys  # noqa: E402

results = []


def check(name, expected, fn):
    try:
        real = fn()
        ok = real is True or real == expected
        real = "OK" if real is True else real
    except (S.NotAllowed, S.AlreadySubmitted, S.SurveyNotAvailable, S.NotYourChild) as problem:
        real, ok = f"{type(problem).__name__}: {problem}", expected.startswith("refused")
    except Exception as problem:  # noqa: BLE001 - a crash is always a FAIL
        real, ok = f"CRASH {type(problem).__name__}: {problem}", False
    results.append(ok)
    print(f"[{'PASS' if ok else 'FAIL'}] {name}\n        expected: {expected}\n        real:     {real}")


def q(sql, *args):
    conn = get_conn()
    try:
        with conn:
            return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def h(code):
    return hashlib.sha256(code.encode()).hexdigest()


future = (datetime.now() + timedelta(days=3)).strftime("%Y-%m-%d") + " 23:59"
past = (datetime.now() - timedelta(days=3)).strftime("%Y-%m-%d") + " 23:59"
cls = q("SELECT c.id, c.name FROM classes c JOIN students st ON st.class_id = c.id AND st.active = 1 "
        "GROUP BY c.id HAVING COUNT(*) >= 6 LIMIT 1")[0]
kids = [r["username"] for r in q("SELECT username FROM students WHERE class_id = ? AND active = 1 LIMIT 6", cls["id"])]
src = q("SELECT id FROM surveys LIMIT 1")[0]["id"]

# ---------- nobody but the Admin ----------
st.session_state["host_ok"] = False
check("Not Admin: duplicate a survey", "refused", lambda: S.duplicate_survey(src))
check("Not Admin: publish a survey", "refused", lambda: S.publish_survey(src))
check("Not Admin: delete a survey", "refused", lambda: S.delete_survey(src))

# ---------- the Admin makes and publishes a survey ----------
st.session_state["host_ok"] = True
sid = S.duplicate_survey(src)
check("Admin creates a draft (copy)", "draft", lambda: q("SELECT status FROM surveys WHERE id = ?", sid)[0]["status"])
S.update_survey(sid, "Demo flow test", "Fractions", [cls["name"]], ["understood", "clarity", "needs_example"], future)
check("Admin edits the draft (3 questions, 1 class)", "understood,clarity,needs_example",
      lambda: q("SELECT questions FROM surveys WHERE id = ?", sid)[0]["questions"])
check("More than 10 questions is refused", "refused",
      lambda: S.update_survey(sid, "x", "y", [cls["name"]], (list(S.QUESTION_BANK) * 2)[:11], future))
check("Publishing with a deadline in the past is refused", "refused", lambda: S.publish_survey(sid, past))
check("Admin publishes", "published", lambda: S.publish_survey(sid, future) or
      q("SELECT status FROM surveys WHERE id = ?", sid)[0]["status"])

# ---------- students answer ----------
for i, user in enumerate(kids[:5]):
    S.submit_survey(user, sid, {"understood": ["Yes, completely", "Partly"][i % 2], "clarity": str(3 + i % 3),
                                "needs_example": "Yes"}, False, h(f"FLOW{i}"), seen_questions="understood,clarity,needs_example")
check("5 students answered", "5", lambda: str(len(q("SELECT 1 FROM responses WHERE survey_id = ?", sid))))
check("Survey is locked after the first answer", "refused",
      lambda: S.update_survey(sid, "Changed", "y", [cls["name"]], ["understood"], future))
check("A student sees it as Completed", "done",
      lambda: next(s for s in student_surveys(q("SELECT id FROM students WHERE username = ?", kids[0])[0]["id"])
                   if s["survey_id"] == sid)["state"])
check("A student cannot answer twice", "refused",
      lambda: S.submit_survey(kids[0], sid, {"understood": "No"}, False, h("AGAIN")))

# ---------- automatic AI: refreshed about every minute while answers arrive ----------
check("5 answers and no analysis yet: analysed in the next round", "ready",
      lambda: "ready" if sid in [c["id"] for c in auto_ai._candidates()] else "not ready")
S.save_insight(sid, "test-model", "**Strengths**\n- test", data_hash=S.survey_data_hash(sid))
check("Same answers are never analysed twice (cache)", "cached",
      lambda: "cached" if sid not in [c["id"] for c in auto_ai._candidates()] else "again")
S.update_answers(h("FLOW0"), {"understood": "No", "clarity": "2", "needs_example": "Yes"}, survey_id=sid)
check("New answer less than a minute after the last analysis: waits for the next minute", "waits",
      lambda: "waits" if sid not in [c["id"] for c in auto_ai._candidates()] else "analyses again at once")
q("UPDATE ai_insights SET created_at = ? WHERE survey_id = ?",
  (datetime.now() - timedelta(minutes=2)).strftime("%Y-%m-%d %H:%M:%S"), sid)
check("One minute later the new answers are analysed", "ready",
      lambda: "ready" if sid in [c["id"] for c in auto_ai._candidates()] else "not ready")
S.save_insight(sid, "test-model", "**Strengths**\n- test 2", data_hash=S.survey_data_hash(sid))

# ---------- close, reopen, archive, restore, delete ----------
S.close_survey(sid)
check("Admin closes the survey", "closed", lambda: S.survey_state(q("SELECT * FROM surveys WHERE id = ?", sid)[0]))
check("A student cannot answer a closed survey", "refused",
      lambda: S.submit_survey(kids[5], sid, {"understood": "No"}, False, h("LATE")))
check("Reopen with a deadline in the past is refused", "refused", lambda: S.reopen_survey(sid, past))
S.reopen_survey(sid, future)
check("Reopen with a new future deadline", "open", lambda: S.survey_state(q("SELECT * FROM surveys WHERE id = ?", sid)[0]))
S.archive_survey(sid)
check("Archive keeps the answers", "5", lambda: str(len(q("SELECT 1 FROM responses WHERE survey_id = ?", sid))))
S.restore_survey(sid)
check("Restore makes it a Draft without deadline", "draft / None",
      lambda: "{status} / {deadline}".format(**dict(q("SELECT status, deadline FROM surveys WHERE id = ?", sid)[0])))
check("Delete summary counts what will be removed", "5 responses, 2 AI analysis",
      lambda: "{responses} responses, {n} AI analysis".format(n=S.survey_delete_summary(sid)["AI analyses"],
                                                             **S.survey_delete_summary(sid)))
S.archive_survey(sid)
S.delete_survey(sid)
check("Permanent delete removes survey, answers and analyses", "0 / 0 / 0",
      lambda: " / ".join(str(len(q(f"SELECT 1 FROM {t} WHERE {c} = ?", sid))) for t, c in
                         (("surveys", "id"), ("responses", "survey_id"), ("ai_insights", "survey_id"))))
check("The delete is written to the access log", "logged",
      lambda: "logged" if q("SELECT 1 FROM audit_log WHERE action = 'delete_survey' AND target_id = ?", sid) else "missing")

print(f"\n{sum(results)} of {len(results)} checks passed.")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if all(results) else 1)
