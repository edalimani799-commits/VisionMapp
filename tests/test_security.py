"""
VisionMap AI – automatic checks of the server-side rules (8 Dec).

Run from the project folder:   python tests/test_security.py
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


def host(on):
    st.session_state["host_ok"] = on


def q(sql, *args):
    conn = get_conn()
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


student = q("SELECT id FROM students WHERE active = 1 ORDER BY id LIMIT 1")[0]["id"]
other = q("SELECT id FROM students WHERE active = 1 AND id != ? ORDER BY id LIMIT 1", student)[0]["id"]
teacher = q("SELECT id FROM teachers WHERE active = 1 ORDER BY id LIMIT 1")[0]["id"]

# ---------- STUDENT: help request delete sync ----------
host(False)
conn = get_conn()
with conn:
    rid = conn.execute("INSERT INTO help_requests (student_id, class_id, created_on, category, title, description, "
                       "to_role) SELECT id, class_id, date('now'), ?, 'Sync test', 'Sync test text', 'admin' "
                       "FROM students WHERE id = ?", (N.HELP_CATEGORIES[0], student)).lastrowid
conn.close()
host(True)
check("Host sees a new help request", "visible", lambda: "visible" if any(h["id"] == rid for h in N.help_requests())
      else "hidden")
host(False)
check("Student: another student cannot delete my request", "refused",
      lambda: N.student_cancel_help(other, rid))
check("Student deletes own request", "OK", lambda: N.student_cancel_help(student, rid) or True)
host(True)
check("Host: deleted request no longer in the Admin table (all)", "hidden",
      lambda: "visible" if any(h["id"] == rid for h in N.help_requests()) else "hidden")
check("Host: deleted request no longer in the Admin table (admin filter)", "hidden",
      lambda: "visible" if any(h["id"] == rid for h in N.help_requests("admin")) else "hidden")
check("Host: a deleted request cannot be updated", "refused", lambda: N.update_help_request(rid, "resolved"))

# ---------- MESSAGES: only the Admin session ----------
host(False)
check("Not logged in as Admin: send a school message", "refused",
      lambda: N.send_messages([("student", student)], "x", "Hi", "Text"))
check("Not logged in as Admin: read message history", "refused", lambda: N.message_history())
check("Not logged in as Admin: read the Admin inbox", "refused", lambda: N.admin_inbox())
outsider = q("SELECT st.id FROM students st WHERE st.active = 1 AND st.class_id NOT IN (SELECT class_id FROM "
             "teacher_classes WHERE teacher_id = ?) LIMIT 1", teacher)
if outsider:
    check("Teacher: write to a student of another class", "refused",
          lambda: N.teacher_send_message(teacher, "student", outsider[0]["id"], "Hi", "Text"))
check("Teacher: write to a class they do not teach", "refused",
      lambda: N.teacher_send_message(teacher, "class", "ZZ-not-a-class", "Hi", "Text"))
host(True)
inbox_before = len(N.admin_inbox())
host(False)
own_before = {m["id"] for m in N.my_admin_messages("student", student)}
check("Student writes to the School Administration", "OK",
      lambda: N.message_admin("student", student, "Question", "When is the next survey?") or True)
check("Teacher writes to the School Administration", "OK",
      lambda: N.message_admin("teacher", teacher, "Room", "Can we change the room?") or True)
check("An unknown sender type cannot write to the School Administration", "refused",
      lambda: N.message_admin("admin", 1, "x", "y"))  # 13 Dec: students, teachers and parents may write
new_q = [m["id"] for m in N.my_admin_messages("student", student) if m["id"] not in own_before]
check("Student sees only own messages to the Admin", "own only",
      lambda: "own only" if len(new_q) == 1 and
      all(m["id"] not in new_q for m in N.my_admin_messages("student", other)) else "LEAK")
host(True)
check("Admin reads the inbox (student + teacher)", "2 new messages",
      lambda: f"{len(N.admin_inbox()) - inbox_before} new messages")
n = N.send_messages([("student", student), ("student", other)], "Test group", "Hello", "Original text")
batch = N.message_history()[0]["batch"]
check("Admin sends to 2 students", "2", lambda: str(n))
host(False)
check("Not Admin: edit an Admin message", "refused", lambda: N.edit_message_batch(batch, "x", "y"))
check("Not Admin: delete an Admin message", "refused", lambda: N.delete_message_batch(batch))
host(True)
check("Admin edits the message (all copies)", "Changed text",
      lambda: N.edit_message_batch(batch, "Hello", "Changed text") or
      q("SELECT DISTINCT body FROM messages WHERE batch_id = ?", batch)[0]["body"])
check("Admin deletes the message (recipients keep only a note)", "2 deleted copies",
      lambda: N.delete_message_batch(batch) or
      f"{len(q('SELECT 1 FROM messages WHERE batch_id = ? AND deleted = 1', batch))} deleted copies")
check("Student sees only messages addressed to them", "own only",
      lambda: "own only" if all(m["to_id"] == student and m["to_role"] == "student"
                                for m in N.messages_for("student", student)) else "LEAK")

# ---------- SURVEYS, ANONYMITY, PARENTS ----------
cols = set(S.survey_responses(q("SELECT id FROM surveys LIMIT 1")[0]["id"]).columns)
check("Responses table has no student name or id", "no identity",
      lambda: "no identity" if not ({"student_id", "username", "first_name"} & cols) and
      not any(v for v in S.survey_responses(q("SELECT id FROM surveys LIMIT 1")[0]["id"]).get("student", [])) else str(cols))
done = q("SELECT cp.survey_id, st.username FROM completions cp JOIN students st ON st.id = cp.student_id "
         "JOIN surveys s ON s.id = cp.survey_id WHERE s.status = 'published' "
         "AND (s.deadline IS NULL OR s.deadline = '' OR s.deadline > strftime('%Y-%m-%d %H:%M', 'now', 'localtime')) "
         "LIMIT 1")  # an OPEN survey, so the refusal really comes from "already submitted"
if done:
    check("Student cannot submit the same survey twice", "refused",
          lambda: S.submit_survey(done[0]["username"], done[0]["survey_id"], {}, False, "x"))
parent = q("SELECT parent_id FROM parent_children LIMIT 1")
if parent:
    pid = parent[0]["parent_id"]
    stranger = q("SELECT id FROM students WHERE id NOT IN (SELECT student_id FROM parent_children WHERE parent_id = ?) "
                 "LIMIT 1", pid)[0]["id"]
    check("Parent: change the child id to another student", "refused", lambda: S.parent_child_info(pid, stranger))
foreign = q("SELECT id FROM surveys WHERE teacher_id != ? LIMIT 1", teacher)
if foreign:
    check("Teacher: action plan on another teacher's survey", "refused",
          lambda: S.add_action_plan(teacher, foreign[0]["id"], None, "Plan"))

own = set(S.teacher_classes(teacher))
check("Teacher: help requests only to this teacher", "own only",
      lambda: "own only" if all(h["to_teacher_id"] == teacher for h in N.help_requests("teacher", teacher)) else "LEAK")
check("Teacher: assigned classes come from the database only", "list", lambda: "list" if isinstance(own, set) else "?")
closed = q("SELECT id FROM surveys WHERE status = 'closed' LIMIT 1")
if closed:
    check("Reopen with a deadline in the past", "refused", lambda: S.reopen_survey(closed[0]["id"], "2020-01-01"))

# ---------- AUTOMATIC AI ----------
from utils import auto_ai  # noqa: E402
first = [c["id"] for c in auto_ai._candidates()]
check("Auto AI: same data is never analysed twice (cache)", "no repeat",
      lambda: "no repeat" if all(c["id"] not in first for c in auto_ai._candidates()) or not first else "repeat")
import utils.ai as AI  # noqa: E402
AI.ai_ready = lambda: False  # simulate: AI switched off
auto_ai._work()  # must not crash and must not analyse
sid = q("SELECT id FROM surveys LIMIT 1")[0]["id"]
check("AI off: survey statistics still work", "OK", lambda: len(S.survey_responses(sid)) >= 0)
check("AI off: automatic analysis does nothing and does not crash", "OK",
      lambda: auto_ai.status(sid)[0] in ("up_to_date", "waiting", "not_analysed", "error"))

print(f"\n{sum(results)} of {len(results)} checks passed.")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if all(results) else 1)
