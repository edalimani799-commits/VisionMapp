import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
import html
import plotly.graph_objects as go
from utils.database import get_conn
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
)
from utils.exports import export_buttons, paginate
from utils.ai import AIUnavailable, ai_ready, generate_insight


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
    st.markdown("**🤖 AI insight**")
    if insight:
        st.markdown(insight["text"])
        st.caption(f"Created {insight['created_at']} · {insight['model']} · Numbers are calculated by the app; "
                   "the AI only explains them and can make mistakes.")
    elif answered < 5:
        st.caption("🔒 An AI analysis needs at least 5 responses (this protects student privacy).")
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
    table = view[[k for k in q_keys if k in view.columns]].sample(frac=1, random_state=7)
    table.columns = [f"{n}. {QUESTION_BANK[k]['text']}" for n, k in enumerate(table.columns, start=1)]
    st.dataframe(table.replace("", "–"), hide_index=True)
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
            if answered >= 5 and st.checkbox("👁️ Show anonymous answers", key=f"anon_{sid}"):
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
        "Turkish": ("#D3F3E8", "#127A5B"), "Math": ("#E9E1FB", "#5B3BB0"),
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
        st.markdown("**Use generic demo names** (Student 1 Demo, Teacher 1 Demo …)")
        st.caption("Renames every student and teacher, gives everyone a new login (student1, teacher1 …) "
                   "and keeps all survey answers. Old passwords stop working.")
        sure2 = st.checkbox("I understand, everyone gets a new password", key="names_sure")
        if st.button("Rename to generic demo names", disabled=not sure2):
            st.session_state["logins_generic"] = use_generic_demo_names()
            st.rerun()
        new = st.session_state.get("logins_generic")
        if new is not None and len(new):
            st.warning(f"🔑 {len(new)} new logins. Download the list now. It cannot be shown again.")
            st.download_button("⬇️ Download login list (CSV)", new.to_csv(index=False).encode("utf-8-sig"),
                               file_name="visionmapp_demo_logins.csv", mime="text/csv", key="dl_generic")
            if st.button("✅ I saved the list", key="saved_generic"):
                st.session_state.pop("logins_generic", None)
                st.rerun()


def teachers_section():
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    st.markdown("**Manage teachers**")
    if st.session_state.get("people_msg"):
        kind, text = st.session_state.pop("people_msg")
        (st.success if kind == "ok" else st.error)(text)
    if teachers.empty:
        st.info("No teachers registered yet.")
    else:
        labels = (teachers["first_name"] + " " + teachers["last_name"] +
                  " (" + teachers["subject"] + ")").tolist()
        pick = st.selectbox("Select a teacher to manage", labels, key="manage_t")
        idx = labels.index(pick)
        t = teachers.iloc[idx]

        with st.form("edit_teacher"):
            e1, e2 = st.columns(2)
            new_first = e1.text_input("First name", value=t["first_name"])
            new_last = e2.text_input("Last name", value=t["last_name"])
            new_subject = e1.selectbox("Subject", SUBJECTS,
                                       index=SUBJECTS.index(t["subject"]) if t["subject"] in SUBJECTS else 0)
            new_email = e2.text_input("Email", value=t["email"])
            is_active = st.checkbox("Account active", value=(t["active"] != "no"))
            new_classes = st.multiselect("Assigned classes", CLASSES, default=teacher_classes(t["_id"]),
                                         help="The teacher only sees results of these classes.")
            saved = st.form_submit_button("Save changes")

        if saved:
            teachers.at[teachers.index[idx], "first_name"] = new_first
            teachers.at[teachers.index[idx], "last_name"] = new_last
            teachers.at[teachers.index[idx], "subject"] = new_subject
            teachers.at[teachers.index[idx], "email"] = new_email
            teachers.at[teachers.index[idx], "active"] = "yes" if is_active else "no"
            save_data(teachers, TEACHERS_FILE)
            try:
                set_teacher_classes(t["_id"], new_classes)
            except NotAllowed as problem:
                st.error(str(problem))
            st.success("Teacher updated.")
            st.rerun()

        r1, r2 = st.columns(2)
        if r1.button("🔑 Reset password", key="reset_t"):
            st.session_state["new_password"] = (pick, reset_password("teachers", t["_id"]))
        delete_box("teachers", t["_id"], f"{t['first_name']} {t['last_name']}")
        if r2.button("🚫 Disable account", key="disable_t"):
            teachers.at[teachers.index[idx], "active"] = "no"
            save_data(teachers, TEACHERS_FILE)
            st.success("Account disabled.")
            st.rerun()
    st.divider()
    if st.session_state.get("new_password"):
        who, pw = st.session_state["new_password"]
        st.warning(f"🔑 New password for **{who}**: `{pw}`")
        st.caption("Write it down now. It will not be shown again.")
        if st.button("I wrote it down", key="clear_pw"):
            st.session_state.pop("new_password", None)
            st.rerun()
    login_tools(teachers, TEACHERS_FILE, TEACHER_COLS, "teachers", "teachers")
    st.divider()
    with st.form("add_teacher", clear_on_submit=True):
        a, b = st.columns(2)
        fn = a.text_input("First name")
        ln = b.text_input("Last name")
        subj = a.selectbox("Subject", SUBJECTS)
        email = b.text_input("Email")
        ok = st.form_submit_button("Save teacher")
    if ok:
        if fn and ln and email:
            new = pd.DataFrame([{"first_name": fn, "last_name": ln,
                                 "subject": subj, "email": email}])
            teachers = pd.concat([teachers, new], ignore_index=True)
            save_data(teachers, TEACHERS_FILE)
            st.success("Teacher saved.")
        else:
            st.warning("Please fill in all fields.")
    st.dataframe(teachers.drop(columns=["password", "_id", "session_version"], errors="ignore"),
                 hide_index=True)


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
        email = st.text_input("Email", placeholder="student@gmail.com")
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
    })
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


