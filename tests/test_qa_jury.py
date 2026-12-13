"""
VisionMap AI – full jury QA pass (13 Dec): permissions, flows and database integrity.

Run from the project folder:   python tests/test_qa_jury.py
It works on a COPY of data/visionmap.db in a temporary folder: your real data is never changed.
Every check prints: expected result, real result, PASS/FAIL.
"""
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
TMP = tempfile.mkdtemp(prefix="vmtest_")
os.makedirs(os.path.join(TMP, "data"))
shutil.copy(os.path.join(ROOT, "data", "visionmap.db"), os.path.join(TMP, "data", "visionmap.db"))
os.chdir(TMP)  # the app opens data/visionmap.db relative to the working folder -> the copy

import streamlit as st  # noqa: E402
st.session_state = {}  # a plain dict stands in for one browser session (no "streamlit run" needed)

from utils.database import get_conn, init_db  # noqa: E402

init_db()
from utils import notifications as N  # noqa: E402
from utils import storage as S  # noqa: E402

results = []


def check(name, expected, fn):
    try:
        real = fn()
        ok = real is True or real == expected
        real = "OK" if real is True else real
    except (S.NotAllowed, S.AlreadySubmitted, S.NotYourChild) as problem:  # a refusal by the app's own rules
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


def n(sql, *args):
    return str(len(q(sql, *args)))


def host(on):
    st.session_state["host_ok"] = on


# ================= PHASE 4: database integrity =================
check("Database file is not damaged", "ok", lambda: q("PRAGMA integrity_check")[0][0])
check("No broken links between tables (foreign keys)", "0", lambda: str(len(q("PRAGMA foreign_key_check"))))
check("Migrations can run again safely", "ok", lambda: (init_db(), init_db(), "ok")[2])
check("Every completion has exactly one anonymous answer (same count per survey and class)", "0 differences",
      lambda: n("SELECT c.survey_id, c.class_id FROM completions c GROUP BY 1, 2 HAVING COUNT(*) != "
                "(SELECT COUNT(*) FROM responses r WHERE r.survey_id = c.survey_id AND r.class_id = c.class_id)")
      + " differences")
check("A student completed a survey at most once", "0", lambda: str(len(q(
    "SELECT survey_id, student_id FROM completions GROUP BY 1, 2 HAVING COUNT(*) > 1"))))
check("Anonymous answers have no student column", "no student column",
      lambda: "no student column" if not [c for c in q("PRAGMA table_info(responses)")
                                          if "student" in c["name"]] else "student column found")
for table in ("students", "teachers", "parents"):
    check(f"{table}: no password stored as plain text", "all hashed",
          lambda t=table: "all hashed" if all((r["password_hash"] or "").count("$") >= 2 or len(r["password_hash"] or "") >= 40
                                             for r in q(f"SELECT password_hash FROM {t} WHERE password_hash IS NOT NULL"))
          else "plain text found")
    check(f"{table}: the password safe copy is encrypted", "encrypted",
          lambda t=table: "encrypted" if all(not r["password_secret"] or len(r["password_secret"]) > 40
                                             for r in q(f"SELECT password_secret FROM {t}")) else "readable")
check("Messages point to people that exist", "0 orphans", lambda: n(
    "SELECT id FROM messages m WHERE (to_role = 'student' AND to_id NOT IN (SELECT id FROM students)) "
    "OR (to_role = 'teacher' AND to_id NOT IN (SELECT id FROM teachers)) "
    "OR (to_role = 'parent' AND to_id NOT IN (SELECT id FROM parents))") + " orphans")
check("Help requests belong to existing students", "0 orphans", lambda: n(
    'SELECT id FROM help_requests WHERE student_id NOT IN (SELECT id FROM students)') + " orphans")
check("Action plans belong to existing surveys and teachers", "0 orphans", lambda: n(
    'SELECT id FROM action_plans WHERE survey_id NOT IN (SELECT id FROM surveys) '
    'OR teacher_id NOT IN (SELECT id FROM teachers)') + " orphans")
check("Stored statuses are only the known values", "all known", lambda: "all known" if not q(
    "SELECT 1 FROM surveys WHERE status NOT IN ('draft', 'published', 'closed', 'archived') UNION ALL "
    "SELECT 1 FROM help_requests WHERE status NOT IN ('new', 'in_progress', 'resolved', 'closed') UNION ALL "
    "SELECT 1 FROM password_requests WHERE status NOT IN ('pending', 'approved', 'rejected', 'completed')")
      else "unknown status found")
