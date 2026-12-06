import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import html
import plotly.graph_objects as go
import hmac
import time
from utils.database import ACADEMIC_YEAR, get_conn
from utils.styles import badge, menu_title, page_title, stat_cards, status_tabs, topbar, welcome_banner

from reports import show_reports, teacher_pdf
from utils.mailer import MailUnavailable, mail_ready, send_report, valid_email
from utils.auth import hash_password, new_password
from utils.config import (
    CLASSES, COMPLETION_COLS, COMPLETIONS_FILE, DEFAULT_QUESTIONS,
    HOST_PASSWORD, QUESTION_BANK, RESPONSE_COLS, RESPONSES_FILE,
    STUDENTS_FILE, STUDENT_COLS, SUBJECTS, SURVEY_COLS, SURVEYS_FILE,
    TEACHERS_FILE, TEACHER_COLS, HELP_COLS, HELP_FILE,
    )
from utils.storage import (
    NotAllowed, archive_survey, close_survey, create_logins, delete_survey, load_data,
    load_demo_data, publish_survey, reopen_survey, restore_survey, save_data, survey_response_counts,
    latest_insights, save_insight, survey_responses, survey_state, update_survey,
    delete_person, deletion_history, deletion_summary, recent_actions, remove_history_name, reset_password,
    set_teacher_classes, teacher_classes, update_student, log_report_sent,
    all_parents, link_parent, parent_link_counts, parents_of, unlink_parent, use_generic_demo_names,
    add_assignment, assignment_counts, assignments_of, remove_assignment,
    academic_year_text, delete_class, load_classes, save_class,
    answer_password_request, dismiss_password_request, open_password_requests, send_message, sent_messages,
    student_id_by_label, class_sizes, completions_by_survey_class, all_action_plans, set_plan_visible,
    saved_passwords, RELATIONS, children_of, delete_parent, load_parents, parent_logins, reset_parent_password, save_parent,
    get_setting, set_setting, log_answers_view,
)
from app_pages.analytics import analytics_section
from utils.exports import export_buttons, paginate
from utils.secret_box import available as secret_box_ready
from utils.ai import AIUnavailable, ai_ready, ai_switched_on, confidence, generate_insight


def login_tools(people, path, columns, who, key):
    """Creates missing logins or resets all logins. The list is shown once and downloaded,
    never saved as a file in the project folder."""
    one = who[:-1]  # "teachers" -> "teacher"
    st.markdown(f"**{one.capitalize()} logins**")
    missing = len(people[people["username"] == ""])
    c1, c2 = st.columns(2)
    with c1:
        if missing == 0:
            st.success(f"All {who} have a login.")
        else:
            st.info(f"{missing} {who} do not have a login yet.")
            if st.button("Create missing logins", key=f"create_{key}"):
                st.session_state[f"logins_{key}"] = create_logins(people, path, columns)
                st.rerun()
    with c2:
        sure = st.checkbox(f"I understand: all old {one} passwords will stop working",
                           key=f"sure_{key}")
        if st.button(f"🔄 Reset all {one} logins", key=f"reset_all_{key}", disabled=not sure):
            st.session_state[f"logins_{key}"] = create_logins(people, path, columns, reset=True)
            st.rerun()

    new = st.session_state.get(f"logins_{key}")
    if new is not None and len(new):
        st.warning(f"🔑 {len(new)} new logins. Download the list now. "
                   "Passwords are not stored anywhere and cannot be shown again.")
        st.download_button("⬇️ Download login list (CSV)",
                           new.to_csv(index=False).encode("utf-8-sig"),
                           file_name=f"visionmapp_{key}_logins.csv", mime="text/csv",
                           key=f"dl_{key}")
        st.dataframe(new, hide_index=True)
        if st.button("✅ I saved the list", key=f"saved_{key}"):
            st.session_state.pop(f"logins_{key}", None)
            st.rerun()


BADGES = {"draft": "📝 Draft", "open": "✅ Open", "closed": "🔒 Closed", "archived": "🗄️ Archived"}


def _do(action, ok_text):
    """Runs a survey action and shows the result after the page reloads."""
    try:
        action()
        st.session_state["survey_msg"] = ("ok", ok_text)
    except NotAllowed as problem:
        st.session_state["survey_msg"] = ("error", str(problem))
    st.rerun()


def _deadline_input(label, key, default_days=3):
    day = st.date_input(label, value=datetime.now().date() + timedelta(days=default_days), key=key)
    return f"{day} 23:59"


def run_ai(row):
    """Asks the AI for an analysis of one survey and saves it. Never breaks the page."""
    try:
        with st.spinner("🤖 The AI is reading the anonymous results..."):
            text, used_model = generate_insight(survey_responses(row["survey_id"]), row["title"],
                                                row["subject"], row["topic"])
        save_insight(row["survey_id"], used_model, text)
        return True, "🤖 AI insight created."
    except AIUnavailable as problem:
        return False, f"🤖 {problem}"


def ai_box(row, answered, insight):
    """Shows the saved AI insight of a survey and a button to create a new one."""
    st.markdown("**🤖 AI insight** · strengths, difficulties, likely causes, suggestions")
    if insight:
        level, note = confidence(answered)
        (st.warning if level == "low" else st.info if level == "medium" else st.success)(note)
        st.markdown(insight["text"])
        st.caption(f"Created {insight['created_at']} · {insight['model']} · Numbers are calculated by the app; "
                   "the AI only explains them and can make mistakes.")
    elif answered < 5:
        st.caption("🔒 An AI analysis needs at least 5 responses (this protects student privacy).")
    if not ai_switched_on():
        st.caption("⏸️ The AI is switched off. Switch it on at the top of the Surveys page.")
        return
    if answered >= 5 and st.button("🤖 Generate AI insight" if not insight else "🔄 Create a new AI insight",
                                   key=f"ai_{row['survey_id']}"):
        ok, text = run_ai(row)
        st.session_state["survey_msg"] = ("ok" if ok else "error", text)
        st.rerun()


def anonymous_answers(row):
    """H1: the Host can read individual answers, but never who wrote them.
    No names, no dates, shuffled order, and classes with fewer than 5 answers stay hidden."""
    data = survey_responses(row["survey_id"])
    q_keys = [k for k in str(row["questions"]).split(",") if k in QUESTION_BANK]
    counts = data["class"].value_counts()
    ok_classes = sorted(c for c, n in counts.items() if n >= 5)
    hidden = sorted(c for c, n in counts.items() if n < 5)
    pick = st.selectbox("Class", ["All classes"] + ok_classes, key=f"anon_cls_{row['survey_id']}")
    # small classes are left out of "All classes" too, so they cannot be found by subtracting
    view = data[data["class"].isin(ok_classes)] if pick == "All classes" else data[data["class"] == pick]
    if len(view) < 5:
        st.info("🔒 Fewer than 5 answers. They are hidden to protect student privacy.")
        return
    st.warning("👁️ **This access is logged.** Answers are anonymous: no names, no dates, random order. "
               "Use them only to improve teaching.")
    logged = st.session_state.setdefault("answers_logged", set())
    if (row["survey_id"], pick) not in logged:  # one log line per survey and class in each session
        log_answers_view(row["survey_id"], pick)
        logged.add((row["survey_id"], pick))
    table = view[[k for k in q_keys if k in view.columns]].sample(frac=1, random_state=7)
    table.columns = [f"{n}. {QUESTION_BANK[k]['text']}" for n, k in enumerate(table.columns, start=1)]
    st.dataframe(table.fillna("").astype(str).replace({"": "–", "None": "–", "nan": "–"}), hide_index=True)
    st.caption(f"{len(view)} anonymous answers in random order, without names or dates. "
               + (f"Not shown (fewer than 5 answers): {', '.join(hidden)}." if hidden else ""))


def survey_card(row, state, answered, insight=None):
    """One survey in the Host's list, with the actions allowed in its current state."""
    sid, title = row["survey_id"], row["title"]
    with st.expander(f"{BADGES[state]} · {title} · {row['subject']} · {answered} response{'' if answered == 1 else 's'}",
                     expanded=(state == "draft")):
        st.markdown(
            f"**Subject:** {row['subject']}  \n**Teacher:** {row['teacher'] or '–'}  \n"
            f"**Topic:** {row['topic']}  \n**Classes:** {row['classes'] or '–'}  \n"
            f"**Created:** {row['created']}  \n**Deadline:** {row['deadline'] or 'not set'}  \n"
            f"**Responses:** {answered}")
        q_list = [k for k in str(row["questions"]).split(",") if k in QUESTION_BANK]
        st.markdown(f"**Questions ({len(q_list)}):**")
        for n, key in enumerate(q_list, start=1):
            st.write(f"{n}. {QUESTION_BANK[key]['text']}  ·  *{QUESTION_BANK[key]['type']}*")
        if answered:
            st.caption("🔒 Questions are locked because students have already answered. "
                       "To change them, close this survey and create a new one.")

        # ---- edit (only before the first response) ----
        if state in ("draft", "open") and answered == 0:
            with st.form(f"edit_{sid}"):
                st.markdown("**✏️ Edit survey**")
                e1, e2 = st.columns(2)
                new_title = e1.text_input("Survey title", value=title)
                new_topic = e2.text_input("Lesson topic", value=row["topic"])
                old_classes = [c for c in str(row["classes"]).split(",") if c in CLASSES]
                new_classes = st.multiselect("Send to classes", CLASSES, default=old_classes)
                new_q = st.multiselect("Questions (max 10)", list(QUESTION_BANK.keys()),
                                       default=q_list or DEFAULT_QUESTIONS,
                                       format_func=lambda k: QUESTION_BANK[k]["text"])
                old_day = (datetime.strptime(row["deadline"][:10], "%Y-%m-%d").date()
                           if row["deadline"] and row["deadline"] > datetime.now().strftime("%Y-%m-%d %H:%M")
                           else datetime.now().date() + timedelta(days=3))
                new_day = st.date_input("Deadline (closes at 23:59)", value=old_day)
                if st.form_submit_button("💾 Save changes"):
                    new_q = ["understood"] + [k for k in new_q if k != "understood"]
                    _do(lambda: update_survey(sid, new_title, new_topic, new_classes, new_q, f"{new_day} 23:59"),
                        f"“{new_title}” was updated.")

        # ---- actions for each state ----
        if state == "draft":
            st.warning("This survey has not been sent to students yet.")
            needs_date = not row["deadline"] or row["deadline"] <= datetime.now().strftime("%Y-%m-%d %H:%M")
            new_deadline = _deadline_input("Deadline (closes at 23:59)", f"pub_day_{sid}") if needs_date else None
            if st.button("🚀 Publish survey", key=f"pub_{sid}"):
                _do(lambda: publish_survey(sid, new_deadline), f"“{title}” is published. Students can answer it now.")
        elif state == "open":
            st.success("Open. Students can open this link:")
            st.code(f"http://localhost:8501/?survey={sid}")
            if st.button("🔒 Close survey now", key=f"close_{sid}"):
                try:
                    close_survey(sid)
                    text = f"“{title}” is closed. Answers already sent are kept."
                    if answered >= 5 and ai_ready():  # A3: the AI analysis runs when a survey closes
                        ok, ai_text = run_ai(row)
                        text += " " + ai_text
                    st.session_state["survey_msg"] = ("ok", text)
                except NotAllowed as problem:
                    st.session_state["survey_msg"] = ("error", str(problem))
                st.rerun()
        elif state == "closed":
            st.info("🔒 Closed. Students can no longer answer or change their answers.")
            c1, c2 = st.columns([2, 1])
            with c1:
                new_deadline = _deadline_input("New deadline for reopening", f"reopen_day_{sid}")
            if c2.button("🔓 Reopen survey", key=f"reopen_{sid}"):
                _do(lambda: reopen_survey(sid, new_deadline),
                    f"“{title}” is open again. Only students who have not answered yet can answer.")
        elif state == "archived":
            st.info("🗄️ Archived. Its questions, responses and reports are kept.")
            if st.button("♻️ Restore as draft", key=f"restore_{sid}"):
                _do(lambda: restore_survey(sid),
                    f"“{title}” is a draft again. Set a new deadline before publishing.")

        if state in ("open", "closed"):
            st.divider()
            ai_box(row, answered, insight)
            if answered >= 5 and st.checkbox("👁️ Show individual responses (anonymous, access is logged)",
                                             key=f"anon_{sid}"):
                anonymous_answers(row)
            st.divider()

        if state != "archived":
            if st.button("🗄️ Archive", key=f"archive_{sid}"):
                _do(lambda: archive_survey(sid), f"“{title}” was archived. You can find it under archived surveys.")
        else:
            confirm_key = f"confirm_delete_{sid}"
            if not st.session_state.get(confirm_key):
                if st.button("🗑️ Delete permanently…", key=f"del_{sid}"):
                    st.session_state[confirm_key] = True
                    st.rerun()
            else:
                st.error(
                    f"**Delete “{title}” permanently?** This cannot be undone.\n\n"
                    f"**Will be deleted:** the survey, its questions, its {answered} responses, "
                    "its reports and its AI analyses.\n\n"
                    "**Will be kept:** all other surveys and their results, and all student and teacher accounts.")
                d1, d2 = st.columns(2)
                if d1.button("Delete Permanently", key=f"del_yes_{sid}"):
                    st.session_state.pop(confirm_key, None)
                    _do(lambda: delete_survey(sid), f"“{title}” was deleted permanently.")
                if d2.button("Cancel", key=f"del_no_{sid}"):
                    st.session_state.pop(confirm_key, None)
                    st.rerun()