def surveys_section():
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    st.subheader("Create a new survey")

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
                st.success("Draft created! Check the preview below and publish it when ready.")

    st.subheader("Your surveys")
    st.caption("The question \"Did you understand today's lesson?\" is always included as question 1.")
    if st.session_state.get("survey_msg"):
        kind, text = st.session_state.pop("survey_msg")
        (st.success if kind == "ok" else st.error)(text)

    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    counts = survey_response_counts()
    insights = latest_insights()
    show_archived = st.checkbox("🗄️ Show archived surveys", key="show_archived")
    if show_archived:
        view = surveys[surveys["status"] == "archived"]
    else:
        view = surveys[surveys["status"] != "archived"]
    if view.empty:
        st.info("No archived surveys." if show_archived else "No active surveys yet.")
    for _, row in view.iloc[::-1].iterrows():
        survey_card(row, survey_state(row, now_s), counts.get(row["survey_id"], 0),
                    insights.get(row["survey_id"]))


def reports_section():
    show_reports()
    st.divider()
    teacher_reports()


def history_section():
    history_tab()


# ---------------- Admin menu (left sidebar) ----------------
MENU = {
    "OVERVIEW": ["Dashboard", "Reports"],
    "RECORDS": ["Students", "Teachers", "Surveys"],
    "SYSTEM": ["Archive"],
}
ICONS = {"Dashboard": "📊", "Reports": "📈", "Students": "🎓", "Teachers": "👩‍🏫",
         "Surveys": "📝", "Archive": "🗂️"}
SECTIONS = {
    "Dashboard": dashboard_section, "Reports": reports_section, "Students": students_section,
    "Teachers": teachers_section, "Surveys": surveys_section, "Archive": history_section,
}


def admin_menu():
    """Draws the menu in the sidebar and returns the chosen page."""
    current = st.session_state.get("admin_page", "Dashboard")
    for group, pages in MENU.items():
        menu_title(group)
        for page in pages:
            label = f"{ICONS[page]}  {page}"
            if st.sidebar.button(label, key=f"menu_{page}", use_container_width=True,
                                 type="primary" if page == current else "secondary"):
                st.session_state["admin_page"] = page
                st.rerun()
    return current