check("At most one SENT report per survey", "0", lambda: str(len(q(
    "SELECT survey_id FROM ai_insights WHERE shared_at IS NOT NULL GROUP BY 1 HAVING COUNT(*) > 1"))))

# ================= PHASE 2: who sees what (forged ids) =================
host(False)
pair = q("SELECT pc.parent_id, pc.student_id FROM parent_children pc LIMIT 1")
if pair:
    pid, kid = pair[0]["parent_id"], pair[0]["student_id"]
    stranger = q("SELECT id FROM students WHERE id NOT IN (SELECT student_id FROM parent_children WHERE parent_id = ?) "
                 "LIMIT 1", pid)[0]["id"]
    check("Parent: class overview of a child that is not mine", "refused",
          lambda: S.parent_class_overview(pid, stranger))
    check("Parent: child info of a child that is not mine", "refused", lambda: S.parent_child_info(pid, stranger))
    check("Parent: class overview of my child works", "list", lambda: "list" if isinstance(
        S.parent_class_overview(pid, kid), list) else "no list")
    check("Parent: class overview never shows a group under 5 answers", "hidden",
          lambda: "hidden" if all(o.get("hidden") or o.get("responses", o.get("n", 5)) >= 5
                                  for o in S.parent_class_overview(pid, kid)) else "small group shown")
check("Not Admin: list all action plans", "refused", lambda: S.all_action_plans())
check("Not Admin: mark a plan read", "refused", lambda: S.mark_plan_read(1))
for label, fn in (("deletion history", S.deletion_history), ("access log", S.recent_actions),
                  ("all parents", S.all_parents), ("parents list", S.load_parents), ("all accounts", S.all_accounts),
                  ("saved survey forms", S.autosaved_survey_forms), ("password requests", N.password_requests),
                  ("sent messages", N.sent_messages), ("teacher report table", N.teacher_report_rows)):
    check(f"Not Admin: read the {label}", "refused", fn)

# teacher: groups under 5 and free text
import pandas as pd  # noqa: E402
from reports import common_topics  # noqa: E402
one = pd.DataFrame({"difficult_part": ["my own secret sentence", "fractions", "Fractions ", "", "equations"]})
check("Teacher sees a difficult topic only when 2+ students wrote it", "['fractions']",
      lambda: str(list(common_topics(one).index)))
check("One student's own words are never shown as a topic", "not shown",
      lambda: "not shown" if "my own secret sentence" not in common_topics(one).index else "shown")

# AI text is checked by the app: no copied student sentences
from utils.ai import QUOTE_NOTE, remove_quotes  # noqa: E402
stats = {"anonymous_written_answers": {"Difficult parts": ["I did not understand how to divide two fractions at all",
                                                           "fractions"]}}
ai_text = "**Difficulties**\n- One student wrote: I did not understand how to divide two Fractions at all.\n- Fractions were hard."
clean = remove_quotes(ai_text, stats)
check("AI text: a copied student sentence (5+ words) is removed by the app", "removed",
      lambda: "removed" if "divide two fractions" not in clean.lower() and QUOTE_NOTE in clean else clean)
check("AI text: theme words and the AI's own words stay", "kept",
      lambda: "kept" if "Fractions were hard." in clean and "**Difficulties**" in clean else clean)
check("AI text without quotes is not changed", "same",
      lambda: "same" if remove_quotes("- Many students found fractions hard.", stats) ==
      "- Many students found fractions hard." else "changed")

# ================= PHASE 3: flows =================
host(True)
tch = q("SELECT s.teacher_id FROM surveys s WHERE s.teacher_id IS NOT NULL AND (SELECT COUNT(*) FROM responses r "
        "WHERE r.survey_id = s.id) >= 5 GROUP BY 1 LIMIT 1")[0]["teacher_id"]
rs = q("SELECT s.id FROM surveys s WHERE s.teacher_id = ? AND (SELECT COUNT(*) FROM responses r "
       "WHERE r.survey_id = s.id) >= 5 LIMIT 1", tch)[0]["id"]
q("DELETE FROM action_plans WHERE survey_id = ?", rs)
q("UPDATE ai_insights SET shared_at = NULL, shared_batch = NULL WHERE survey_id = ?", rs)
q("DELETE FROM messages WHERE category = 'AI Report' AND to_role = 'teacher' AND to_id = ? AND title LIKE ?", tch, "%")
S.save_insight(rs, "### Strengths\n- qa", "qa-model")
q("UPDATE surveys SET status = 'closed' WHERE id = ?", rs)
check("Edit a sent (not Draft) survey", "refused", lambda: S.update_survey(rs, "t", "t", ["1A"], [], None))
check("Before sending: status is Ready or Reviewed", "ready", lambda: "ready" if N.report_row(rs)["state"] in
      ("ready", "reviewed") else N.report_row(rs)["state"])