def delete_box(table, person_id, name):
    """Permanent delete with a clear confirmation (rules 53-58)."""
    role = table[:-1]
    key = f"confirm_del_{role}_{person_id}"
    if not st.session_state.get(key):
        if st.button(f"🗑️ Delete this {role} permanently…", key=f"del_{role}_{person_id}"):
            st.session_state[key] = True
            st.rerun()
        return
    info = deletion_summary(table, person_id)
    if role == "student":
        deleted = f"name, login and profile, and {info['help']} help request(s)"
        kept = (f"the {info['submitted']} survey answer(s) this student sent, as anonymous class statistics "
                "(nobody can link them to this student any more)")
    else:
        deleted = (f"name, login, profile, assignments to {info['classes']} class(es) "
                   f"and {info['plans']} action plan(s)")
        kept = (f"the results of {info['surveys']} survey(s), as anonymous class statistics "
                "(no link to this teacher any more)")
    st.error(f"**Delete {name} permanently?** This cannot be undone.\n\n"
             f"**Will be deleted:** {deleted}.\n\n**Will be kept:** {kept}.")
    d1, d2 = st.columns(2)
    if d1.button("Delete Permanently", key=f"yes_{key}"):
        st.session_state.pop(key, None)
        try:
            delete_person(table, person_id)
            st.session_state["people_msg"] = ("ok", f"{name} was deleted permanently.")
        except NotAllowed as problem:
            st.session_state["people_msg"] = ("error", str(problem))
        st.rerun()
    if d2.button("Cancel", key=f"no_{key}"):
        st.session_state.pop(key, None)
        st.rerun()


def manage_students(students):
    st.markdown("**Manage students**")
    if st.session_state.get("people_msg"):
        kind, text = st.session_state.pop("people_msg")
        (st.success if kind == "ok" else st.error)(text)
    if students.empty:
        st.info("No students registered yet.")
        return
    labels = (students["first_name"] + " " + students["last_name"] + " (" + students["class"] + ")").tolist()
    pick = st.selectbox("Select a student to manage", labels, key="manage_s")
    s = students.iloc[labels.index(pick)]
    with st.form("edit_student"):
        e1, e2, e3 = st.columns(3)
        first = e1.text_input("First name", value=s["first_name"])
        last = e2.text_input("Last name", value=s["last_name"])
        cls = e3.selectbox("Class", CLASSES, index=CLASSES.index(s["class"]) if s["class"] in CLASSES else 0)
        active = st.checkbox("Account active", value=(s["active"] != "no"))
        if st.form_submit_button("Save changes"):
            try:
                update_student(s["_id"], first, last, cls, active)
                st.session_state["people_msg"] = ("ok", f"{first} {last} was updated.")
            except NotAllowed as problem:
                st.session_state["people_msg"] = ("error", str(problem))
            st.rerun()
    if st.button("🔑 Reset password", key="reset_s"):
        st.session_state["new_student_pw"] = (pick, reset_password("students", s["_id"]))
    if st.session_state.get("new_student_pw"):
        who, pw = st.session_state["new_student_pw"]
        st.warning(f"🔑 New password for **{who}**: `{pw}`")
        st.caption("Write it down now. It will not be shown again. Old logins of this student have ended.")
        if st.button("I wrote it down", key="clear_spw"):
            st.session_state.pop("new_student_pw", None)
            st.rerun()
    delete_box("students", s["_id"], f"{s['first_name']} {s['last_name']}")


ACTION_NAMES = {
    "publish_survey": "Published survey", "close_survey": "Closed survey", "reopen_survey": "Reopened survey",
    "archive_survey": "Archived survey", "restore_survey": "Restored survey", "edit_survey": "Edited survey",
    "delete_survey": "Deleted survey", "ai_insight": "AI insight created", "delete_student": "Deleted student",
    "delete_teacher": "Deleted teacher", "reset_password": "Reset password", "assign_classes": "Assigned classes",
    "edit_student": "Edited student", "remove_deleted_name": "Removed name from deletion history",
    "add_parent": "Added parent", "edit_parent": "Edited parent", "delete_parent": "Deleted parent",
    "link_parent": "Linked parent and child", "unlink_parent": "Unlinked parent and child",
    "add_class": "Added class", "edit_class": "Edited class", "delete_class": "Deleted class",
    "send_message": "Sent a message", "plan_visibility": "Changed support plan visibility", "parent_logins": "Created parent logins", "view_passwords": "Opened the password safe", "demo_names": "Generic demo names",
    "add_action_plan": "Teacher added action plan", "send_report": "Report emailed to teacher", "make_demo": "Demo data created", "migrate_csv": "Data moved to database",
}


def history_tab():
    """Deletion history and admin log. Only the Host can open this panel (rules 67-70, 112)."""
    st.subheader("🗂️ Deletion history")
    st.caption("Only visible to the Admin. Removing a name does not bring the account back "
               "and does not delete any survey answers.")
    rows = deletion_history()
    if not rows:
        st.info("Nothing has been deleted yet.")
    for r in rows:
        shown = r["display_name"] or f"Deleted {r['role'].capitalize()}"
        c1, c2 = st.columns([4, 1])
        c1.markdown(f"**{shown}** · {r['role']} · deleted {r['deleted_at'][:16]} by {r['deleted_by']}")
        if r["display_name"] and r["role"] in ("student", "teacher"):
            if c2.button("Remove name", key=f"rmname_{r['id']}"):
                remove_history_name(r["id"])
                st.rerun()

    st.divider()
    st.subheader("📝 Recent admin actions")
    actions = recent_actions(50)
    if not actions:
        st.info("No actions yet.")
    else:
        st.dataframe(pd.DataFrame([{
            "When": a["created_at"][:16], "Who": a["actor"],
            "Action": ACTION_NAMES.get(a["action"], a["action"]),
            "Details": a["details"] or "",
        } for a in actions]), hide_index=True)


def teacher_reports():
    """R1/R2: the Host reviews a teacher's PDF report and sends it to that teacher only."""
    st.subheader("📧 Teacher reports")
    st.caption("Each report only contains the anonymous results of that teacher's own classes. "
               "It is sent only to the email address saved for that teacher.")
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    teachers = teachers[teachers["active"] != "no"]
    if teachers.empty:
        st.info("No active teachers.")
        return
    labels = (teachers["first_name"] + " " + teachers["last_name"] + " (" + teachers["subject"] + ")").tolist()
    pick = st.selectbox("Teacher", labels, key="report_teacher")
    t = teachers.iloc[labels.index(pick)]
    name = f"{t['first_name']} {t['last_name']}"

    responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
    data = responses[(responses["teacher"] == name) & (responses["class"].isin(teacher_classes(t["_id"])))].copy()
    if len(data) < 5:
        st.info("🔒 Fewer than 5 responses for this teacher. No report yet (this protects student privacy).")
        return
    data["clarity"] = pd.to_numeric(data["clarity"], errors="coerce")
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    saved = latest_insights()
    insights = [(s["title"], saved[s["survey_id"]]) for _, s in surveys[surveys["teacher"] == name].iloc[::-1].iterrows()
                if s["survey_id"] in saved]
    pdf = teacher_pdf(name, t["subject"], "All my classes", data, insights)
    filename = f"VisionMapp_{t['last_name']}.pdf".replace(" ", "_")

    st.download_button("⬇️ Download to review", pdf, file_name=filename, mime="application/pdf",
                       key=f"review_{t['_id']}")
    st.markdown(f"**Recipient:** {t['email'] or '– no email saved –'}  \n"
                f"**Contents:** {len(data)} anonymous responses, {len(insights)} AI insight(s)")
    if not valid_email(t["email"]):
        st.warning("This teacher has no valid email address. Add it in the Teachers tab.")
        return
    if not mail_ready():
        st.info("📧 Email is not set up yet. Add SMTP_EMAIL and SMTP_APP_PASSWORD to secrets.toml to send reports.")
        return
    reviewed = st.checkbox("I have reviewed this report", key=f"reviewed_{t['_id']}")
    if st.button(f"📧 Send to {name}", key=f"send_{t['_id']}", disabled=not reviewed):
        try:
            with st.spinner("Sending..."):
                send_report(t["email"], name, pdf, filename)
            log_report_sent(t["_id"])
            st.success(f"✅ The report was sent to {name}.")
        except MailUnavailable as problem:
            st.error(f"📧 {problem}")


def school_counts():
    """How many classes, subjects and parents are in the database."""
    conn = get_conn()
    try:
        return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("classes", "subjects", "parents")}
    finally:
        conn.close()


def host_page():
    if not st.session_state.get("host_ok"):
        st.markdown("### 👑 Admin Login")
        st.caption("Only the school administration can open this panel.")
        with st.form("admin_login"):
            pwd = st.text_input("Admin password", type="password")
            ok = st.form_submit_button("Log in")
        if ok:
            if pwd == HOST_PASSWORD:
                st.session_state["host_ok"] = True
                st.rerun()
            else:
                st.error("Wrong password.")
        return

    section = admin_menu()
    topbar(section, "Admin User")
    SECTIONS[section]()

