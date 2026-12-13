"""
VisionMap AI – automatic checks for the Student panel rules (8 Dec).

Run from the project folder:   python tests/test_student.py
Works on a COPY of data/visionmap.db in a temporary folder: your real data is never changed.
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
from utils import notifications as N  # noqa: E402
from utils import storage as S  # noqa: E402
from utils.student_data import student_help_requests, student_surveys  # noqa: E402

results = []


def check(name, expected, fn):
    try:
        real = fn()
        ok = real is True or real == expected
        real = "OK" if real is True else real
    except (S.NotAllowed, S.AlreadySubmitted, S.SurveyNotAvailable, S.NotYourChild) as problem:  # includes SurveyChanged
        real, ok = f"{type(problem).__name__}: {problem}", expected.startswith("refused")
    except Exception as problem:  # noqa: BLE001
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


def code_hash(code):  # the same rule as the Student panel
    return hashlib.sha256(str(code).replace("-", "").replace(" ", "").strip().upper().encode()).hexdigest()


# a fresh open survey for class of student A, answered with a known code
a = q("SELECT id, username, class_id FROM students WHERE active = 1 AND class_id IS NOT NULL ORDER BY id LIMIT 1")[0]
b = q("SELECT id, username FROM students WHERE active = 1 AND class_id != ? ORDER BY id LIMIT 1", a["class_id"])[0]
src = q("SELECT * FROM surveys WHERE status = 'published' LIMIT 1")[0]
new_id = "TEST" + datetime.now().strftime("%H%M%S")
deadline = (datetime.now() + timedelta(days=2)).strftime("%Y-%m-%d %H:%M")
cols = [k for k in src.keys() if k not in ("id",)]
q(f"INSERT INTO surveys (id, {', '.join(cols)}) SELECT ?, {', '.join(cols)} FROM surveys WHERE id = ?", new_id, src["id"])
q("UPDATE surveys SET deadline = ?, status = 'published' WHERE id = ?", deadline, new_id)
q("INSERT OR IGNORE INTO survey_classes (survey_id, class_id) VALUES (?, ?)", new_id, a["class_id"])
S.submit_survey(a["username"], new_id, {"understood": "Partly"}, False, code_hash("AAA-111"))

# ---------- The school changes a survey while a student is answering ----------
s2 = "TEST2" + datetime.now().strftime("%H%M%S")
q(f"INSERT INTO surveys (id, {', '.join(cols)}) SELECT ?, {', '.join(cols)} FROM surveys WHERE id = ?", s2, src["id"])
q("UPDATE surveys SET deadline = ?, status = 'published', questions = 'understood,clarity' WHERE id = ?", deadline, s2)
q("INSERT OR IGNORE INTO survey_classes (survey_id, class_id) VALUES (?, ?)", s2, a["class_id"])
seen = "understood,clarity"  # what the student has on screen
q("UPDATE surveys SET questions = 'understood,examples' WHERE id = ?", s2)  # the Admin edits it meanwhile
check("Submit after the school changed the questions is refused", "refused",
      lambda: S.submit_survey(a["username"], s2, {"understood": "Partly", "clarity": "4"}, False, code_hash("CCC-333"),
                              seen_questions=seen))
check("Nothing was saved for that refused submit", "0 answers",
      lambda: f"{len(q('SELECT 1 FROM responses WHERE survey_id = ?', s2))} answers")
check("The same order changed (other order) is refused too", "refused",
      lambda: S.submit_survey(a["username"], s2, {"understood": "Partly"}, False, code_hash("CCC-333"),
                              seen_questions="examples,understood"))
check("Submit with the current questions is accepted", "OK",
      lambda: S.submit_survey(a["username"], s2, {"understood": "Partly", "examples": "Yes"}, False,
                              code_hash("CCC-333"), seen_questions="understood,examples") or True)
s3 = "TEST3" + datetime.now().strftime("%H%M%S")
q(f"INSERT INTO surveys (id, {', '.join(cols)}) SELECT ?, {', '.join(cols)} FROM surveys WHERE id = ?", s3, src["id"])
q("UPDATE surveys SET deadline = ?, status = 'published' WHERE id = ?", deadline, s3)
check("Class removed from the survey: clear message", "refused",
      lambda: S.submit_survey(a["username"], s3, {"understood": "Partly"}, False, code_hash("DDD-444")))

# ---------- My Surveys ----------
mine = {s["survey_id"]: s for s in student_surveys(a["id"])}
check("After Submit the survey is Completed", "done", lambda: mine[new_id]["state"])
check("Second submit of the same survey", "refused",
      lambda: S.submit_survey(a["username"], new_id, {"understood": "Yes, completely"}, False, code_hash("BBB-222")))
check("Student B (other class) does not see A's survey", "hidden",
      lambda: "hidden" if new_id not in {s["survey_id"] for s in student_surveys(b["id"])} else "visible")
check("Edit: wrong code is refused on the server", "refused", lambda: S.check_answer_code(code_hash("ZZZ-999"), new_id))
check("Edit: right code is accepted on the server", "OK", lambda: S.check_answer_code(code_hash("AAA-111"), new_id) or True)
check("Edit: right code but for ANOTHER survey is refused", "refused",
      lambda: S.check_answer_code(code_hash("AAA-111"), src["id"]))
check("Edit: saving with a wrong code is refused on the server", "refused",
      lambda: S.update_answers(code_hash("ZZZ-999"), {"understood": "No"}, survey_id=new_id))
check("Edit: new answers REPLACE the old ones (still one response)", "1 response, No",
      lambda: S.update_answers(code_hash("AAA-111"), {"understood": "No"}, survey_id=new_id) or
      f"{len(q('SELECT 1 FROM responses WHERE survey_id = ?', new_id))} response, "
      + __import__('json').loads(q("SELECT answers FROM responses WHERE survey_id = ?", new_id)[0]["answers"])["understood"])
q("UPDATE surveys SET status = 'closed' WHERE id = ?", new_id)
check("Edit after the survey closed is refused", "refused", lambda: S.check_answer_code(code_hash("AAA-111"), new_id))
check("Saving after the survey closed is refused", "refused",
      lambda: S.update_answers(code_hash("AAA-111"), {"understood": "Yes, completely"}, survey_id=new_id))
check("The response row has no student name or id", "anonymous",
      lambda: "anonymous" if not ({"student_id", "username"} & set(q("SELECT * FROM responses LIMIT 1")[0].keys()))
      else "LEAK")

# ---------- Help requests ----------
N.ask_for_help(a["id"], N.HELP_CATEGORIES[0], "", "", "Normal", "Empty description test", "admin")
h = student_help_requests(a["id"])[0]
check("Empty description is saved with the default text", N.NO_DESCRIPTION, lambda: h["description"])
st.session_state["host_ok"] = True
check("New request is visible for the Admin at once", "visible",
      lambda: "visible" if any(x["id"] == h["id"] for x in N.help_requests("admin")) else "hidden")
st.session_state["host_ok"] = False
check("Student B cannot delete A's request", "refused", lambda: N.student_cancel_help(b["id"], h["id"]))
check("Student B does not see A's requests", "hidden",
      lambda: "hidden" if all(x["id"] != h["id"] for x in student_help_requests(b["id"])) else "visible")
N.student_cancel_help(a["id"], h["id"])
check("Deleted request disappears for the Admin too", "hidden",
      lambda: "hidden" if all(x["id"] != h["id"] for x in N.help_requests("admin")) else "visible")

# ---------- Messages: question + reply ----------
N.message_admin("student", a["id"], "When is the test?", "Is the test on Friday?")
qid = N.my_admin_messages("student", a["id"])[0]["id"]
st.session_state["host_ok"] = True
N.send_messages([("student", a["id"])], "A", "Re: When is the test?", "Yes, on Friday.", related=("inbox", qid))
st.session_state["host_ok"] = False
reply = [m for m in N.messages_for("student", a["id"]) if m.get("related_type") == "inbox"][0]
check("The Admin's reply is linked to the student's question", str(qid), lambda: str(reply["related_id"]))
check("Student B cannot read A's questions", "[]",
      lambda: str([m for m in N.my_admin_messages("student", b["id"]) if m["id"] == qid]))

# ---------- Edit / delete rules (8 Dec) ----------
N.ask_for_help(a["id"], N.HELP_CATEGORIES[0], "Rules test", "", "Normal", "Rules test", "admin")
h2 = student_help_requests(a["id"])[0]
before_new = sum(1 for x in student_help_requests(a["id"]) if x["status"] == "new")
N.student_edit_help(a["id"], h2["id"], "Rules test (edited)", N.HELP_CATEGORIES[0], "Normal", "More details")
st.session_state["host_ok"] = True
seen = next(x for x in N.help_requests("admin") if x["id"] == h2["id"])
check("Student edit is marked EDITED for the Admin", "edited", lambda: "edited" if seen["edited_at"] else "no mark")
check("Student edit does not raise the New counter", str(before_new),
      lambda: str(sum(1 for x in student_help_requests(a["id"]) if x["status"] == "new")))
N.update_help_request(h2["id"], "resolved")
st.session_state["host_ok"] = False
check("Status change sends the student a linked message", "Status update: Rules test (edited)",
      lambda: next(m["title"] for m in N.messages_for("student", a["id"])
                   if m.get("related_type") == "help" and m.get("related_id") == h2["id"]))
check("Resolved request: student cannot edit", "refused",
      lambda: N.student_edit_help(a["id"], h2["id"], "x", N.HELP_CATEGORIES[0], "Normal", "y"))
check("Resolved request: student cannot delete", "refused", lambda: N.student_cancel_help(a["id"], h2["id"]))

N.message_admin("student", a["id"], "Edit me", "First text")
mid = N.my_admin_messages("student", a["id"])[0]["id"]
check("Student edits own unread message to the Admin", "OK",
      lambda: N.edit_admin_message("student", a["id"], mid, "Edit me", "Second text") or True)
check("Another student cannot edit it", "refused", lambda: N.edit_admin_message("student", b["id"], mid, "x", "y"))
st.session_state["host_ok"] = True
N.set_inbox_read(mid, True)
st.session_state["host_ok"] = False
check("After the Admin read it: no edit", "refused", lambda: N.edit_admin_message("student", a["id"], mid, "x", "y"))
check("After the Admin read it: no delete", "refused", lambda: N.delete_admin_message("student", a["id"], mid))
st.session_state["host_ok"] = True
N.delete_inbox_message(mid)
st.session_state["host_ok"] = False
check("Admin deletes it: the student sees Closed", "2",
      lambda: str(next(m["deleted"] for m in N.my_admin_messages("student", a["id"]) if m["id"] == mid)))

st.session_state["host_ok"] = True
N.send_messages([("student", a["id"])], "A", "Rule msg", "Original")
bt = N.message_history()[0]["batch"]
check("Admin edits a message nobody has read yet", "edited",
      lambda: N.edit_message_batch(bt, "Rule msg", "Changed") or
      ("edited" if [m for m in N.messages_for("student", a["id"]) if m["title"] == "Rule msg"][0]["edited_at"] else "?"))
first = [m for m in N.messages_for("student", a["id"]) if m["title"] == "Rule msg"][0]
N.mark_message_read(first["id"], "student", a["id"])
check("After the student read it: Admin cannot edit", "refused", lambda: N.edit_message_batch(bt, "x", "y"))
check("After the student read it: Admin cannot delete", "refused", lambda: N.delete_message_batch(bt))
N.send_messages([("student", a["id"])], "A", "Rule msg 2", "Will be deleted")
bt2 = N.message_history()[0]["batch"]
N.delete_message_batch(bt2)
gone = [m for m in N.messages_for("student", a["id"]) if m["title"] == "Message deleted"][0]
check("Admin deletes an unread message: the student sees only a note", N.DELETED_NOTE, lambda: gone["body"])
st.session_state["host_ok"] = False

# ---------- One question -> one answer (8 Dec) ----------
N.ask_for_help(a["id"], N.HELP_CATEGORIES[0], "One answer", "", "Normal", "One answer test", "admin")
h3 = student_help_requests(a["id"])[0]
st.session_state["host_ok"] = True
N.update_help_request(h3["id"], "in_progress")  # the Admin opened it
st.session_state["host_ok"] = False
check("Opened (In Progress) request: student cannot edit", "refused",
      lambda: N.student_edit_help(a["id"], h3["id"], "x", N.HELP_CATEGORIES[0], "Normal", "y"))
check("Opened (In Progress) request: student cannot delete", "refused", lambda: N.student_cancel_help(a["id"], h3["id"]))
st.session_state["host_ok"] = True
N.send_messages([("student", a["id"])], "A", "About your help request", "Here is the answer.",
                "Help Request Response", related=("help", h3["id"]))
check("After the answer the request is Resolved by itself", "resolved",
      lambda: next(x["status"] for x in N.help_requests("admin") if x["id"] == h3["id"]))
check("A second answer to the same request is refused", "refused",
      lambda: N.send_messages([("student", a["id"])], "A", "Again", "Second answer", "Help Request Response",
                              related=("help", h3["id"])))
check("A second answer to the same message is refused", "refused",
      lambda: N.send_messages([("student", a["id"])], "A", "Again", "Second answer", related=("inbox", qid)))
st.session_state["host_ok"] = False

# ---------- Teacher messages: edit / delete only until a student reads them (8 Dec) ----------
tch = q("SELECT tc.teacher_id AS id FROM teacher_classes tc JOIN teachers t ON t.id = tc.teacher_id "
        "WHERE tc.class_id = ? AND t.active = 1 LIMIT 1", a["class_id"])[0]["id"]
other_t = q("SELECT id FROM teachers WHERE id != ? LIMIT 1", tch)[0]["id"]
N.teacher_send_message(tch, "student", a["id"], "Homework", "Page 12", N.TEACHER_MESSAGE_CATEGORIES[0])
tb = N.teacher_sent_messages(tch)[0]["batch"]
check("Another teacher cannot edit this message", "refused",
      lambda: N.teacher_edit_message(other_t, tb, "x", "y"))
N.teacher_edit_message(tch, tb, "Homework", "Page 14")
check("Teacher edits own unread message", "Page 14",
      lambda: next(m["body"] for m in N.messages_for("student", a["id"]) if m["title"] == "Homework"))
mid_t = next(m["id"] for m in N.messages_for("student", a["id"]) if m["title"] == "Homework")
N.mark_message_read(mid_t, "student", a["id"])
check("Read message: the teacher cannot edit it", "refused", lambda: N.teacher_edit_message(tch, tb, "x", "y"))
check("Read message: the teacher cannot delete it", "refused", lambda: N.teacher_delete_message(tch, tb))
N.teacher_send_message(tch, "student", a["id"], "Delete me", "Oops", N.TEACHER_MESSAGE_CATEGORIES[0])
N.teacher_delete_message(tch, N.teacher_sent_messages(tch)[0]["batch"])
check("Teacher deletes an unread message: the student sees a note", N.TEACHER_DELETED_NOTE,
      lambda: next(m["body"] for m in N.messages_for("student", a["id"]) if m["title"] == "Message deleted"
                   and m.get("sender_role") == "teacher"))
S.set_teacher_theme(tch, "dark")
check("Teacher dark mode choice is saved", "dark", lambda: S.teacher_theme(tch))

# ---------- Server checks (8 Dec audit) ----------
st.session_state["host_ok"] = False
pc = q("SELECT parent_id, student_id FROM parent_children LIMIT 1")
if pc:
    not_mine = q("SELECT id FROM students WHERE id NOT IN (SELECT student_id FROM parent_children WHERE parent_id = ?) "
                 "LIMIT 1", pc[0]["parent_id"])[0]["id"]
    check("Parent changes the child id: refused", "refused", lambda: S.parent_child_info(pc[0]["parent_id"], not_mine))
    check("Parent sees support plans of another child: refused", "refused",
          lambda: S.parent_support_plans(pc[0]["parent_id"], not_mine))
foreign = q("SELECT id FROM surveys WHERE teacher_id IS NOT NULL AND teacher_id != ? LIMIT 1", tch)
if foreign:
    check("Teacher adds a plan to another teacher's survey: refused", "refused",
          lambda: S.add_action_plan(tch, foreign[0]["id"], None, "My plan"))
check("Not Admin: open the password safe", "refused", lambda: S.saved_passwords("students", log=False))
check("Not Admin: reset a student's password", "refused", lambda: S.reset_password("students", a["id"]))
check("Not Admin: change a setting", "refused", lambda: S.set_setting("ai_enabled", "0"))
check("Not Admin: show an action plan to parents", "refused", lambda: S.set_plan_visible(1, True))
check("Not Admin: delete a class", "refused", lambda: S.delete_class(1))
check("Anonymous answers keep only the week (Monday), never the day", "Monday only",
      lambda: "Monday only" if all(datetime.strptime(r["answered_on"][:10], "%Y-%m-%d").weekday() == 0
                                   for r in q("SELECT answered_on FROM responses")) else "a day is stored")

def _second_mark_fails(sid):
    import sqlite3
    other = q("SELECT id FROM ai_insights WHERE survey_id = ? AND shared_at IS NULL LIMIT 1", sid)
    if not other:
        S.save_insight(sid, "### x", "test-model")
        other = q("SELECT id FROM ai_insights WHERE survey_id = ? AND shared_at IS NULL LIMIT 1", sid)
    try:
        q("UPDATE ai_insights SET shared_at = '2026-01-01 00:00' WHERE id = ?", other[0]["id"])
        return False
    except sqlite3.IntegrityError:
        return True


# ---------- Message status per recipient (9 Dec) ----------
st.session_state["host_ok"] = True
N.send_messages([("student", a["id"]), ("student", b["id"])], "Two students", "Per recipient", "Hello both")
st.session_state["host_ok"] = False
ma = next(m for m in N.messages_for("student", a["id"]) if m["title"] == "Per recipient")
N.mark_message_read(ma["id"], "student", a["id"])
check("One recipient reading does not mark it read for the other", "unread for B",
      lambda: "unread for B" if not next(m for m in N.messages_for("student", b["id"])
                                         if m["title"] == "Per recipient")["is_read"] else "read for B")
st.session_state["host_ok"] = True
check("Admin's status table counts the same per-recipient records", "1 of 2",
      lambda: next(f"{int(h['read'])} of {h['sent']}" for h in N.message_history() if h["title"] == "Per recipient"))
N.admin_inbox(); N.message_history()  # opening Admin pages
st.session_state["host_ok"] = False
check("Opening other pages does not change read status", "unread for B",
      lambda: "unread for B" if not next(m for m in N.messages_for("student", b["id"])
                                         if m["title"] == "Per recipient")["is_read"] else "read for B")

# ---------- Teacher panel 9 Dec: action plans for AI reports, Close ----------
st.session_state["host_ok"] = True
rep_sv = q("SELECT s.id FROM surveys s WHERE s.teacher_id = ? AND (SELECT COUNT(*) FROM responses r "
           "WHERE r.survey_id = s.id) >= 5 LIMIT 1", tch)
if rep_sv:
    rs = rep_sv[0]["id"]
    q("UPDATE ai_insights SET shared_at = NULL WHERE survey_id = ?", rs)
    if not q("SELECT 1 FROM ai_insights WHERE survey_id = ?", rs):
        S.save_insight(rs, "### Strengths\n- test", "test-model")
    q("UPDATE surveys SET status = 'published', deadline = '2099-01-01 00:00' WHERE id = ?", rs)
    check("Report of an ACTIVE survey cannot be sent (final results only)", "refused",
          lambda: N.send_teacher_report(rs))
    check("Nothing is marked Sent after a refused send", "not sent",
          lambda: "not sent" if not q("SELECT 1 FROM ai_insights WHERE survey_id = ? AND shared_at IS NOT NULL", rs)
          else "marked sent")
    q("UPDATE surveys SET status = 'closed' WHERE id = ?", rs)
    N.send_teacher_report(rs)
    check("A report cannot be sent twice", "refused", lambda: N.send_teacher_report(rs))
    check("The database itself blocks a second Sent mark", "blocked",
          lambda: "blocked" if _second_mark_fails(rs) else "allowed")
    sent_id = N.report_row(rs)["sent_insight_id"]
    S.save_insight(rs, "### Strengths\n- newer analysis", "test-model")
    row = N.report_row(rs)
    check("A newer analysis does not change the sent report", "sent / same record",
          lambda: f"{row['state'] if row['state'] in ('sent', 'read') else row['state']} / "
                  f"{'same record' if row['sent_insight_id'] == sent_id else 'changed'}".replace("read /", "sent /"))
st.session_state["host_ok"] = False
rep = next((m for m in N.messages_for("teacher", tch) if m.get("category") == "AI Report"), None)
check("Teacher has an AI report to plan for", "yes", lambda: "yes" if rep else "no report")
if rep:
    check("Another teacher cannot add a plan to this report", "refused",
          lambda: S.add_report_plan(other_t, rep["id"], "My plan"))
    check("Only the School Administration can be the recipient", "refused",
          lambda: S.add_report_plan(tch, rep["id"], "My plan", "Another teacher"))
    S.add_report_plan(tch, rep["id"], "Three worked examples")
    plan = S.action_plans(tch)[0]
    check("Teacher edits own unread plan", "OK", lambda: S.edit_action_plan(tch, plan["id"], "Four examples") or True)
    check("Another teacher cannot delete the plan", "refused", lambda: S.delete_action_plan(other_t, plan["id"]))
    st.session_state["host_ok"] = True
    check("Admin sees the plan in its inbox", "Four examples",
          lambda: next(p["text"] for p in S.plans_for_admin() if p["id"] == plan["id"]))
    S.mark_plan_read(plan["id"])
    st.session_state["host_ok"] = False
    check("Read plan: the teacher cannot edit it", "refused", lambda: S.edit_action_plan(tch, plan["id"], "x"))
    check("Read plan: the teacher cannot delete it", "refused", lambda: S.delete_action_plan(tch, plan["id"]))
    check("Not Admin: read the plans inbox", "refused", lambda: S.plans_for_admin())
N.ask_for_help(a["id"], N.HELP_CATEGORIES[0], "Close test", "", "Normal", "Close test", "teacher", tch)
hc = N.help_requests("teacher", tch)[0]
check("Teacher cannot close a New request", "refused",
      lambda: N.update_help_request(hc["id"], "closed", actor="teacher", teacher_id=tch))
N.update_help_request(hc["id"], "in_progress", actor="teacher", teacher_id=tch)
check("Student (no Admin, no teacher) cannot close a request", "refused",
      lambda: N.update_help_request(hc["id"], "closed"))
check("Another teacher cannot close it", "refused",
      lambda: N.update_help_request(hc["id"], "closed", actor="teacher", teacher_id=other_t))
N.update_help_request(hc["id"], "closed", actor="teacher", teacher_id=tch)
check("Teacher closes an In Progress request; the student is told", "is now: Closed",
      lambda: "is now: Closed" if any("is now: Closed" in m["body"] for m in N.messages_for("student", a["id"])
                                      if m.get("related_id") == hc["id"]) else "no message")
check("Closed request is locked for the student", "refused", lambda: N.student_cancel_help(a["id"], hc["id"]))

# ---------- Teacher Students list (9 Dec): own classes only, no private fields ----------
mine_t = set(S.teacher_classes(tch))
lst = S.teacher_students(tch)
check("Teacher sees only students of own classes", "own only",
      lambda: "own only" if lst and all(r["class"] in mine_t for r in lst) else "other classes")
foreign_cls = q("SELECT c.name FROM classes c WHERE c.id NOT IN (SELECT class_id FROM teacher_classes "
                "WHERE teacher_id = ?) LIMIT 1", tch)
if foreign_cls:
    check("Asking for another teacher's class is refused", "refused",
          lambda: S.teacher_students(tch, foreign_cls[0]["name"]))
check("Asking for a class that is not mine (changed parameter) is refused", "refused",
      lambda: S.teacher_students(tch, "9Z"))
check("No email, username, password or parents in the answer", "id,first_name,last_name,gender,class,status",
      lambda: ",".join(lst[0].keys()))
one = sorted(mine_t)[0]
check("Class filter on the server returns only that class", one,
      lambda: ",".join(sorted({r["class"] for r in S.teacher_students(tch, one)})))

# ---------- Password requests: the person is told about every decision (13 Dec) ----------
st.session_state["host_ok"] = False
N.request_password("student", a["username"])
pr = max(r["id"] for r in q("SELECT id FROM password_requests WHERE username = ?", a["username"]))
check("Not Admin: reject a password request", "refused", lambda: N.set_password_request_status(pr, "rejected"))
st.session_state["host_ok"] = True
N.set_password_request_status(pr, "rejected")
st.session_state["host_ok"] = False
notes_pw = [m for m in N.messages_for("student", a["id"]) if m.get("category") == "Password Request Update"]
check("Rejected: the student gets a notice", "Password request rejected", lambda: notes_pw[0]["title"])
check("The notice never contains a password", "no password",
      lambda: "no password" if "password:" not in notes_pw[0]["body"].lower() else "password in text")
N.request_password("student", a["username"])
pr2 = max(r["id"] for r in q("SELECT id FROM password_requests WHERE username = ?", a["username"]))
st.session_state["host_ok"] = True
N.approve_password_request(pr2)
N.set_password_request_status(pr2, "completed")
st.session_state["host_ok"] = False
titles = [m["title"] for m in N.messages_for("student", a["id"]) if m.get("category") == "Password Request Update"]
check("Approved and completed: the student is told both", "approved + closed",
      lambda: "approved + closed" if "Password request approved" in titles and "Password request closed" in titles
      else str(titles))

# ---------- Parent panel (13 Dec) ----------
par = q("SELECT pc.parent_id AS id, pc.student_id AS kid FROM parent_children pc JOIN parents p ON p.id = pc.parent_id "
        "WHERE p.active = 1 LIMIT 1")
if par:
    pp = par[0]
    st.session_state["host_ok"] = False
    N.message_admin("parent", pp["id"], "Parent question", "When is the next meeting?")
    pq = N.my_admin_messages("parent", pp["id"])[0]
    check("A parent can write to the School Administration", "Parent question", lambda: pq["title"])
    other_par = q("SELECT id FROM parents WHERE id != ? LIMIT 1", pp["id"])
    if other_par:
        check("Another parent cannot edit it", "refused",
              lambda: N.edit_admin_message("parent", other_par[0]["id"], pq["id"], "x", "y"))
    check("The parent edits it while unread", "OK",
          lambda: N.edit_admin_message("parent", pp["id"], pq["id"], "Parent question", "Changed") or True)
    st.session_state["host_ok"] = True
    seen_p = next(m for m in N.admin_inbox() if m["id"] == pq["id"])
    check("The Admin sees the parent's real name and role", "parent",
          lambda: seen_p["from_role"] if seen_p["name"] != "Deleted account" else "no name")
    N.set_inbox_read(pq["id"], True)
    st.session_state["host_ok"] = False
    check("Read by the Admin: the parent cannot delete it", "refused",
          lambda: N.delete_admin_message("parent", pp["id"], pq["id"]))
    stranger = q("SELECT id FROM students WHERE id NOT IN (SELECT student_id FROM parent_children WHERE parent_id = ?) "
                 "LIMIT 1", pp["id"])[0]["id"]
    check("A parent cannot see the surveys of another child", "refused",
          lambda: S.parent_child_surveys(pp["id"], stranger))
    check("A parent never gets questions or answers of a survey", "no answers",
          lambda: "no answers" if not ({"answers", "questions"} & set(S.parent_child_surveys(pp["id"], pp["kid"])[0]))
          else "answers leaked")
    # ---------- 13 Dec: parents and teachers write to each other; class overview only for my child ----------
    kid_cls = q("SELECT c.name FROM students st JOIN classes c ON c.id = st.class_id WHERE st.id = ?", pp["kid"])[0]["name"]
    pt = N.parent_teachers(pp["id"])
    kid_classes = ",".join(sorted({r["name"] for r in q("SELECT DISTINCT c.name FROM parent_children pc JOIN students st "
                                                         "ON st.id = pc.student_id JOIN classes c ON c.id = st.class_id "
                                                         "WHERE pc.parent_id = ?", pp["id"])}))
    check("A parent sees only the teachers of their own children's classes", kid_classes,
          lambda: ",".join(sorted({t["class"] for t in pt})) if pt else "none")
    if pt:
        N.parent_write_teacher(pp["id"], pt[0]["id"], "Question from a parent", "Hello")
        tmsg = next(m for m in N.messages_for("teacher", pt[0]["id"]) if m["title"] == "Question from a parent")
        check("The teacher receives the parent's message", "parent", lambda: tmsg["sender_role"])
        not_teacher = q("SELECT id FROM teachers WHERE id NOT IN (SELECT tc.teacher_id FROM teacher_classes tc "
                        "JOIN students st ON st.class_id = tc.class_id WHERE st.id = ?) LIMIT 1", pp["kid"])
        if not_teacher:
            check("A parent cannot write to a teacher of another class", "refused",
                  lambda: N.parent_write_teacher(pp["id"], not_teacher[0]["id"], "x", "y"))
        check("The parent edits it while unread", "OK",
              lambda: N.parent_edit_message(pp["id"], tmsg["id"], "Question from a parent", "Changed") or True)
        N.mark_message_read(tmsg["id"], "teacher", pt[0]["id"])
        check("Read by the teacher: the parent cannot delete it", "refused",
              lambda: N.parent_delete_message(pp["id"], tmsg["id"]))
        st.session_state["host_ok"] = True
        check("The Admin's message history does not contain parent ↔ teacher messages", "private",
              lambda: "private" if not any(h["title"] == "Question from a parent" for h in N.message_history())
              else "visible to Admin")
        st.session_state["host_ok"] = False
        n_par = N.teacher_send_message(pt[0]["id"], "parent", pp["id"], "To a parent", "Hi",
                                       N.TEACHER_MESSAGE_CATEGORIES[0])
        check("The teacher writes to one parent of their class", "1", lambda: str(n_par))
    foreign_t = q("SELECT t.id FROM teachers t WHERE t.id NOT IN (SELECT tc.teacher_id FROM teacher_classes tc "
                  "JOIN classes c ON c.id = tc.class_id WHERE c.name = ?) LIMIT 1", kid_cls)
    if foreign_t:
        check("A teacher cannot write to parents of another class", "refused",
              lambda: N.teacher_send_message(foreign_t[0]["id"], "class_parents", kid_cls, "x", "y",
                                             N.TEACHER_MESSAGE_CATEGORIES[0]))
    check("Class trend of another child is refused", "refused", lambda: S.parent_class_trend(pp["id"], stranger))
    check("Class trend hides periods with fewer than 5 answers", "5+",
          lambda: "5+" if all(t["responses"] >= 5 for t in S.parent_class_trend(pp["id"], pp["kid"])) else "small")
    from utils.styles import fill_blanks
    st.markdown = st.error = lambda *a, **k: None  # no web page in the tests
    check("Empty required fields block the form (Fill the blanks)", "blocked",
          lambda: "blocked" if not fill_blanks({"Username": "", "Password": "x"}) and fill_blanks({"Username": "a"})
          else "not blocked")
    # ---------- 13 Dec: the parent's Inbox actions (delete = only from my own list) ----------
    if pt:
        got = next(m for m in N.messages_for("parent", pp["id"]) if m["title"] == "To a parent")
        other_par2 = q("SELECT id FROM parents WHERE id != ? LIMIT 1", pp["id"])
        if other_par2:
            check("Another parent cannot delete my received message", "refused",
                  lambda: N.hide_received_message("parent", other_par2[0]["id"], got["id"]))
        check("The parent cannot edit a message the teacher wrote", "refused",
              lambda: N.parent_edit_message(pp["id"], got["id"], "x", "y"))
        N.hide_received_message("parent", pp["id"], got["id"])
        check("Deleted from the parent's inbox", "gone",
              lambda: "gone" if not any(m["id"] == got["id"] for m in N.messages_for("parent", pp["id"])) else "still there")
        check("The teacher's copy does not change", "still sent",
              lambda: "still sent" if any(m["title"] == "To a parent" for m in N.teacher_sent_messages(pt[0]["id"]))
              else "changed")
        N.parent_write_teacher(pp["id"], pt[0]["id"], "Re: To a parent", "Thank you")  # the ✉ answer
        check("Answering a teacher (✉) reaches that teacher", "Re: To a parent",
              lambda: next(m["title"] for m in N.messages_for("teacher", pt[0]["id"]) if m["title"] == "Re: To a parent"))
    S.set_parent_theme(pp["id"], "dark")
    check("Parent dark mode choice is saved", "dark", lambda: S.parent_theme(pp["id"]))

# ---------- Dark mode preference ----------
S.set_student_theme(a["id"], "dark")
check("Dark mode choice is saved for this student", "dark", lambda: S.student_theme(a["id"]))
check("Another student keeps their own choice", "light", lambda: S.student_theme(b["id"]))
check("Unknown theme value is refused", "refused", lambda: S.set_student_theme(a["id"], "purple"))

print(f"\n{sum(results)} of {len(results)} checks passed.")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(0 if all(results) else 1)