before = len(q("SELECT id FROM messages"))
N.send_teacher_report(rs)
check("Send succeeds: status Sent to Teacher", "sent", lambda: N.report_row(rs)["state"])
check("Exactly one message was created (only for this teacher)", "1 to teacher",
      lambda: f"{len(q('SELECT id FROM messages')) - before} to "
              f"{'teacher' if q('SELECT to_role FROM messages ORDER BY id DESC LIMIT 1')[0][0] == 'teacher' else 'other'}")
check("Second send is refused", "refused", lambda: N.send_teacher_report(rs))
check("No duplicate message after the refused send", "same count",
      lambda: "same count" if len(q("SELECT id FROM messages")) - before == 1 else "duplicate")
host(False)
batch = q("SELECT shared_batch FROM ai_insights WHERE survey_id = ? AND shared_at IS NOT NULL", rs)[0][0]
rep = next(m for m in N.messages_for("teacher", tch) if m.get("category") == "AI Report" and m["batch_id"] == batch)
other_t = q("SELECT id FROM teachers WHERE id != ? LIMIT 1", tch)[0]["id"]
N.mark_message_read(rep["id"], "teacher", other_t)  # forged: another teacher tries to mark it read
host(True)
check("Another teacher cannot mark my report as read", "sent", lambda: N.report_row(rs)["state"])
host(False)
N.mark_message_read(rep["id"], "teacher", tch)
host(True)
check("Teacher opens it: status Read by Teacher", "read", lambda: N.report_row(rs)["state"])
host(False)
S.add_report_plan(tch, rep["id"], "Plan one")
check("Second action plan for the same report is refused", "refused",
      lambda: S.add_report_plan(tch, rep["id"], "Plan two"))
check("The report shows as planned for the teacher", "planned",
      lambda: "planned" if rep["batch_id"] in S.planned_reports(tch) else "not planned")
plan = S.action_plans(tch)[0]
S.edit_action_plan(tch, plan["id"], "Plan one (edited)")
check("Edited plan is marked Edited", "edited", lambda: "edited" if S.action_plans(tch)[0]["edited_at"] else "no mark")
host(True)
check("A new plan is private (not visible to parents)", "private", lambda: "private" if not next(
    p for p in S.plans_for_admin() if p["id"] == plan["id"])["visible_to_parents"] else "shared")
S.mark_plan_read(plan["id"])
host(False)
check("After the Admin read it: the teacher cannot edit", "refused",
      lambda: S.edit_action_plan(tch, plan["id"], "late change"))
check("After the Admin read it: the teacher cannot delete", "refused", lambda: S.delete_action_plan(tch, plan["id"]))
host(True)
S.set_plan_visible(plan["id"], True)
host(False)
check("Admin shared it: visible to parents", "shared", lambda: "shared" if q(
    "SELECT visible_to_parents FROM action_plans WHERE id = ?", plan["id"])[0][0] else "private")

# help request full life cycle with the Admin
stu = q("SELECT id FROM students WHERE active = 1 ORDER BY id LIMIT 1")[0]["id"]
N.ask_for_help(stu, "Academic Support", "Please help with fractions", title="QA help")
hid = q("SELECT id FROM help_requests WHERE student_id = ? ORDER BY id DESC LIMIT 1", stu)[0]["id"]
if hid:
    q("UPDATE help_requests SET status = 'new' WHERE id = ?", hid)
    check("Student cannot close a help request", "refused", lambda: N.update_help_request(hid, status="closed"))
    host(True)
    before_n = len(N.messages_for("student", stu))
    for status in ("in_progress", "resolved", "closed"):
        N.update_help_request(hid, status=status)
    check("Admin moves it New -> In Progress -> Resolved -> Closed", "closed",
          lambda: q("SELECT status FROM help_requests WHERE id = ?", hid)[0][0])
    check("The student is notified about the status changes", "notified",
          lambda: "notified" if len(N.messages_for("student", stu)) > before_n else "no notice")
host(False)

print(f"\n{sum(results)} of {len(results)} checks passed.")
sys.exit(0 if all(results) else 1)