def dashboard_section():
    welcome_banner("Admin User", "Here is the complete picture of your school today. You have full administrative control.")
    students = load_data(STUDENTS_FILE, STUDENT_COLS)
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
    done = load_data(COMPLETIONS_FILE, COMPLETION_COLS)
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    helps = load_data(HELP_FILE, HELP_COLS)

    # ---- Dashboard look: rounded cards, coloured tags, one dark card ----
    st.markdown("""
    <style>
    .vm-section { font-size:1.15rem; font-weight:600; color:#172033; margin:18px 0 10px 0; }
    .vm-badge { display:inline-block; background:#172033; color:#FFFFFF; border-radius:999px;
                font-size:0.75rem; font-weight:600; padding:2px 9px; margin-left:6px; vertical-align:middle; }
    .vm-card { background:#FFFFFF; border-radius:18px; padding:16px 18px; margin-bottom:12px;
               box-shadow:0 2px 10px rgba(23,32,51,0.06); }
    .vm-card-top { display:flex; justify-content:space-between; align-items:center; margin-bottom:10px; }
    .vm-tag { border-radius:8px; padding:3px 10px; font-size:0.78rem; font-weight:600; }
    .vm-date { color:#778197; font-size:0.78rem; }
    .vm-card-title { font-size:1.02rem; font-weight:600; color:#172033; margin-bottom:4px; }
    .vm-card-text { font-size:0.86rem; color:#5A6478; line-height:1.4; }
    .vm-bar { background:#EEE9FB; border-radius:99px; height:8px; margin-top:12px; }
    .vm-bar-fill { background:#7950D8; border-radius:99px; height:8px; }
    .vm-foot { display:flex; justify-content:space-between; color:#778197; font-size:0.78rem; margin-top:6px; }
    .st-key-vm_dark { background:#172033; border-radius:22px; padding:18px 18px 8px 18px; }
    .st-key-vm_dark p, .st-key-vm_dark h3 { color:#FFFFFF !important; }
    .st-key-vm_dark .js-plotly-plot, .st-key-vm_light .js-plotly-plot { border:none !important; box-shadow:none !important;
                                                                        padding:0 !important; background:transparent !important; }
    .st-key-vm_light { background:#FFFFFF; border-radius:22px; padding:18px 18px 8px 18px;
                       box-shadow:0 2px 10px rgba(23,32,51,0.06); }
    </style>
    """, unsafe_allow_html=True)

    TAGS = {
        "Turkish": ("#D3F3E8", "#127A5B"), "Mathematics": ("#E9E1FB", "#5B3BB0"),
        "English": ("#FDECD3", "#A8661A"), "Help": ("#FBE0E2", "#B23A44"),
        "Alert": ("#FBE0E2", "#B23A44"), "Survey": ("#E9E1FB", "#5B3BB0"),
        "Draft": ("#ECEEF3", "#5A6478"),"Participation": ("#FDECD3", "#A8661A"),
    }

    def tag(name):
        bg, fg = TAGS.get(name, ("#ECEEF3", "#5A6478"))
        return f'<span class="vm-tag" style="background:{bg};color:{fg}">{html.escape(name)}</span>'

    def nice_date(d):
        try:
            return datetime.strptime(str(d)[:10], "%Y-%m-%d").strftime("%d %b")
        except ValueError:
            return html.escape(str(d))
    def card(tag_name, date, title, text, extra=""):
        return (f'<div class="vm-card"><div class="vm-card-top">{tag(tag_name)}'
                f'<span class="vm-date">📅 {nice_date(date)}</span></div>'
                f'<div class="vm-card-title">{html.escape(title)}</div>'
                f'<div class="vm-card-text">{text}</div>{extra}</div>')

    def section(title, count):
        st.markdown(f'<div class="vm-section">{title}<span class="vm-badge">{count}</span></div>',
                    unsafe_allow_html=True)

    # ---- 1. Time period and "last updated" ----
    p1, p2 = st.columns([3, 2])
    period = p1.radio("Period", ["Today", "This week", "This month"],
                      index=2, horizontal=True, key="dash_period")
    now = datetime.now()
    p2.caption(f"🕒 Last updated: {now.strftime('%d %b %Y, %H:%M')}")

    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "Today":
        start = day_start
        prev_start = start - timedelta(days=1)
    elif period == "This week":
        start = day_start - timedelta(days=now.weekday())
        prev_start = start - timedelta(days=7)
    else:
        start = day_start.replace(day=1)
        prev_start = (start - timedelta(days=1)).replace(day=1)
    start_s = start.strftime("%Y-%m-%d")
    prev_s = prev_start.strftime("%Y-%m-%d")

    def this_period(df, col):
        return df[df[col].str[:10] >= start_s]

    def last_period(df, col):
        d = df[col].str[:10]
        return df[(d >= prev_s) & (d < start_s)]

    # ---- 2. Key numbers with arrows (compared with the previous period) ----
    total = len(students)
    joined_now = this_period(done, "timestamp")["student"].nunique()
    joined_before = last_period(done, "timestamp")["student"].nunique()
    part_now = round(joined_now / total * 100) if total else 0
    part_before = round(joined_before / total * 100) if total else 0
    now_str = now.strftime("%Y-%m-%d %H:%M")
    published = surveys[(surveys["status"] == "published")
                        & ((surveys["deadline"] == "") | (surveys["deadline"] >= now_str))]
    drafts = surveys[surveys["status"] == "draft"]
    open_helps = helps[helps["status"] == "open"]
    new_helps = len(this_period(helps, "date"))

    # ---- Colourful number cards (all numbers come from the database) ----
    counts = school_counts()
    today_s = now.strftime("%Y-%m-%d")
    active_students = len(students[students["active"] != "no"]) if "active" in students else total
    answered_today = done[done["timestamp"].str[:10] == today_s]["student"].nunique()
    prev_name = {"Today": "yesterday", "This week": "last week", "This month": "last month"}[period]
    diff = part_now - part_before
    stat_cards([
        (active_students, "Active students", "navy", "🎓"),
        (len(teachers[teachers["active"] != "no"]), "Teachers", "green", "👩‍🏫"),
        (counts["classes"], "Classes", "blue", "🏫"),
        (counts["subjects"], "Subjects", "purple", "📚"),
        (counts["parents"], "Parents", "pink", "👪"),
        (len(published), "Active surveys", "orange", "📝"),
        (len(responses), "Survey answers", "blue", "💬"),
        (f"{answered_today}/{active_students}", "Today's participation", "green", "✅",
         "students answered a survey today"),
        (f"{part_now}%", f"Participation · {period}", "navy", "📈",
         f"{diff:+} pts vs {prev_name}" if diff != 0 else "same as before"),
        (len(open_helps), "Open help requests", "red", "🆘", f"{new_helps} new" if new_helps else "no new requests"),
    ])
    st.caption("🔒 Individual answers are never shown here. Only grouped results are displayed to protect student privacy.")

    # ---- Class alerts (calculated first, so the to-do list can use them) ----
    alerts = []
    all_resp = responses[responses["understood"] != ""].copy()
    school_avg = 0
    if len(all_resp) >= 5:
        all_resp["yes"] = (all_resp["understood"] == "Yes, completely") * 100
        all_resp["week"] = pd.to_datetime(all_resp["timestamp"].str[:10]).dt.to_period("W")
        school_avg = round(all_resp["yes"].mean())
        for (cls, subj), grp in all_resp.groupby(["class", "subject"]):
            if len(grp) < 5:
                continue  # too few answers: hidden to protect privacy
            rate_now = round(grp["yes"].mean())
            weeks = grp.groupby("week")["yes"].agg(["mean", "count"])
            weeks = weeks[weeks["count"] >= 5]
            hard = grp[grp["difficult_part"] != ""]["difficult_part"].value_counts()
            topic = f" Most difficult topic: **{hard.index[0]}**." if not hard.empty else ""
            change = round(weeks["mean"].iloc[-1] - weeks["mean"].iloc[-2]) if len(weeks) >= 2 else 0
            if rate_now < school_avg - 15:
                alerts.append(("red", cls, subj,
                               f"🔴 **{cls} · {subj}**: {rate_now}% understood completely "
                               f"(school average: {school_avg}%). Students may need more support.{topic}"))
            elif change <= -15:
                alerts.append(("yellow", cls, subj,
                               f"🟡 **{cls} · {subj}**: understanding dropped by {abs(change)} points "
                               f"compared to the previous week.{topic}"))
            elif change >= 15:
                alerts.append(("green", cls, subj,
                               f"🟢 **{cls} · {subj}**: understanding improved by {change} points "
                               "compared to the previous week. 🎉"))

    # ---- Survey progress: how many students answered each published survey ----
    progress = []
    for _, s in published.iterrows():
        s_classes = [c for c in str(s["classes"]).split(",") if c]
        expected = len(students[students["class"].isin(s_classes)])
        answered = done[done["survey_id"] == s["survey_id"]]["student"].nunique()
        pct = round(answered / expected * 100) if expected else 0
        progress.append((s, s_classes, expected, answered, min(pct, 100)))

    # ---- Participation: on a survey day, what share of the class answered? ----
    period_done = this_period(done, "timestamp").copy()
    period_done["day"] = period_done["timestamp"].str[:10]
    part = {}
    for cls in CLASSES:
        size = len(students[students["class"] == cls])
        for subj in SUBJECTS:
            grp = period_done[(period_done["class"] == cls) & (period_done["subject"] == subj)]
            survey_days = grp["day"].nunique()
            if size and survey_days:
                part[(cls, subj)] = (min(round(len(grp) / (size * survey_days) * 100), 100), len(grp))
    class_avg = {}
    for cls in CLASSES:
        vals = [part[(cls, subj)][0] for subj in SUBJECTS if (cls, subj) in part]
        if vals:
            class_avg[cls] = round(sum(vals) / len(vals))
    lowest = min(class_avg, key=class_avg.get) if class_avg else None
    left, right = st.columns([3, 2], gap="large")

    # ================= LEFT: board with cards =================
    with left:
        # ---- Needs your attention ----
        todo = []
        if len(open_helps) > 0:
            todo.append(("Help", now.strftime("%d %b"), f"{len(open_helps)} help request(s)",
                         "Students asked for extra help. See Help Requests below."))
        for a in alerts:
            if a[0] == "red":
                todo.append(("Alert", now.strftime("%d %b"), f"{a[1]} · {a[2]} needs attention",
                             "Understanding is well below the school average. "
                             "Consider sharing the report with the teacher."))
        if lowest is not None and class_avg[lowest] < 40:
            todo.append(("Participation", now.strftime("%d %b"), f"Low participation in {lowest}",
                         f"Only {class_avg[lowest]}% of {lowest} answers on a survey day. "
                         "A short reminder in the class group may help."))
        missing = sorted(progress, key=lambda p: p[2] - p[3], reverse=True)
        for s, s_classes, expected, answered, pct in missing[:2]:
            if expected - answered > 0:
                todo.append(("Survey", s["created"][:10], s["title"],
                             f"{expected - answered} students have not answered yet."))
        if len(drafts) > 0:
            todo.append(("Draft", now.strftime("%d %b"), f"{len(drafts)} draft survey(s)",
                         "Not published yet. Open the Surveys tab to check and publish them."))

        section("Needs your attention", len(todo))
        if not todo:
            st.success("Nothing urgent right now. 🎉")
        cols = st.columns(2)
        for n, (t, d, title, text) in enumerate(todo):
            cols[n % 2].markdown(card(t, d, title, html.escape(text)), unsafe_allow_html=True)

        # ---- Active surveys ----
        section("Active surveys", len(progress))
        if not progress:
            st.info("No published surveys yet.")
        cols = st.columns(2)
        for n, (s, s_classes, expected, answered, pct) in enumerate(progress):
            extra = (f'<div class="vm-bar"><div class="vm-bar-fill" style="width:{pct}%"></div></div>'
                     f'<div class="vm-foot"><span>👥 {answered}/{expected} answered</span>'
                     f'<span>{pct}%</span></div>')
            text = f"Topic: {html.escape(s['topic'])} · Classes: {html.escape(', '.join(s_classes))}"
            cols[n % 2].markdown(card(s["subject"], s["created"][:10], s["title"], text, extra),
                                 unsafe_allow_html=True)

        # ---- Help requests: only students who asked for help are listed ----
        section("Help requests", len(open_helps))
        if open_helps.empty:
            st.success("No open help requests.")
        else:
            st.caption("These students asked for extra help. Their survey answers are not shown.")
            cols = st.columns(2)
            for n, (i, h) in enumerate(open_helps.iterrows()):
                with cols[n % 2]:
                    st.markdown(card(h["subject"], h["date"], h["student"],
                                     "Asked for extra help. The school may contact this student."),
                                unsafe_allow_html=True)
                    if st.button("✅ Mark as handled", key=f"help_{i}"):
                        helps.at[i, "status"] = "handled"
                        save_data(helps, HELP_FILE)
                        st.rerun()

    # ================= RIGHT: charts =================
    with right:
        # ---- Dark card: did students understand? (selected period) ----
        with st.container(key="vm_dark"):
            period_resp = this_period(all_resp, "timestamp") if len(all_resp) else all_resp
            st.markdown(f"### Understanding · {period}")
            if len(period_resp) < 5:
                st.markdown("🔒 Not enough responses in this period (at least 5 needed).")
            else:
                labels = ["Yes, completely", "Partly", "No"]
                values = [int((period_resp["understood"] == x).sum()) for x in labels]
                fig = go.Figure(go.Pie(labels=labels, values=values, hole=0.62, sort=False,
                                       marker=dict(colors=["#5ED3A6", "#F7C46C", "#F08A93"],
                                                   line=dict(color="#172033", width=6)),
                                       textinfo="none"))
                fig.update_layout(
                    paper_bgcolor="#172033", plot_bgcolor="#172033", height=300,
                    margin=dict(t=10, b=10, l=10, r=10),
                    legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center",
                                font=dict(color="#FFFFFF")),
                    annotations=[dict(text=f"<b>{sum(values)}</b><br>responses", showarrow=False,
                                      font=dict(color="#FFFFFF", size=22))],
                )
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

        # ---- Light card: answers per day in the latest week with data ----
        with st.container(key="vm_light"):
            if responses.empty:
                st.markdown("### Responses per day")
                st.info("No responses yet.")
            else:
                days = pd.to_datetime(responses["timestamp"].str[:10])
                week_start = days.max() - timedelta(days=days.max().weekday())
                in_week = days[(days >= week_start) & (days < week_start + timedelta(days=7))]
                names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
                counts = [int((in_week.dt.weekday == d).sum()) for d in range(7)]
                top_day = counts.index(max(counts))
                st.markdown(f"### {len(in_week)} responses")
                st.caption(f"Week of {week_start.strftime('%d %b %Y')} (latest week with answers)")
                fig = go.Figure(go.Bar(
                    x=names, y=counts, marker_cornerradius=12,
                    text=counts, textposition="outside", textfont=dict(color="#172033", size=13),
                    marker_color=["#7950D8" if d == top_day else "#C9BBF2" for d in range(7)],
                    hovertemplate="%{x}: %{y} responses<extra></extra>"))
                fig.update_layout(height=260, margin=dict(t=10, b=10, l=10, r=10),
                                  paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                                  yaxis=dict(visible=False, range=[0, max(counts) * 1.2 + 1]),
                                  xaxis=dict(showgrid=False))
                st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False})

        # ---- Class alerts (grouped by class and subject, never by student) ----
        section("Class alerts", len(alerts))
        if len(all_resp) < 5:
            st.info("Not enough responses yet for class alerts.")
        elif not alerts:
            st.success("No alerts. All classes are close to the school average.")
        for level, cls, subj, text in alerts:
            if level == "red":
                st.error(text)
            elif level == "yellow":
                st.warning(text)
            else:
                st.success(text)
        st.caption(f"Compared with the school average ({school_avg}%) and the previous week. "
                   "Classes with fewer than 5 responses are not shown. Understanding is self-reported.")

    # ---- Participation table: one row per class, can be filtered by subject ----
    t1, t2 = st.columns([3, 1])
    with t1:
        section("Participation by class", period)
    subj_pick = t2.selectbox("Subject", ["All subjects"] + SUBJECTS, key="part_subject",
                             label_visibility="collapsed")

    if not part:
        st.info("No survey answers in this period yet.")
    else:
        subs = SUBJECTS if subj_pick == "All subjects" else [subj_pick]
        table = []
        for cls in CLASSES:
            size = len(students[students["class"] == cls])
            vals = [part[(cls, s)][0] for s in subs if (cls, s) in part]
            answers = sum(part[(cls, s)][1] for s in subs if (cls, s) in part)
            pct = round(sum(vals) / len(vals)) if vals else None
            table.append((cls, size, answers, pct))
        table.sort(key=lambda r: -1 if r[3] is None else r[3], reverse=True)

        rows_html = ""
        for cls, size, answers, pct in table:
            if pct is None:
                bar, chip = '<span style="color:#778197">No surveys yet</span>', ""
            else:
                if pct >= 60:
                    dot, label = "#20B486", "Very active"
                elif pct >= 40:
                    dot, label = "#F4A340", "Average"
                else:
                    dot, label = "#E45B65", "Needs reminder"
                bar = (f'<div class="vm-tcell"><div class="vm-tbar"><div class="vm-tfill" style="width:{pct}%">'
                       f'</div></div><span>{pct}%</span></div>')
                chip = f'<span class="vm-chip"><span class="vm-dot" style="background:{dot}"></span>{label}</span>'
            rows_html += (f'<tr><td><b>{cls}</b></td><td>{size}</td><td>{answers}</td>'
                          f'<td>{bar}</td><td>{chip}</td></tr>')

        st.markdown(
            "<style>"
            ".vm-tcard { background:#FFFFFF; border:1px solid #E6E8EF; border-radius:16px; overflow:hidden;"
            " box-shadow:0 2px 10px rgba(23,32,51,0.06); margin-bottom:10px; }"
            ".vm-tbl { width:100%; border-collapse:collapse !important; margin:0 !important; }"
            ".vm-tbl th { text-align:left; font-size:0.78rem; color:#778197; font-weight:600; padding:12px 18px;"
            " background:#FAFAFC !important; border:none !important; border-bottom:1px solid #EEF0F4 !important; }"
            ".vm-tbl td { padding:14px 18px; border:none !important; border-bottom:1px solid #EEF0F4 !important;"
            " font-size:0.9rem; color:#172033; }"
            ".vm-tcell { display:flex; align-items:center; gap:12px; }"
            ".vm-tbar { flex:1; background:#EEE9FB; border-radius:99px; height:8px; min-width:120px; }"
            ".vm-tfill { background:#7950D8; border-radius:99px; height:8px; }"
            ".vm-chip { border:1px solid #E6E8EF; border-radius:8px; padding:3px 9px; font-size:0.75rem;"
            " font-weight:600; white-space:nowrap; }"
            ".vm-dot { display:inline-block; width:7px; height:7px; border-radius:50%; margin-right:6px; }"
            ".vm-tfoot { display:flex; justify-content:space-between; padding:12px 18px; color:#778197; font-size:0.8rem; }"
            "</style>"
            '<div class="vm-tcard"><table class="vm-tbl">'
            "<tr><th>Class</th><th>Students</th><th>Answers</th><th>Participation ↓</th><th>Status</th></tr>"
            f"{rows_html}</table>"
            f'<div class="vm-tfoot"><span>Showing {len(table)} classes · {html.escape(subj_pick)}</span>'
            f"<span>{html.escape(period)}</span></div></div>",
            unsafe_allow_html=True)

        ranked = [r for r in table if r[3] is not None]
        if ranked:
            top, low = ranked[0], ranked[-1]
            st.markdown(f"💡 **{low[0]}** has the lowest participation ({low[3]}%). "
                        "A short reminder in the class group may help. "
                        f"**{top[0]}** is the most active class ({top[3]}%).")
        st.caption("Participation = on a survey day, the share of the class that answered. "
                   "🟢 60% or more · 🟠 40–59% · 🔴 below 40%")

    st.divider()
    with st.expander("⚠️ Danger zone: reset demo data"):
        st.warning("This replaces ALL teachers and students with demo data. "
                   "All usernames and passwords will be deleted.")
        sure = st.checkbox("I understand, all logins will be deleted", key="demo_sure")
        if st.button("Load demo teachers & students", disabled=not sure):
            load_demo_data()
            st.success("Demo data loaded. Create new logins in the Teachers and Students tabs.")
        st.divider()
        st.markdown("**Use generic demo names** (Student 1 Demo, Teacher 1 Demo, Parent 1 Demo …)")
        st.caption("Renames every student, teacher and parent, with usernames student1, teacher1, parent1 … and demo "
                   "emails like student1@example.com. Passwords stay the same. Survey answers are not touched.")
        sure2 = st.checkbox("I understand, all names and usernames change", key="names_sure")
        if st.button("Rename to generic demo names", disabled=not sure2):
            n = use_generic_demo_names()
            st.success(f"{n} accounts renamed. Usernames are now student1, teacher1, parent1 … "
                       "(passwords are unchanged).")


# =====================================================================
#  TEACHERS (redesign 6 Dec): cards, counters, filters, table, Manage window
# =====================================================================
def _initials(t):
    return html.escape(("".join(w[:1] for w in f"{t['first_name']} {t['last_name']}".split()[:2]) or "T").upper())


@st.dialog("➕ Add teacher", width="large")
def add_teacher_dialog():
    a, b = st.columns(2)
    fn = a.text_input("First name *", key="at_fn")
    ln = b.text_input("Last name *", key="at_ln")
    subj = a.selectbox("Specialization (subject) *", SUBJECTS, key="at_subj")
    email = b.text_input("Email", placeholder="empty = demo email", key="at_email")
    st.caption("The new teacher is assigned to every class for this subject. Change it later with ⚙️ Manage.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key="at_cancel"):
        st.rerun()
    if c2.button("Add Teacher", type="primary", use_container_width=True, key="at_add"):
        if not fn.strip() or not ln.strip() or (email.strip() and not _email_ok(email)):
            st.error("Please fill in the name. If you type an email, it must be a valid address.")
            return
        teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
        new = pd.DataFrame([{"first_name": fn.strip(), "last_name": ln.strip(), "subject": subj,
                             "email": email.strip()}])
        save_data(pd.concat([teachers, new], ignore_index=True), TEACHERS_FILE)
        st.session_state["people_msg"] = ("ok", f"{fn} {ln} was added. Create a login in 'Teacher logins'.")
        st.rerun()


@st.dialog("✏️ Edit teacher", width="large")
def edit_teacher_dialog(t):
    a, b = st.columns(2)
    fn = a.text_input("First name *", value=t["first_name"], key="et_fn")
    ln = b.text_input("Last name *", value=t["last_name"], key="et_ln")
    subj = a.selectbox("Specialization (subject)", SUBJECTS,
                       index=SUBJECTS.index(t["subject"]) if t["subject"] in SUBJECTS else 0, key="et_subj")
    email = b.text_input("Email", value=t["email"], key="et_email")
    status = st.selectbox("Status", ["Active", "Inactive"], index=0 if t["active"] != "no" else 1, key="et_status")
    if st.button("💾 Save changes", type="primary", key="et_save"):
        if not fn.strip() or not ln.strip() or (email.strip() and not _email_ok(email)):
            st.error("Please fill in the name and a valid email address.")
            return
        teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
        i = teachers.index[teachers["_id"] == t["_id"]][0]
        teachers.at[i, "first_name"], teachers.at[i, "last_name"] = fn.strip(), ln.strip()
        teachers.at[i, "subject"], teachers.at[i, "email"] = subj, email.strip()
        teachers.at[i, "active"] = "yes" if status == "Active" else "no"
        save_data(teachers, TEACHERS_FILE)
        st.session_state["people_msg"] = ("ok", f"{fn} {ln} was updated.")
        st.rerun()
    st.markdown("**🔑 Password** · only the Admin can change teacher passwords.")
    if st.button("Create a new password", key="et_reset"):
        st.session_state["dlg_teacher_pw"] = reset_password("teachers", t["_id"])
    if st.session_state.get("dlg_teacher_pw"):
        st.warning(f"New password for **{html.escape(t['first_name'] + ' ' + t['last_name'])}**: "
                   f"`{st.session_state['dlg_teacher_pw']}`")
        st.caption("Write it down now. It will not be shown again. Old logins of this teacher have ended.")


@st.dialog("👁️ Teacher overview", width="large")
def view_teacher_dialog(t):
    jobs = assignments_of(t["_id"])
    info = deletion_summary("teachers", t["_id"])
    status = badge("ACTIVE", "green") if t["active"] != "no" else badge("INACTIVE", "grey")
    c1, c2 = st.columns(2)
    c1.markdown(_field("Name", html.escape(t["first_name"] + " " + t["last_name"]))
                + _field("Email", html.escape(t["email"] or "—"))
                + _field("Specialization", badge((t["subject"] or "—").upper(), "blue")), unsafe_allow_html=True)
    c2.markdown(_field("Username", html.escape(t["username"] or "No login yet")) + _field("Status", status)
                + _field("Surveys", info["surveys"]) + _field("Action plans", info["plans"]), unsafe_allow_html=True)
    st.markdown("**Classes & subjects**")
    st.markdown(" ".join(badge(f"{j['class']} · {j['subject']}", "purple") for j in jobs) or "No classes yet.",
                unsafe_allow_html=True)


@st.dialog("⚙️ Assignments", width="large")
def manage_teacher_dialog(t):
    st.markdown(f"**{html.escape(t['first_name'] + ' ' + t['last_name'])}** · "
                f"{badge((t['subject'] or '—').upper(), 'blue')}", unsafe_allow_html=True)
    jobs = assignments_of(t["_id"])
    with st.container(key="vm_thead_assign"):
        h = st.columns([3, 3, 1])
        h[0].markdown("**CLASS**")
        h[1].markdown("**SUBJECT**")
    if not jobs:
        st.info("No classes assigned yet.")
    for j in jobs:
        with st.container(key=f"vm_row_a{t['_id']}_{j['class']}_{j['subject']}"):
            c = st.columns([3, 3, 1], vertical_alignment="center")
            c[0].write(f"Class {j['class']}")
            c[1].write(j["subject"])
            if c[2].button("🗑️", key=f"rm_{j['class']}_{j['subject']}", help="Remove"):
                remove_assignment(t["_id"], j["class"], j["subject"])
                st.rerun()
    st.markdown("")
    c1, c2 = st.columns(2)
    cls = c1.selectbox("Class", CLASSES, index=None, placeholder="Select class…", key="as_class")
    subj = c2.selectbox("Subject", SUBJECTS, index=SUBJECTS.index(t["subject"]) if t["subject"] in SUBJECTS else None,
                        placeholder="Select subject…", key="as_subj")
    if st.button("➕ Assign Class & Subject", type="primary", disabled=not (cls and subj), key="as_add"):
        add_assignment(t["_id"], cls, subj)
        st.rerun()
    st.caption("The teacher only sees the anonymous results of the classes listed here.")


@st.dialog("Are you sure?")
def delete_teacher_dialog(t):
    name = f"{t['first_name']} {t['last_name']}"
    info = deletion_summary("teachers", t["_id"])
    st.markdown(f'Delete teacher **"{html.escape(name)}"**?')
    st.caption(f"Will be deleted: name, login, profile, assignments to {info['classes']} class(es) and "
               f"{info['plans']} action plan(s). Will be kept: the results of {info['surveys']} survey(s) as "
               "anonymous class statistics. The deletion is saved in the Archive.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key="dt_cancel"):
        st.rerun()
    if c2.button("Yes, Delete", type="primary", use_container_width=True, key="dt_yes"):
        try:
            delete_person("teachers", t["_id"])
            st.session_state["people_msg"] = ("ok", f"{name} was deleted. You can see it in the Archive.")
        except NotAllowed as problem:
            st.session_state["people_msg"] = ("error", str(problem))
        st.rerun()


def _clear_teacher_filters():
    for k in ("tf_search", "tf_subj", "tf_status"):
        st.session_state.pop(k, None)


def teachers_section():
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    t1, t2 = st.columns([4, 1])
    with t1:
        page_title("Teachers Management", "👩‍🏫")
    if t2.button("➕ Add Teacher", type="primary", use_container_width=True):
        add_teacher_dialog()
    if st.session_state.get("people_msg"):
        kind, text = st.session_state.pop("people_msg")
        (st.success if kind == "ok" else st.error)(text)
    st.session_state.pop("dlg_teacher_pw", None)

    counts = assignment_counts()
    active_n = int((teachers["active"] != "no").sum())
    stat_cards([
        (len(teachers), "Total teachers", "navy", "👩‍🏫"),
        (active_n, "Active", "green", "✅"),
        (sum(v[2] for v in counts.values()), "Total assignments", "blue", "🔗"),
        (teachers["subject"].replace("", pd.NA).nunique(), "Subjects taught", "orange", "📚"),
    ])
    status_tabs([("All", len(teachers), "navy"), ("Active", active_n, "green"),
                 ("Inactive", len(teachers) - active_n, "grey")])

    with st.container(border=True):
        st.markdown("**▽ Filters**")
        f1, f2, f3, f4 = st.columns([3, 2, 2, 1])
        search = f1.text_input("Search", placeholder="Search teachers…", key="tf_search")
        subj = f2.selectbox("Specialization", ["All Subjects"] + SUBJECTS, key="tf_subj")
        status = f3.selectbox("Status", ["All", "Active", "Inactive"], key="tf_status")
        f4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        f4.button("✕ Clear", on_click=_clear_teacher_filters, use_container_width=True, key="tf_clear")

    view = teachers.copy()
    if search:
        view = view[(view["first_name"] + " " + view["last_name"] + " " + view["email"])
                    .str.contains(search, case=False, regex=False)]
    if subj != "All Subjects":
        view = view[view["subject"] == subj]
    if status != "All":
        view = view[(view["active"] != "no") == (status == "Active")]

    export = pd.DataFrame({
        "Teacher": view["first_name"] + " " + view["last_name"], "Email": view["email"],
        "Specialization": view["subject"],
        "Classes": [counts.get(str(i), (0, 0, 0))[0] for i in view["_id"]],
        "Subjects": [counts.get(str(i), (0, 0, 0))[1] for i in view["_id"]],
        "Status": view["active"].map(lambda a: "Inactive" if a == "no" else "Active"),
        "Username": view["username"],
    })
    export = password_bar("teachers", export, view["_id"])
    export_buttons(export, "Teachers", "teachers")
    page = paginate(view, "teachers")

    widths = [2.6, 2.4, 1.6, 1, 1, 1.2, 2.6]
    with st.container(key="vm_thead_teachers"):
        for col, title in zip(st.columns(widths),
                              ["Teacher", "Contact", "Specialization", "Classes", "Subjects", "Status", "Actions"]):
            col.markdown(f"**{title.upper()}**")
    if page.empty:
        st.info("No teachers match these filters.")
    for _, t in page.iterrows():
        n_cls, n_subj, _n = counts.get(str(t["_id"]), (0, 0, 0))
        with st.container(key=f"vm_row_t{t['_id']}"):
            c = st.columns(widths, vertical_alignment="center")
            user = f"<br><span style='color:#6B7488;font-size:0.78rem;margin-left:38px'>@{html.escape(t['username'])}</span>" \
                if t["username"] else ""
            c[0].markdown(f'<span class="vm-avatar-sm">{_initials(t)}</span> '
                          f'<b>{html.escape(t["first_name"] + " " + t["last_name"])}</b>{user}', unsafe_allow_html=True)
            c[1].markdown(f"<span style='font-size:0.85rem;word-break:break-all'>{html.escape(t['email']) or '—'}</span>",
                          unsafe_allow_html=True)
            c[2].markdown(badge((t["subject"] or "—").upper(), "blue"), unsafe_allow_html=True)
            c[3].markdown(badge(n_cls, "purple"), unsafe_allow_html=True)
            c[4].markdown(badge(n_subj, "purple"), unsafe_allow_html=True)
            c[5].markdown(badge("ACTIVE", "green") if t["active"] != "no" else badge("INACTIVE", "grey"),
                          unsafe_allow_html=True)
            a1, a2, a3, a4 = c[6].columns(4)
            if a1.button("👁️", key=f"tview_{t['_id']}", help="Overview"):
                view_teacher_dialog(t)
            if a2.button("✏️", key=f"tedit_{t['_id']}", help="Edit"):
                edit_teacher_dialog(t)
            if a3.button("⚙️", key=f"tman_{t['_id']}", help="Manage classes & subjects"):
                manage_teacher_dialog(t)
            if a4.button("🗑️", key=f"tdel_{t['_id']}", help="Delete"):
                delete_teacher_dialog(t)

    st.divider()
    with st.expander("🔑 Teacher logins"):
        login_tools(teachers, TEACHERS_FILE, TEACHER_COLS, "teachers", "teachers")


# =====================================================================
#  PASSWORD SAFE: the Admin can see saved passwords after typing the
#  Admin password again (10 minutes). Every opening is in the audit log.
# =====================================================================
UNLOCK_MINUTES = 10


def _passwords_unlocked():
    return st.session_state.get("pw_unlocked_until", 0) > time.time()


@st.dialog("🔒 Show usernames & passwords")
def unlock_passwords_dialog():
    st.caption(f"Passwords are stored encrypted. Type the Admin password again to see them for "
               f"{UNLOCK_MINUTES} minutes. 🔍 This access is logged.")
    pwd = st.text_input("Admin password", type="password", key="unlock_pwd")
    if st.button("Unlock", type="primary", key="unlock_btn"):
        if hmac.compare_digest(pwd.encode(), str(HOST_PASSWORD).encode()):
            st.session_state["pw_unlocked_until"] = time.time() + UNLOCK_MINUTES * 60
            st.session_state.pop("pw_logged", None)
            st.rerun()
        st.error("Wrong password.")


def password_bar(table, export, ids):
    """Adds a Password column to the CSV / PDF / PRINT export while the safe is unlocked."""
    if not secret_box_ready():
        st.caption("🔒 Password safe is off. To turn it on: `./venv/bin/pip install cryptography` "
                   "and add PASSWORD_KEY to secrets.toml.")
        return export
    if not _passwords_unlocked():
        if st.button("🔑 Show usernames & passwords", key=f"unlock_{table}"):
            unlock_passwords_dialog()
        return export
    logged = st.session_state.setdefault("pw_logged", set())
    pw = saved_passwords(table, log=table not in logged)
    logged.add(table)
    export = export.copy()
    export["Password"] = [pw.get(str(i)) or "— (create a new one to see it)" for i in ids]
    left = int((st.session_state["pw_unlocked_until"] - time.time()) // 60) + 1
    c1, c2 = st.columns([4, 1])
    c1.warning(f"🔓 Passwords are visible in CSV / PDF / PRINT for {left} more minute(s). This access is logged.")
    if c2.button("🔒 Hide", key=f"lock_{table}", use_container_width=True):
        st.session_state.pop("pw_unlocked_until", None)
        st.rerun()
    return export


# =====================================================================
#  STUDENTS (redesign 6 Dec): status counters, filters, table, pop-up windows
# =====================================================================
GENDERS = ["Female", "Male", "Other"]


def _email_ok(text):
    """Simple check: something@something.something"""
    import re
    return re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text.strip()) is not None


def _name(s):
    return f"{s['first_name']} {s['last_name']}"


def _field(label, value):
    return (f'<div style="margin-bottom:12px"><div style="font-size:0.7rem;color:#6B7488;font-weight:700;'
            f'letter-spacing:0.6px;text-transform:uppercase">{html.escape(label)}</div>'
            f'<div style="font-size:1rem;color:#172033">{value}</div></div>')


@st.dialog("👁️ Student overview", width="large")
def student_view_dialog(s):
    info = deletion_summary("students", s["_id"])
    parents = parents_of(s["_id"])
    status = badge("ACTIVE", "green") if s["active"] != "no" else badge("INACTIVE", "grey")
    left = (_field("Name", html.escape(_name(s))) + _field("Email", html.escape(s["email"] or "—"))
            + _field("Gender", html.escape(s["gender"] or "—"))
            + _field("Class", html.escape(s["class"])) + _field("Status", status))
    right = (_field("Username", html.escape(s["username"] or "No login yet"))
             + _field("Surveys submitted", info["submitted"]) + _field("Help requests", info["help"])
             + _field("Linked parents", html.escape(", ".join(
                 f"{p['first_name']} {p['last_name']} ({p['relation'] or 'Parent'})" for p in parents) or "None")))
    c1, c2 = st.columns(2)
    c1.markdown(left, unsafe_allow_html=True)
    c2.markdown(right, unsafe_allow_html=True)
    st.caption("🔒 Survey answers are anonymous and are never shown here.")


@st.dialog("✏️ Edit student", width="large")
def student_edit_dialog(s):
    with st.form("edit_student_dialog"):
        e1, e2 = st.columns(2)
        first = e1.text_input("First name *", value=s["first_name"])
        last = e2.text_input("Last name *", value=s["last_name"])
        email = st.text_input("Email", value=s["email"], placeholder="student@gmail.com")
        gender = e1.selectbox("Gender", GENDERS, index=GENDERS.index(s["gender"]) if s["gender"] in GENDERS else 0)
        cls = e2.selectbox("Class *", CLASSES, index=CLASSES.index(s["class"]) if s["class"] in CLASSES else 0)
        active = st.selectbox("Status", ["Active", "Inactive"], index=0 if s["active"] != "no" else 1)
        if st.form_submit_button("💾 Save changes", type="primary"):
            if email.strip() and not _email_ok(email):
                st.error("Please enter a valid email address, e.g. name@gmail.com")
                return
            try:
                update_student(s["_id"], first, last, cls, active == "Active", gender=gender, email=email.strip())
                st.session_state["people_msg"] = ("ok", f"{first} {last} was updated.")
                st.rerun()
            except NotAllowed as problem:
                st.error(str(problem))
    st.markdown("**🔑 Password** · only the Admin can change student passwords.")
    if st.button("Create a new password", key="dlg_reset_pw"):
        st.session_state["dlg_new_pw"] = reset_password("students", s["_id"])
    if st.session_state.get("dlg_new_pw"):
        st.warning(f"New password for **{_name(s)}**: `{st.session_state['dlg_new_pw']}`")
        st.caption("Write it down now. It will not be shown again. Old logins of this student have ended.")


@st.dialog("👪 Linked parents", width="large")
def student_parents_dialog(s):
    st.markdown(f"**{html.escape(_name(s))}** · Class {html.escape(s['class'])}")
    linked = parents_of(s["_id"])
    if not linked:
        st.info("No parents linked yet.")
    for p in linked:
        c1, c2 = st.columns([5, 1])
        c1.markdown(f"**{html.escape(p['first_name'] + ' ' + p['last_name'])}** "
                    f"{badge((p['relation'] or 'Parent').upper(), 'blue')}<br>"
                    f"<span style='color:#6B7488;font-size:0.85rem'>{html.escape(p['email'] or 'No email')}</span>",
                    unsafe_allow_html=True)
        if c2.button("Unlink", key=f"unlink_{p['id']}"):
            unlink_parent(p["id"], s["_id"])
            st.rerun()
    choices = [p for p in all_parents() if p["id"] not in {x["id"] for x in linked}]
    st.markdown("**Link another parent**")
    if not choices:
        st.caption("No other parents yet. Add parents in the Parents page.")
        return
    labels = [f"{p['first_name']} {p['last_name']} ({p['relation'] or 'Parent'})" for p in choices]
    c1, c2 = st.columns([4, 1])
    pick = c1.selectbox("Parent", labels, label_visibility="collapsed")
    if c2.button("🔗 Link", type="primary"):
        link_parent(choices[labels.index(pick)]["id"], s["_id"])
        st.rerun()


@st.dialog("Are you sure?")
def student_delete_dialog(s):
    info = deletion_summary("students", s["_id"])
    st.markdown(f"Delete student **{html.escape(_name(s))}**?")
    st.caption(f"Will be deleted: name, login, profile, parent links and {info['help']} help request(s). "
               f"Will be kept: the {info['submitted']} survey answer(s) as anonymous class statistics "
               "(nobody can link them to this student any more). The deletion is saved in the Archive.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True):
        st.rerun()
    if c2.button("Yes, Delete", type="primary", use_container_width=True, key="yes_delete_student"):
        try:
            delete_person("students", s["_id"])
            st.session_state["people_msg"] = ("ok", f"{_name(s)} was deleted. You can see it in the Archive.")
        except NotAllowed as problem:
            st.session_state["people_msg"] = ("error", str(problem))
        st.rerun()


@st.dialog("➕ Add student", width="large")
def add_student_dialog():
    with st.form("add_student_dialog"):
        a, b = st.columns(2)
        fn = a.text_input("First name *")
        ln = b.text_input("Last name *")
        email = st.text_input("Email", placeholder="empty = demo email")
        gender = a.selectbox("Gender", GENDERS)
        cl = b.selectbox("Class *", CLASSES)
        if st.form_submit_button("Add student", type="primary"):
            if not fn.strip() or not ln.strip():
                st.error("Please fill in the first and last name.")
                return
            if email.strip() and not _email_ok(email):
                st.error("Please enter a valid email address, e.g. name@gmail.com")
                return
            students = load_data(STUDENTS_FILE, STUDENT_COLS)
            new = pd.DataFrame([{"first_name": fn.strip(), "last_name": ln.strip(), "class": cl, "gender": gender,
                                 "email": email.strip()}])
            save_data(pd.concat([students, new], ignore_index=True), STUDENTS_FILE)
            st.session_state["people_msg"] = ("ok", f"{fn} {ln} was added. Create a login in 'Student logins'.")
            st.rerun()


def _clear_student_filters():
    for k in ("sf_search", "sf_class", "sf_gender", "sf_status"):
        st.session_state.pop(k, None)


def students_section():
    students = load_data(STUDENTS_FILE, STUDENT_COLS)
    t1, t2 = st.columns([4, 1])
    with t1:
        page_title("Students Management", "🎓")
    if t2.button("➕ Add Student", type="primary", use_container_width=True):
        add_student_dialog()
    if st.session_state.get("people_msg"):
        kind, text = st.session_state.pop("people_msg")
        (st.success if kind == "ok" else st.error)(text)
    st.session_state.pop("dlg_new_pw", None)  # a shown password disappears when the window is closed

    active_n = int((students["active"] != "no").sum())
    status_tabs([("All", len(students), "navy"), ("Active", active_n, "green"),
                 ("Inactive", len(students) - active_n, "grey")])

    # ---- Filters ----
    with st.container(border=True):
        st.markdown("**▽ Filters**")
        f1, f2, f3, f4, f5 = st.columns([3, 2, 2, 2, 1])
        search = f1.text_input("Search", placeholder="Search students…", key="sf_search")
        cls = f2.selectbox("Class", ["All Classes"] + CLASSES, key="sf_class")
        gen = f3.selectbox("Gender", ["All Genders"] + GENDERS, key="sf_gender")
        status = f4.selectbox("Status", ["All", "Active", "Inactive"], key="sf_status")
        f5.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        f5.button("✕ Clear", on_click=_clear_student_filters, use_container_width=True)

    view = students.copy()
    if search:
        view = view[(view["first_name"] + " " + view["last_name"] + " " + view["email"])
                    .str.contains(search, case=False, regex=False)]
    if cls != "All Classes":
        view = view[view["class"] == cls]
    if gen != "All Genders":
        view = view[view["gender"] == gen]
    if status != "All":
        view = view[(view["active"] != "no") == (status == "Active")]

    links = parent_link_counts()
    export = pd.DataFrame({
        "Student": view["first_name"] + " " + view["last_name"], "Gender": view["gender"], "Email": view["email"],
        "Class": view["class"], "Status": view["active"].map(lambda a: "Inactive" if a == "no" else "Active"),
        "Parents linked": [links.get(str(i), 0) for i in view["_id"]],
        "Username": view["username"],
    })
    export = password_bar("students", export, view["_id"])
    export_buttons(export, "Students", "students")
    page = paginate(view, "students")

    # ---- Table ----
    widths = [2.6, 1.1, 2.4, 0.9, 1.2, 1.2, 2.6]
    with st.container(key="vm_thead_students"):
        for col, title in zip(st.columns(widths),
                              ["Student", "Gender", "Email", "Class", "Status", "Parents", "Actions"]):
            col.markdown(f"**{title.upper()}**")
    if page.empty:
        st.info("No students match these filters.")
    for _, s in page.iterrows():
        with st.container(key=f"vm_row_s{s['_id']}"):
            c = st.columns(widths, vertical_alignment="center")
            initial = html.escape((s["first_name"] or "?")[0].upper())
            c[0].markdown(f'<span class="vm-avatar-sm">{initial}</span> <b>{html.escape(_name(s))}</b>',
                          unsafe_allow_html=True)
            c[1].write(s["gender"] or "—")
            c[2].markdown(f"<span style='font-size:0.85rem;word-break:break-all'>{html.escape(s['email']) or '—'}</span>",
                          unsafe_allow_html=True)
            c[3].write(s["class"])
            c[4].markdown(badge("ACTIVE", "green") if s["active"] != "no" else badge("INACTIVE", "grey"),
                          unsafe_allow_html=True)
            c[5].markdown(badge(f"{links.get(str(s['_id']), 0)} linked", "blue"), unsafe_allow_html=True)
            a1, a2, a3, a4 = c[6].columns(4)
            if a1.button("👁️", key=f"view_{s['_id']}", help="Overview"):
                student_view_dialog(s)
            if a2.button("✏️", key=f"edit_{s['_id']}", help="Edit"):
                student_edit_dialog(s)
            if a3.button("👪", key=f"par_{s['_id']}", help="Linked parents"):
                student_parents_dialog(s)
            if a4.button("🗑️", key=f"delst_{s['_id']}", help="Delete"):
                student_delete_dialog(s)

    st.divider()
    with st.expander("🔑 Student logins"):
        login_tools(students, STUDENTS_FILE, STUDENT_COLS, "students", "students")


# =====================================================================
#  PARENTS (redesign 6 Dec). Only the Admin creates parents and links children.
# =====================================================================
def _relation_input(prefix, current=""):
    """Relation dropdown; 'Other' lets the Admin type anything (e.g. Aunt)."""
    known = current if current in RELATIONS else ("Other" if current else "Father")
    rel = st.selectbox("Relation", RELATIONS, index=RELATIONS.index(known), key=f"{prefix}_rel")
    if rel == "Other":
        other = st.text_input("Write the relation", value="" if current in RELATIONS else current,
                              placeholder="e.g. Aunt, Uncle, Older sibling", key=f"{prefix}_rel_other")
        return other.strip() or "Other"
    return rel


@st.dialog("➕ Add parent", width="large")
def add_parent_dialog():
    a, b = st.columns(2)
    fn = a.text_input("First name *", key="ap_fn")
    ln = b.text_input("Last name *", key="ap_ln")
    with a:
        rel = _relation_input("ap")
    email = b.text_input("Email", placeholder="empty = demo email", key="ap_email")
    status = b.selectbox("Status", ["Active", "Inactive"], key="ap_status")
    st.caption("No phone numbers are stored. The parent gets a login in 'Parent logins'.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key="ap_cancel"):
        st.rerun()
    if c2.button("Add", type="primary", use_container_width=True, key="ap_add"):
        if email.strip() and not _email_ok(email):
            st.error("Please enter a valid email address, e.g. name@gmail.com")
            return
        try:
            save_parent(fn, ln, rel, email, status == "Active")
            st.session_state["people_msg"] = ("ok", f"{fn} {ln} was added. Link the children with 🧒.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("✏️ Edit parent", width="large")
def edit_parent_dialog(p):
    a, b = st.columns(2)
    fn = a.text_input("First name *", value=p["first_name"], key="ep_fn")
    ln = b.text_input("Last name *", value=p["last_name"], key="ep_ln")
    with a:
        rel = _relation_input("ep", p["relation"])
    email = b.text_input("Email", value=p["email"], key="ep_email")
    status = b.selectbox("Status", ["Active", "Inactive"], index=0 if p["active"] != "no" else 1, key="ep_status")
    if st.button("💾 Save changes", type="primary", key="ep_save"):
        if email.strip() and not _email_ok(email):
            st.error("Please enter a valid email address, e.g. name@gmail.com")
            return
        try:
            save_parent(fn, ln, rel, email, status == "Active", parent_id=p["_id"])
            st.session_state["people_msg"] = ("ok", f"{fn} {ln} was updated.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))
    st.markdown("**🔑 Password** · only the Admin can change parent passwords.")
    if st.button("Create a new password", key="ep_reset"):
        st.session_state["dlg_parent_pw"] = reset_parent_password(p["_id"])
    if st.session_state.get("dlg_parent_pw"):
        user, pw = st.session_state["dlg_parent_pw"]
        st.warning(f"Username: `{user}` · New password: `{pw}`")
        st.caption("Write it down now. It will not be shown again. Old logins of this parent have ended.")


@st.dialog("👁️ Parent overview", width="large")
def view_parent_dialog(p):
    kids = children_of(p["_id"])
    status = badge("ACTIVE", "green") if p["active"] != "no" else badge("INACTIVE", "grey")
    c1, c2 = st.columns(2)
    c1.markdown(_field("Name", html.escape(f"{p['first_name']} {p['last_name']}"))
                + _field("Relation", badge((p["relation"] or "Parent").upper(), "blue"))
                + _field("Email", html.escape(p["email"] or "—")), unsafe_allow_html=True)
    c2.markdown(_field("Username", html.escape(p["username"] or "No login yet")) + _field("Status", status)
                + _field("Children", html.escape(", ".join(f"{k['first_name']} {k['last_name']} ({k['class']})"
                                                           for k in kids) or "None linked")),
                unsafe_allow_html=True)
    st.caption("🔒 Parents never see survey answers. They only see participation and grouped class results.")


@st.dialog("🧒 Linked children", width="large")
def parent_children_dialog(p):
    st.markdown(f"**{html.escape(p['first_name'] + ' ' + p['last_name'])}** "
                f"{badge((p['relation'] or 'Parent').upper(), 'blue')}", unsafe_allow_html=True)
    kids = children_of(p["_id"])
    if not kids:
        st.info("No children linked yet.")
    for k in kids:
        c1, c2 = st.columns([5, 1])
        c1.markdown(f'<span class="vm-avatar-sm">{html.escape(k["first_name"][:1].upper())}</span> '
                    f'<b>{html.escape(k["first_name"] + " " + k["last_name"])}</b> · Class {html.escape(k["class"])}',
                    unsafe_allow_html=True)
        if c2.button("Unlink", key=f"unlink_child_{k['id']}"):
            unlink_parent(p["_id"], k["id"])
            st.rerun()
    students = load_data(STUDENTS_FILE, STUDENT_COLS)
    linked = {str(k["id"]) for k in kids}
    choices = students[~students["_id"].isin(linked)]
    st.markdown("**Link another child**")
    if choices.empty:
        st.caption("All students are already linked.")
        return
    labels = (choices["first_name"] + " " + choices["last_name"] + " (" + choices["class"] + ")").tolist()
    c1, c2 = st.columns([4, 1])
    pick = c1.selectbox("Student", labels, label_visibility="collapsed", key="link_child_pick")
    if c2.button("🔗 Link", type="primary", key="link_child_btn"):
        link_parent(p["_id"], choices.iloc[labels.index(pick)]["_id"])
        st.rerun()


@st.dialog("Are you sure?")
def delete_parent_dialog(p):
    name = f"{p['first_name']} {p['last_name']}"
    st.markdown(f'Delete parent **"{html.escape(name)}"**?')
    st.caption("The parent account and its links are removed. The children's accounts and data are not touched. "
               "The deletion is saved in the Archive.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key="dp_cancel"):
        st.rerun()
    if c2.button("Yes, Delete", type="primary", use_container_width=True, key="dp_yes"):
        try:
            delete_parent(p["_id"])
            st.session_state["people_msg"] = ("ok", f"{name} was deleted. You can see it in the Archive.")
        except NotAllowed as problem:
            st.session_state["people_msg"] = ("error", str(problem))
        st.rerun()


def _clear_parent_filters():
    for k in ("pf_search", "pf_rel", "pf_status"):
        st.session_state.pop(k, None)


def parents_section():
    parents = load_parents()
    t1, t2 = st.columns([4, 1])
    with t1:
        page_title("Parents Management", "👪")
    if t2.button("➕ Add Parent", type="primary", use_container_width=True):
        add_parent_dialog()
    st.caption("Parents are created only by the Admin. A parent can follow their linked children's "
               "participation, but never sees any survey answer.")
    if st.session_state.get("people_msg"):
        kind, text = st.session_state.pop("people_msg")
        (st.success if kind == "ok" else st.error)(text)
    st.session_state.pop("dlg_parent_pw", None)

    active_n = int((parents["active"] != "no").sum()) if len(parents) else 0
    status_tabs([("All", len(parents), "navy"), ("Active", active_n, "green"),
                 ("Inactive", len(parents) - active_n, "grey")])

    with st.container(border=True):
        st.markdown("**▽ Filters**")
        f1, f2, f3, f4 = st.columns([3, 2, 2, 1])
        search = f1.text_input("Search", placeholder="Search parents…", key="pf_search")
        rel = f2.selectbox("Relation", ["All Relations"] + RELATIONS, key="pf_rel")
        status = f3.selectbox("Status", ["All", "Active", "Inactive"], key="pf_status")
        f4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        f4.button("✕ Clear", on_click=_clear_parent_filters, use_container_width=True, key="pf_clear")

    view = parents.copy()
    if len(view):
        if search:
            view = view[(view["first_name"] + " " + view["last_name"] + " " + view["email"])
                        .str.contains(search, case=False, regex=False)]
        if rel == "Other":
            view = view[~view["relation"].isin(RELATIONS[:-1])]
        elif rel != "All Relations":
            view = view[view["relation"] == rel]
        if status != "All":
            view = view[(view["active"] != "no") == (status == "Active")]

    export = pd.DataFrame({
        "Parent": view["first_name"] + " " + view["last_name"] if len(view) else [],
        "Relation": view["relation"] if len(view) else [], "Email": view["email"] if len(view) else [],
        "Children": view["children"] if len(view) else [],
        "Status": view["active"].map(lambda a: "Inactive" if a == "no" else "Active") if len(view) else [],
        "Username": view["username"] if len(view) else [],
    })
    export = password_bar("parents", export, view["_id"] if len(view) else [])
    export_buttons(export, "Parents", "parents")
    page = paginate(view, "parents")

    widths = [2.6, 1.3, 2.4, 1.2, 1.2, 2.6]
    with st.container(key="vm_thead_parents"):
        for col, title in zip(st.columns(widths), ["Parent", "Relation", "Email", "Children", "Status", "Actions"]):
            col.markdown(f"**{title.upper()}**")
    if page.empty:
        st.info("No parents yet. Use ➕ Add Parent." if parents.empty else "No parents match these filters.")
    for _, p in page.iterrows():
        with st.container(key=f"vm_row_p{p['_id']}"):
            c = st.columns(widths, vertical_alignment="center")
            c[0].markdown(f'<span class="vm-avatar-sm">{html.escape(p["first_name"][:1].upper())}</span> '
                          f'<b>{html.escape(p["first_name"] + " " + p["last_name"])}</b>', unsafe_allow_html=True)
            c[1].markdown(badge((p["relation"] or "Parent").upper(), "blue"), unsafe_allow_html=True)
            c[2].markdown(f"<span style='font-size:0.85rem;word-break:break-all'>{html.escape(p['email']) or '—'}</span>",
                          unsafe_allow_html=True)
            c[3].markdown(badge(f"{p['children']} linked", "purple"), unsafe_allow_html=True)
            c[4].markdown(badge("ACTIVE", "green") if p["active"] != "no" else badge("INACTIVE", "grey"),
                          unsafe_allow_html=True)
            a1, a2, a3, a4 = c[5].columns(4)
            if a1.button("👁️", key=f"pview_{p['_id']}", help="Overview"):
                view_parent_dialog(p)
            if a2.button("✏️", key=f"pedit_{p['_id']}", help="Edit"):
                edit_parent_dialog(p)
            if a3.button("🧒", key=f"pkids_{p['_id']}", help="Linked children"):
                parent_children_dialog(p)
            if a4.button("🗑️", key=f"pdel_{p['_id']}", help="Delete"):
                delete_parent_dialog(p)

    st.divider()
    with st.expander("🔑 Parent logins"):
        missing = int((parents["username"] == "").sum()) if len(parents) else 0
        c1, c2 = st.columns(2)
        with c1:
            if missing == 0:
                st.success("All parents have a login.")
            else:
                st.info(f"{missing} parent(s) do not have a login yet.")
                if st.button("Create missing logins", key="create_parent_logins"):
                    st.session_state["logins_parents"] = parent_logins()
                    st.rerun()
        with c2:
            sure = st.checkbox("I understand: all old parent passwords will stop working", key="sure_parents")
            if st.button("🔄 Reset all parent logins", disabled=not sure, key="reset_parent_logins"):
                st.session_state["logins_parents"] = parent_logins(reset=True)
                st.rerun()
        new = st.session_state.get("logins_parents")
        if new is not None and len(new):
            st.warning(f"🔑 {len(new)} new logins. Download the list now. Passwords cannot be shown again.")
            st.download_button("⬇️ Download login list (CSV)", new.to_csv(index=False).encode("utf-8-sig"),
                               file_name="visionmapp_parent_logins.csv", mime="text/csv", key="dl_parents")
            st.dataframe(new, hide_index=True)
            if st.button("✅ I saved the list", key="saved_parents"):
                st.session_state.pop("logins_parents", None)
                st.rerun()

    with st.expander("🎯 Support plans visible to parents"):
        st.caption("Teachers write action plans after reading the feedback. Only the plans you switch on are "
                   "shown to the parents of that class. Teacher-only notes and AI analysis are never shown.")
        plans = all_action_plans()
        if not plans:
            st.info("No action plans yet.")
        for p in plans:
            c1, c2 = st.columns([5, 1.4], vertical_alignment="center")
            c1.markdown(f"**{html.escape(p['title'])}** · {html.escape(p['cls'])} · {html.escape(p['teacher'])} · "
                        f"{p['created_at'][:10]}<br><span style='color:#4A5468'>{html.escape(p['text'])}</span>",
                        unsafe_allow_html=True)
            vis = c2.toggle("Visible to parents", value=bool(p["visible_to_parents"]), key=f"planvis_{p['id']}")
            if vis != bool(p["visible_to_parents"]):
                set_plan_visible(p["id"], vis)
                st.rerun()


# =====================================================================
#  CLASSES (redesign 6 Dec): academic year, class teacher, status
# =====================================================================
LEVELS = ["1", "2", "3", "4"]  # the school has classes 1A to 4B
CLASS_SECTIONS = ["A", "B"]  # sections of a class level (1A, 1B ...)


def _class_form(prefix, c=None):
    """The fields used by both Add Class and Edit Class. Returns the chosen values."""
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    teachers = teachers[teachers["active"] != "no"]
    names = ["— No class teacher —"] + (teachers["first_name"] + " " + teachers["last_name"]).tolist()
    ids = [""] + teachers["_id"].tolist()
    level_now = c["name"][:-1] if c is not None else "1"
    a, b = st.columns(2)
    level = a.selectbox("Class level *", LEVELS, index=LEVELS.index(level_now) if level_now in LEVELS else 0,
                        key=f"{prefix}_level")
    section = b.selectbox("Section *", CLASS_SECTIONS,
                          index=CLASS_SECTIONS.index(c["section"]) if c is not None and c["section"] in CLASS_SECTIONS else 0,
                          key=f"{prefix}_section")
    st.caption("Class + Section must be unique, for example 3A.")
    year = a.text_input("Academic year *", value=c["academic_year"] if c is not None else ACADEMIC_YEAR,
                        placeholder="2026/2027", key=f"{prefix}_year",
                        help="You can also type only 2026 or 2026/ - the next year is added automatically.")
    cur = ids.index(c["class_teacher_id"]) if c is not None and c["class_teacher_id"] in ids else 0
    teacher = b.selectbox("Class teacher", names, index=cur, key=f"{prefix}_teacher")
    status = a.selectbox("Status", ["active", "inactive"],
                         index=0 if c is None or c["status"] != "inactive" else 1, key=f"{prefix}_status")
    return level, section, year, ids[names.index(teacher)], status


@st.dialog("🏫 Add class", width="large")
def add_class_dialog():
    level, section, year, teacher_id, status = _class_form("ac")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key="ac_cancel"):
        st.rerun()
    if c2.button("Add Class", type="primary", use_container_width=True, key="ac_add"):
        try:
            save_class(level, section, year, teacher_id, status)
            st.session_state["people_msg"] = ("ok", f"Class {level}{section} was added. "
                                                    "Assign teachers with ⚙️ Manage on the Teachers page.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("✏️ Edit class", width="large")
def edit_class_dialog(c):
    level, section, year, teacher_id, status = _class_form("ec", c)
    if st.button("💾 Save changes", type="primary", key="ec_save"):
        try:
            save_class(level, section, year, teacher_id, status, class_id=c["_id"])
            st.session_state["people_msg"] = ("ok", f"Class {level}{section} was updated.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("🎓 Students of the class", width="large")
def class_students_dialog(c):
    students = load_data(STUDENTS_FILE, STUDENT_COLS)
    mine = students[students["class"] == c["name"]]
    st.markdown(f"**Class {html.escape(c['name'])}** · {html.escape(c['academic_year'])} · "
                f"{len(mine)} student(s)")
    if mine.empty:
        st.info("No students in this class yet.")
    for _, s in mine.iterrows():
        status = badge("ACTIVE", "green") if s["active"] != "no" else badge("INACTIVE", "grey")
        st.markdown(f'<span class="vm-avatar-sm">{html.escape(s["first_name"][:1].upper())}</span> '
                    f'<b>{html.escape(s["first_name"] + " " + s["last_name"])}</b> · '
                    f'{html.escape(s["gender"] or "—")} {status}', unsafe_allow_html=True)


@st.dialog("Are you sure?")
def delete_class_dialog(c):
    st.markdown(f'Delete class **"{html.escape(c["name"])}"**?')
    st.caption("Only empty classes (no students and no surveys) can be deleted.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key="dc_cancel"):
        st.rerun()
    if c2.button("Yes, Delete", type="primary", use_container_width=True, key="dc_yes"):
        try:
            delete_class(c["_id"])
            st.session_state["people_msg"] = ("ok", f"Class {c['name']} was deleted.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def classes_section():
    classes = load_classes()
    t1, t2 = st.columns([4, 1])
    with t1:
        page_title("Classes", "🏫")
    if t2.button("➕ Add Class", type="primary", use_container_width=True):
        add_class_dialog()
    if st.session_state.get("people_msg"):
        kind, text = st.session_state.pop("people_msg")
        (st.success if kind == "ok" else st.error)(text)

    active_n = int((classes["status"] != "inactive").sum())
    stat_cards([
        (len(classes), "Classes", "navy", "🏫"),
        (active_n, "Active classes", "green", "✅"),
        (int(classes["students"].astype(int).sum()), "Students in classes", "blue", "🎓"),
        (int((classes["class_teacher"] != "").sum()), "Class teachers", "orange", "✔"),
    ])
    years = sorted(classes["academic_year"].unique())
    f1, f2, _ = st.columns([2, 2, 4])
    year = f1.selectbox("Academic year", ["All years"] + years, key="cf_year")
    status = f2.selectbox("Status", ["All", "Active", "Inactive"], key="cf_status")
    view = classes.copy()
    if year != "All years":
        view = view[view["academic_year"] == year]
    if status != "All":
        view = view[(view["status"] != "inactive") == (status == "Active")]

    export = pd.DataFrame({
        "Class": "Class " + view["name"], "Academic year": view["academic_year"], "Students": view["students"],
        "Class teacher": view["class_teacher"].replace("", "—"), "Teachers": view["teachers"],
        "Status": view["status"].str.capitalize(),
    })
    export_buttons(export, "Classes", "classes")
    page = paginate(view, "classes")

    widths = [1.6, 1.6, 1.4, 2.2, 1.2, 1.2, 2]
    with st.container(key="vm_thead_classes"):
        for col, title in zip(st.columns(widths), ["Class", "Academic year", "Students", "Class teacher",
                                                   "Teachers", "Status", "Actions"]):
            col.markdown(f"**{title.upper()}**")
    if page.empty:
        st.info("No classes match these filters.")
    for _, c in page.iterrows():
        with st.container(key=f"vm_row_c{c['_id']}"):
            r = st.columns(widths, vertical_alignment="center")
            r[0].markdown(f"**Class {html.escape(c['name'])}**")
            r[1].markdown(badge(c["academic_year"] or "—", "blue"), unsafe_allow_html=True)
            r[2].write(f"{c['active_students']} / {c['students']}")
            r[3].markdown(f"✅ {html.escape(c['class_teacher'])}" if c["class_teacher"] else "—")
            r[4].markdown(badge(c["teachers"], "purple"), unsafe_allow_html=True)
            r[5].markdown(badge("ACTIVE", "green") if c["status"] != "inactive" else badge("INACTIVE", "grey"),
                          unsafe_allow_html=True)
            a1, a2, a3 = r[6].columns(3)
            if a1.button("🎓", key=f"cst_{c['_id']}", help="Students"):
                class_students_dialog(c)
            if a2.button("✏️", key=f"ced_{c['_id']}", help="Edit"):
                edit_class_dialog(c)
            if a3.button("🗑️", key=f"cdel_{c['_id']}", help="Delete"):
                delete_class_dialog(c)
    st.caption("Students = active / all. A class with students or survey results cannot be deleted; "
               "set it to Inactive instead.")


# =====================================================================
#  NOTIFICATIONS (Admin): password requests, help requests, survey activity
# =====================================================================
@st.dialog("✉️ Send a message", width="large")
def message_dialog(role, person_id, name, title=""):
    st.markdown(f"To: **{html.escape(name)}** ({role})")
    t = st.text_input("Title *", value=title, key="msg_title")
    body = st.text_area("Message *", max_chars=1000, key="msg_body",
                        placeholder="e.g. Your teacher will help you with fractions on Monday in the library.")
    st.caption("The message appears in their Notifications. It never contains survey answers.")
    if st.button("Send", type="primary", key="msg_send"):
        try:
            send_message(role, person_id, t, body)
            st.session_state["notif_msg"] = f"Message sent to {name}."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def notification_count():
    helps = load_data(HELP_FILE, HELP_COLS)
    return len(open_password_requests()) + int((helps["status"] == "open").sum())


def notifications_section():
    page_title("Notifications", "🔔")
    if st.session_state.get("notif_msg"):
        st.success(st.session_state.pop("notif_msg"))
    pw_requests = open_password_requests()
    helps = load_data(HELP_FILE, HELP_COLS)
    open_helps = helps[helps["status"] == "open"]
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    soon_s = (datetime.now() + timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    live = surveys[(surveys["status"] == "published") & ((surveys["deadline"] == "") | (surveys["deadline"] >= now_s))]
    closing = live[(live["deadline"] != "") & (live["deadline"] <= soon_s)]
    drafts = surveys[surveys["status"] == "draft"]
    stat_cards([
        (len(pw_requests), "Password requests", "orange", "🔑"),
        (len(open_helps), "Help requests", "red", "🆘"),
        (len(live), "Active surveys", "blue", "📝"),
        (len(closing), "Closing in 24 h", "purple", "⏰"),
    ])

    # ---- 1. Forgot password ----
    st.markdown("#### 🔑 Password requests")
    if not pw_requests:
        st.success("No password requests.")
    for r in pw_requests:
        with st.container(key=f"vm_row_pw{r['id']}"):
            c = st.columns([3, 1.4, 2, 2.6], vertical_alignment="center")
            c[0].markdown(f"**{html.escape(r['name'])}** · @{html.escape(r['username'])}")
            c[1].markdown(badge(r["role"].upper(), "blue"), unsafe_allow_html=True)
            c[2].caption(f"Asked {r['created_at'][:16]}")
            b1, b2 = c[3].columns(2)
            if b1.button("🔑 New password", key=f"pwnew_{r['id']}"):
                st.session_state["answered_pw"] = answer_password_request(r["id"])
                st.rerun()
            if b2.button("Dismiss", key=f"pwdis_{r['id']}"):
                dismiss_password_request(r["id"])
                st.rerun()
    if st.session_state.get("answered_pw"):
        name, user, pw = st.session_state["answered_pw"]
        st.warning(f"New login for **{html.escape(name)}** · Username: `{user}` · Password: `{pw}`")
        st.caption("Give it to the person. It is also kept in the password safe (🔑 Show usernames & passwords).")
        if st.button("✅ Done", key="answered_pw_done"):
            st.session_state.pop("answered_pw", None)
            st.rerun()

    # ---- 2. Help requests ----
    st.markdown("#### 🆘 Help requests")
    st.caption("These students asked for extra help. Their survey answers are never shown.")
    if open_helps.empty:
        st.success("No open help requests.")
    for i, h in open_helps.iterrows():
        with st.container(key=f"vm_row_help{h['_id']}"):
            c = st.columns([3, 1.6, 1.6, 2.6], vertical_alignment="center")
            c[0].markdown(f"**{html.escape(h['student'])}**")
            c[1].markdown(badge(h["subject"] or "—", "purple"), unsafe_allow_html=True)
            c[2].caption(f"Asked {h['date']}")
            b1, b2 = c[3].columns(2)
            sid = student_id_by_label(h["student"])
            if b1.button("✉️ Message", key=f"hmsg_{h['_id']}", disabled=sid is None):
                message_dialog("student", sid, h["student"], f"About your help request ({h['subject']})")
            if b2.button("✅ Handled", key=f"hdone_{h['_id']}"):
                helps.at[i, "status"] = "handled"
                save_data(helps, HELP_FILE)
                st.rerun()

    # ---- 3. Survey activity ----
    st.markdown("#### 📝 Survey activity")
    if live.empty and drafts.empty:
        st.info("No active or draft surveys.")
    done = completions_by_survey_class()
    sizes = class_sizes()
    for _, s in live.iterrows():
        cls = [c for c in str(s["classes"]).split(",") if c]
        expected = sum(sizes.get(c, 0) for c in cls)
        answered = sum(done.get((s["survey_id"], c), 0) for c in cls)
        pct = round(answered / expected * 100) if expected else 0
        warn = " ⏰ **closes within 24 hours**" if s["deadline"] and s["deadline"] <= soon_s else ""
        st.markdown(f"**{html.escape(s['title'])}** · {html.escape(s['subject'])} · "
                    f"{answered}/{expected} students answered ({pct}%){warn}")
        st.progress(min(pct, 100) / 100)
    if len(drafts):
        st.caption(f"📝 {len(drafts)} draft survey(s) are not published yet (Surveys page).")

    # ---- 4. Sent messages ----
    with st.expander("📨 Sent messages"):
        sent = sent_messages()
        if not sent:
            st.info("No messages sent yet.")
        for m in sent:
            seen = "✅ read" if m["is_read"] else "🔵 not read yet"
            st.markdown(f"**{html.escape(m['title'])}** → {html.escape(m['to_name'])} · "
                        f"{m['created_at'][:16]} · {seen}")


@st.dialog("➕ Create a new survey", width="large")
def add_survey_dialog():
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    if teachers.empty:
        st.info("Please add teachers first (Teachers tab).")
    else:
        with st.form("add_survey", clear_on_submit=True):
            a, b = st.columns(2)
            title = a.text_input("Survey title")
            subj = b.selectbox("Subject", SUBJECTS)
            topic = a.text_input("Lesson topic")
            deadline_day = b.date_input("Deadline (closes at 23:59)",
                                        value=datetime.now().date() + timedelta(days=3))
            chosen_classes = st.multiselect("Send to classes", CLASSES, default=CLASSES)
            active_t = teachers[teachers["active"] != "no"]
            t_labels = (active_t["first_name"] + " " + active_t["last_name"] + " (" + active_t["subject"] + ")").tolist()
            teacher_pick = st.selectbox("Teacher", t_labels)
            picked = st.multiselect(
                "Questions (max 10)",
                options=list(QUESTION_BANK.keys()),
                default=DEFAULT_QUESTIONS,
                format_func=lambda k: QUESTION_BANK[k]["text"],
            )
            ok = st.form_submit_button("Create survey")

        if ok:
            # rule 84: every survey has the standard understanding question, as question 1
            picked = ["understood"] + [k for k in picked if k != "understood"]
            match = active_t.iloc[[t_labels.index(teacher_pick)]] if teacher_pick in t_labels else active_t.iloc[0:0]
            if not title or not topic:
                st.warning("Please fill in all fields.")
            elif not picked:
                st.warning("Please choose at least one question.")
            elif len(picked) > 10:
                st.warning("A survey can have at most 10 questions.")
            elif not chosen_classes:
                st.warning("Please choose at least one class.")
            elif deadline_day < datetime.now().date():
                st.warning("The deadline cannot be in the past.")
            elif match.empty:
                st.warning("Please choose a teacher.")
            elif match.iloc[0]["subject"] != subj:
                st.warning(f"{teacher_pick} does not teach {subj}. Choose a {subj} teacher.")
            else:
                teacher_name = match.iloc[0]["first_name"] + " " + match.iloc[0]["last_name"]
                old = load_data(SURVEYS_FILE, SURVEY_COLS)
                new = pd.DataFrame([{
                    "survey_id": datetime.now().strftime("%Y%m%d%H%M%S"),
                    "title": title, "subject": subj, "teacher": teacher_name,
                    "topic": topic,
                    "classes": ",".join(chosen_classes),
                    "questions": ",".join(picked),
                    "status": "draft",
                    "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    "deadline": f"{deadline_day} 23:59",
                }])
                save_data(pd.concat([old, new], ignore_index=True), SURVEYS_FILE)
                st.session_state["survey_msg"] = ("ok", f"Draft “{title}” created. Check it below and publish it when ready.")
                st.rerun()



def surveys_section():
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    counts = survey_response_counts()
    insights = latest_insights()
    surveys["state"] = [survey_state(r, now_s) for _, r in surveys.iterrows()] if len(surveys) else []
    n = surveys["state"].value_counts().to_dict() if len(surveys) else {}

    t1, t2 = st.columns([2, 1], vertical_alignment="center")
    with t1:
        page_title("Surveys", "📝")
    if t2.button("➕ Create Survey", type="primary", use_container_width=True, key="new_survey"):
        add_survey_dialog()
    if st.session_state.get("survey_msg"):
        kind, text = st.session_state.pop("survey_msg")
        (st.success if kind == "ok" else st.error)(text)

    stat_cards([
        (n.get("draft", 0), "DRAFTS", "grey", "📝", "not sent yet"),
        (n.get("open", 0), "OPEN", "green", "✅", "students can answer"),
        (n.get("closed", 0), "CLOSED", "navy", "🔒", "results are final"),
        (sum(counts.get(i, 0) for i in surveys["survey_id"]) if len(surveys) else 0, "RESPONSES", "purple", "💬",
         "in all surveys"),
    ])

    with st.container(border=True):
        a1, a2 = st.columns([3, 2])
        a1.markdown("**🤖 AI assistant**  \nWrites strengths, difficulties, likely causes and suggestions for each "
                    "survey. It never invents numbers. When it is off, everything else keeps working.")
        on = a2.toggle("AI is on" if ai_switched_on() else "AI is off", value=ai_switched_on(), key="ai_toggle")
        if on != ai_switched_on():
            set_setting("ai_enabled", "1" if on else "0")
            st.rerun()

    names = ["All", "Draft", "Open", "Closed", "Archived"]
    choice = st.segmented_control(
        "Show", names, key="survey_filter", default="All", label_visibility="collapsed",
        format_func=lambda x: f"{x} ({len(surveys) - n.get('archived', 0) if x == 'All' else n.get(x.lower(), 0)})")
    choice = choice or "All"
    view = surveys[surveys["state"] != "archived"] if choice == "All" else surveys[surveys["state"] == choice.lower()]
    st.caption("The question \"Did you understand today's lesson?\" is always question 1. "
               "Archived surveys are kept with all their answers.")
    if view.empty:
        st.info(f"No {choice.lower()} surveys." if choice != "All" else "No surveys yet. Click ➕ Create Survey.")
    for _, row in view.iloc[::-1].iterrows():
        survey_card(row, survey_state(row, now_s), counts.get(row["survey_id"], 0),
                    insights.get(row["survey_id"]))


def reports_section():
    page_title("Reports", "📊")
    st.caption("School-wide results for each subject, and the teacher reports. For class comparison, trends and "
               "participation, open Analytics.")
    show_reports()
    st.divider()
    teacher_reports()


def history_section():
    history_tab()


# ---------------- Admin menu (left sidebar) ----------------
MENU = {
    "OVERVIEW": ["Dashboard", "Analytics", "Reports"],
    "RECORDS": ["Students", "Parents", "Teachers", "Classes", "Surveys"],
    "SYSTEM": ["Notifications", "Archive"],
}
ICONS = {"Dashboard": "📊", "Analytics": "📈", "Reports": "📑", "Students": "🎓", "Parents": "👪", "Classes": "🏫", "Notifications": "🔔", "Teachers": "👩‍🏫",
         "Surveys": "📝", "Archive": "🗂️"}
SECTIONS = {
    "Dashboard": dashboard_section, "Analytics": analytics_section, "Reports": reports_section, "Students": students_section,
    "Parents": parents_section, "Classes": classes_section, "Notifications": notifications_section,
    "Teachers": teachers_section, "Surveys": surveys_section, "Archive": history_section,
}


def admin_menu():
    """Draws the menu in the sidebar and returns the chosen page."""
    current = st.session_state.get("admin_page", "Dashboard")
    for group, pages in MENU.items():
        menu_title(group)
        for page in pages:
            label = f"{ICONS[page]}  {page}"
            if page == "Notifications":
                n = notification_count()
                label += f"  ({n})" if n else ""
            if st.sidebar.button(label, key=f"menu_{page}", use_container_width=True,
                                 type="primary" if page == current else "secondary"):
                st.session_state["admin_page"] = page
                st.rerun()
    return current
