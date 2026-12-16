"""
VisionMap AI – Teacher panel (8 Dec redesign).

The same look as the Admin and Student panels: a left menu, Dark mode, the same row tables, icons and windows,
and the same Inbox | History logic. What a teacher may see does NOT change:
  - only grouped, anonymous results of their own classes (fewer than 5 answers are hidden)
  - never a single answer or a student's identity in the results
  - help requests sent to them, and their own messages
"""
import html
import json
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from app_pages.common import forgot_password_box
from app_pages.notifications_admin import HELP_BADGE, PRIO_BADGE, question_and_answers
from app_pages.student import CSS as PANEL_CSS, _h, _kv, _small, _status_badge, _subject_cell, _table
from reports import ai_conclusion, class_breakdown, mind_map, smart_summary
from utils.auth import check_password
from utils.config import (
    QUESTION_BANK, RESPONSE_COLS, answer_label, RESPONSES_FILE, STUDENTS_FILE, STUDENT_COLS, SURVEYS_FILE, SURVEY_COLS, TEACHERS_FILE,
    TEACHER_COLS,
)
from utils.exports import paginate
from utils.inbox_view import history_filters, in_period, inbox_or_history, sort_rows
from utils.notifications import (
    HELP_STATUSES, TEACHER_MESSAGE_CATEGORIES, delete_admin_message, edit_admin_message, help_requests, is_answered,
    latest_shared_insights, mark_message_read, message_admin, messages_for, my_admin_messages, request_password,
    send_messages, teacher_admin_answers, teacher_delete_message, teacher_edit_message, teacher_help_answers,
    teacher_parents, teacher_send_message, teacher_sent_messages, update_help_request,
)
from utils.storage import (
    NotAllowed, action_plans, add_report_plan, planned_reports, class_sizes, completions_by_survey_class, delete_action_plan,
    edit_action_plan,
    load_data, session_ok, set_teacher_theme, survey_assigned_dates, teacher_students, survey_state, teacher_classes, teacher_theme,
)
from utils.styles import (apply_dark_mode, fill_blanks, badge, dark_mode_button, overview_boxes, menu_title, page_title, plural, stat_cards,
                          status_tabs, topbar, welcome_banner)

GREEN, AMBER, RED, PURPLE = "#20B486", "#F4A340", "#E45B65", "#7950D8"
MIN = 5  # fewer answers than this are hidden to protect student privacy

PAGES = ["Dashboard", "My Surveys", "Action Plans", "Notifications", "Messages", "Help Requests",
         "Students", "My Account"]
ICONS = {"Dashboard": ":material/dashboard:", "My Surveys": ":material/assignment:", "Progress": ":material/trending_up:",
         "Action Plans": ":material/flag:", "Notifications": ":material/notifications:", "Messages": ":material/mail:",
         "Help Requests": ":material/support:", "Students": ":material/school:",
         "My Account": ":material/account_circle:"}
HELP_LABEL = {"new": "New", "in_progress": "In Progress", "resolved": "Resolved", "closed": "Closed"}


def _today(when):
    return str(when or "")[:10] == date.today().isoformat()


def _flash():
    if st.session_state.get("teacher_msg"):
        text = st.session_state.pop("teacher_msg")
        st.toast(text, icon=":material/check_circle:")
        st.success(text)


def count_text(series, value):
    """'62% (13 of 21)', blank answers are not counted (rule 87, 88)."""
    answered = series[series != ""]
    if len(answered) == 0:
        return "–"
    n = int((answered == value).sum())
    return f"{round(n / len(answered) * 100)}% ({n} of {len(answered)})"


def teacher_login():
    """Shows the teacher login form. Returns the logged-in teacher row, or None."""
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)

    if st.session_state.get("teacher_user"):
        me = teachers[teachers["username"] == st.session_state["teacher_user"]]
        if not me.empty and session_ok(me.iloc[0], st.session_state.get("teacher_version")):
            return me.iloc[0]
        # account disabled, deleted or password changed: this login has ended
        st.session_state.pop("teacher_user", None)
        st.info("Your session has ended. Please log in again.")

    st.subheader("Teacher Login")
    st.caption("Use the username and password given to you by the school administration.")
    with st.form("teacher_login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        ok = st.form_submit_button("Log in")

    if ok and fill_blanks({"Username": username, "Password": password}):
        row = teachers[teachers["username"] == username.strip().lower()]
        if row.empty or not check_password(password, row.iloc[0]["password"]):
            st.error("Wrong username or password.")
        elif row.iloc[0]["active"] == "no":
            st.error("This account has been disabled. Please contact the school administration.")
        else:
            st.session_state["teacher_user"] = row.iloc[0]["username"]
            st.session_state["teacher_page_pick"] = "Dashboard"  # every login starts on the Dashboard
            st.session_state["teacher_version"] = row.iloc[0]["session_version"]
            st.rerun()
    forgot_password_box("teacher")
    return None


def _menu(counts):
    current = st.session_state.get("teacher_page_pick", "Dashboard")
    if current not in PAGES:
        current = "Dashboard"
    menu_title("TEACHER")
    for page in PAGES:
        if page == "Students":
            menu_title("RECORDS")
        elif page == "My Account":
            menu_title("ACCOUNT")
        n = counts.get(page, 0)
        if st.sidebar.button(f"{ICONS[page]}  {page}" + (f"  ({n})" if n else ""), key=f"tmenu_{page}",
                             use_container_width=True, type="primary" if page == current else "secondary"):
            st.session_state["teacher_page_pick"] = page
            st.rerun()
    return current


def teacher_page():
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    if teachers.empty:
        st.info("No teachers registered yet.")
        return
    my_row = teacher_login()
    if my_row is None:
        return
    st.markdown(PANEL_CSS, unsafe_allow_html=True)
    tid = int(my_row["_id"])
    me = f"{my_row['first_name']} {my_row['last_name']}"

    everything = messages_for("teacher", tid)
    from_parents = [m for m in everything if m.get("sender_role") == "parent"]  # 13 Dec: private, not for the Admin
    notes = [m for m in everything if m.get("related_type") != "inbox" and m.get("sender_role") != "parent"]
    replies = [m for m in everything if m.get("related_type") == "inbox"]  # answers to my messages to the school
    my_help = help_requests("teacher", tid)
    page = _menu({"Notifications": sum(1 for m in notes if not m["is_read"]),
                  "Messages": sum(1 for m in replies + from_parents if not m["is_read"]),
                  "Help Requests": sum(1 for h in my_help if h["status"] == "new")})
    dark = teacher_theme(tid) == "dark"  # each teacher's own choice, the same button as in every panel
    if dark_mode_button(dark, "teacher_dark_btn"):
        set_teacher_theme(tid, "light" if dark else "dark")
        st.rerun()
    if dark:
        apply_dark_mode()
    topbar(page, me)
    _flash()

    if page == "Notifications":
        return notifications_page(tid, notes)
    if page == "Messages":
        return messages_page(my_row, replies, from_parents)
    if page == "Help Requests":
        return help_page(my_row, my_help)
    if page == "My Account":
        return account_page(my_row)
    if page == "Action Plans":
        return plan_history(my_row)
    if page == "Students":
        return students_page(tid)

    # ---- pages with results: only the classes this teacher is assigned to (rule 91) ----
    my_classes = teacher_classes(tid)
    if not my_classes:
        st.info("You are not assigned to any class yet. Please contact the school administration.")
        return
    responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
    mine_all = responses[(responses["teacher"] == me) & (responses["class"].isin(my_classes))].copy()
    mine_all = mine_all.drop(columns=["student"])  # teachers only see anonymous, grouped results
    mine_all["clarity"] = pd.to_numeric(mine_all["clarity"], errors="coerce")
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    my_surveys = surveys[(surveys["teacher"] == me) & surveys["status"].isin(["published", "closed"])].copy()
    # 9 Dec: a teacher sees only Active or Closed surveys (never Draft or Archived)
    my_surveys["state"] = ["closed" if r["status"] == "closed" else survey_state(r, now_s) for _, r in my_surveys.iterrows()]
    my_surveys = my_surveys[my_surveys["classes"].apply(lambda c: any(x in my_classes for x in str(c).split(","))).astype(bool)]
    saved_ai = latest_shared_insights()  # only AI reports the Admin reviewed and sent
    done = completions_by_survey_class()
    sizes = class_sizes()

    if page == "Dashboard":
        welcome_banner(me, f"Subject: {my_row['subject']} · Here is how your classes are doing.")
    class_choice = st.selectbox("Show results for", ["All my classes"] + my_classes, key="teacher_class_pick")
    classes_now = my_classes if class_choice == "All my classes" else [class_choice]
    mine = mine_all[mine_all["class"].isin(classes_now)]

    def participation(s):
        cls = [c for c in str(s["classes"]).split(",") if c in classes_now]
        return sum(done.get((s["survey_id"], c), 0) for c in cls), sum(sizes.get(c, 0) for c in cls)

    if page == "Dashboard":
        answered = mine[mine["understood"] != ""]
        pct = round((answered["understood"] == "Yes, completely").mean() * 100) if len(answered) >= MIN else None
        stat_cards([(int((my_surveys["state"] == "open").sum()), "Active surveys", "orange", "clipboard",
                     f"{len(my_surveys)} in total"),
                    (len(mine), "Anonymous responses", "navy", "users", class_choice),
                    (f"{pct}%" if pct is not None else "–", "Fully understood", "green", "check",
                     "hidden under 5 responses" if pct is None else "self-reported"),
                    (sum(1 for h in my_help if h["status"] == "new"), "New help requests", "purple", "help")])
        ai_summary_card(my_row, mine, class_choice)
        todo_panel(my_surveys, participation, saved_ai, my_help)
        dashboard_charts(my_row, class_choice, mine)
    else:
        my_surveys_page(my_surveys, mine, participation)


def todo_panel(my_surveys, participation, saved_ai, my_help):
    """Short notices for the teacher (rule 92), as one framed panel."""
    notes = []
    new_help = sum(1 for h in my_help if h["status"] == "new")
    if new_help:
        notes.append(f"🆘 **{plural(new_help, 'new help request')}** from your students (see Help Requests).")
    soon = (datetime.now() + timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    for _, s in my_surveys.iterrows():
        answered, expected = participation(s)
        if s["state"] == "open":
            if s["deadline"] and s["deadline"] <= soon:
                notes.append(f"⏰ **{s['title']}** closes soon ({s['deadline']}).")
            if expected and answered / expected < 0.5:
                notes.append(f"📉 Low participation in **{s['title']}**: {answered} of {plural(expected, 'student')} "
                             "answered. A short reminder in class may help.")
        info = saved_ai.get(s["survey_id"])
        if info and (info.get("shared_at") or info["created_at"])[:10] >= week_ago:
            notes.append(f"🤖 New AI report for **{s['title']}** (see Notifications or My Surveys).")
    with st.container(border=True):
        st.markdown(_h("bell", f"To do ({len(notes)})"), unsafe_allow_html=True)
        if not notes:
            st.caption("Nothing new right now.")
        for n in notes:
            st.markdown(n)


@st.dialog("Action plan", width="large")
def plan_view_dialog(p):
    state = badge("✓ READ BY ADMIN", "grey") if p["is_read"] else badge("● NOT READ YET", "blue")
    st.markdown(f"**{html.escape(p['title'])}** &nbsp;{state}"
                + (f" &nbsp;{badge('✎ EDITED', 'grey')}" if p.get("edited_at") else ""), unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="You", sent_to=p.get("recipient") or "School Administration",
                               created_at=p["created_at"], category="Action plan", extra=[("Survey", p["title"])],
                               status=f"Read by Admin · {str(p['read_at'])[:16]}" if p["is_read"] and p.get("read_at")
                               else "Read by Admin" if p["is_read"] else "Not read yet",
                               edited_by="You" if p.get("edited_at") else None, edited_at=p.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown("**My Action Plan**")
    foot = f"✎ Edited {str(p['edited_at'])[11:16]}" if p.get("edited_at") else ""
    st.markdown(f"<div class='vm-desc vm-qbox'><span class='vm-corner'>{state}</span>"
                f"<div style='white-space:pre-wrap'>{html.escape(p['text'])}</div>"
                + (f"<div class='ft'>{foot}</div>" if foot else "") + "</div>", unsafe_allow_html=True)
    st.caption("🔒 You can edit or delete a plan only until the School Administration has read it.")


@st.dialog("Edit action plan", width="large")
def plan_edit_dialog(tid, p):
    text = st.text_area("My Action Plan *", value=p["text"], max_chars=1000, height=150, key=f"tpe_{p['id']}")
    st.caption("Possible until the School Administration reads it. They see that it was edited.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"tpe_c_{p['id']}"):
        st.rerun()
    if b2.button(":material/save: Save changes", type="primary", use_container_width=True, key=f"tpe_s_{p['id']}"):
        try:
            edit_action_plan(tid, p["id"], text)
            st.session_state["teacher_msg"] = "Your action plan was updated."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Delete action plan")
def plan_delete_dialog(tid, p):
    st.markdown(f"**Are you sure you want to delete your action plan for “{html.escape(p['title'])}”?**")
    st.caption("It disappears for you and for the School Administration. This cannot be undone.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"tpd_c_{p['id']}"):
        st.rerun()
    if b2.button(":material/delete: Delete", type="primary", use_container_width=True, key=f"tpd_d_{p['id']}"):
        try:
            delete_action_plan(tid, p["id"])
            st.session_state["teacher_msg"] = "Your action plan was deleted."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def plan_history(my_row):
    page_title("Action Plans", "trophy")
    tid = int(my_row["_id"])
    plans = action_plans(tid)
    st.caption("Your action plans for the AI reports. Write a new one in Notifications → 🎯 of a report.")
    unread = sum(1 for p in plans if not p["is_read"])
    status_tabs([("All", len(plans), "navy"), ("Not read yet", unread, "blue"), ("Read by Admin", len(plans) - unread, "grey")])
    inbox = [p for p in plans if not p["is_read"] or _today(p["created_at"])]
    mode = inbox_or_history("tap", len(inbox), len(plans), history_label="Action History")
    with st.container(border=True):
        f = st.columns([2.2, 1.2, 1.2] if mode == "history" else [1])
        q = f[0].text_input("Search", placeholder="Survey or text…", key="tap_q")
        if mode == "history":
            period, order = history_filters(f[1], f[2], "tap")
    rows = inbox if mode == "inbox" else [p for p in plans if in_period(p["created_at"], period)]
    if q:
        rows = [p for p in rows if q.lower() in f"{p['title']} {p['text']}".lower()]
    rows = sort_rows(rows, "created_at", order if mode == "history" else "Newest first")

    def actions(p, cols):
        locked = bool(p["is_read"])
        why = "Locked: the School Administration has read it" if locked else None
        if cols[0].button(":material/edit:", key=f"tap_e_{p['id']}", help=why or "Edit", disabled=locked):
            plan_edit_dialog(tid, p)
        if cols[1].button(":material/delete:", key=f"tap_d_{p['id']}", help=why or "Delete", disabled=locked):
            plan_delete_dialog(tid, p)

    with st.container(border=True):
        st.markdown(_h("bell" if mode == "inbox" else "clock",
                       "Action plans" if mode == "inbox" else "Action History"), unsafe_allow_html=True)
        _table("tap", rows, ["Survey", "Center", "Sent", "Read by Admin", "Status"],
               lambda p: [f"<b>{html.escape(p['title'])}</b>", _small(p.get("recipient") or "School Administration"),
                          _small(p["created_at"][:16]), _small((p.get("read_at") or "—")[:16]),
                          (badge("✓ READ BY ADMIN", "grey") if p["is_read"] else badge("● NOT READ YET", "blue"))
                          + ("<div class='vm-small'>✎ Edited</div>" if p.get("edited_at") else "")],
               plan_view_dialog,
               "No action plans yet." if not plans else "Nothing new today. Older plans are in Action History."
               if mode == "inbox" and not q else "No plans match these filters.", extra=actions)


# =====================================================================
#  NOTIFICATIONS: school messages and AI reports (Inbox | History)
# =====================================================================
@st.dialog("Notification", width="large")
def note_dialog(tid, m):
    report = m.get("category") == "AI Report"
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge('AI REPORT' if report else 'ANNOUNCEMENT', 'purple' if report else 'blue')}"
                + (f" &nbsp;{badge('✎ EDITED', 'grey')}" if m.get("edited_at") and not m.get("deleted") else ""),
                unsafe_allow_html=True)
    st.markdown(overview_boxes(sender=m.get("sender") or "School Administration", sent_to="You",
                               received=m["created_at"], category=m.get("category"), priority=m.get("priority"),
                               status="Read", edited_by=(m.get("sender") or "School Administration")
                               if m.get("edited_at") and not m.get("deleted") else None,
                               edited_at=m.get("edited_at")), unsafe_allow_html=True)
    if report:  # the same coloured cards as the Admin's "AI insight" window
        from app_pages.surveys_admin import CSS as SURVEY_CSS, _insight_cards
        st.markdown(SURVEY_CSS, unsafe_allow_html=True)
        head, _, rest = m["body"].partition("\n\n")
        st.caption(head)
        _insight_cards(rest.rsplit("\n\n", 1)[0] if "\n\n" in rest else rest)
        st.caption("The numbers are calculated by the app; the AI only explains them and can make mistakes. "
                   "Use 🎯 in the table to write your action plan.")
    else:
        st.markdown("**Message**")
        st.markdown(f"<div class='vm-desc' style='white-space:pre-wrap'>{html.escape(m['body'])}</div>",
                    unsafe_allow_html=True)
    if not m["is_read"]:
        mark_message_read(m["id"], "teacher", tid)
        st.caption("Marked as read.")


def notifications_page(tid, notes):
    page_title("Notifications", "bell")
    unread = [m for m in notes if not m["is_read"]]
    st.caption(f"Messages and AI reports from the School Administration · {plural(len(unread), 'unread notification')}.")
    status_tabs([("All", len(notes), "navy"), ("Unread", len(unread), "blue"), ("Read", len(notes) - len(unread), "grey")])
    inbox = [m for m in notes if not m["is_read"] or _today(m["created_at"])]
    mode = inbox_or_history("tnt", len(inbox), len(notes))
    with st.container(border=True):
        f = st.columns([2.2, 1.4, 1.2, 1.2] if mode == "history" else [2.2, 1.4])
        q = f[0].text_input("Search", placeholder="Subject or text…", key="tnt_q")
        kind = f[1].selectbox("Type", ["All", "AI reports", "Announcements"], key="tnt_kind")
        if mode == "history":
            period, order = history_filters(f[2], f[3], "tnt")
    rows = inbox if mode == "inbox" else [m for m in notes if in_period(m["created_at"], period)]
    if q:
        rows = [m for m in rows if q.lower() in f"{m['title']} {m['body']}".lower()]
    if kind != "All":
        rows = [m for m in rows if (m.get("category") == "AI Report") == (kind == "AI reports")]
    rows = sort_rows(rows, "created_at", order if mode == "history" else "Newest first")
    planned = planned_reports(tid)  # reports that already have my action plan
    with st.container(border=True):
        st.markdown(_h("bell" if mode == "inbox" else "clock",
                       "Notifications inbox" if mode == "inbox" else "History of notifications"), unsafe_allow_html=True)
        _table("tnote", rows, ["Subject", "Type", "Sent by", "Received", "Status"],
               lambda m: [_subject_cell(m), badge("AI REPORT", "purple") if m.get("category") == "AI Report"
                          else badge("MESSAGE", "blue"), _small(m.get("sender") or "School Admin"),
                          _small(m["created_at"][:16]), _status_badge(m["is_read"], m)],
               lambda m: note_dialog(tid, m),
               "No notifications yet." if not notes else "Nothing new today. Older notifications are in History."
               if mode == "inbox" and not q else "No notifications match these filters.",
               extra=lambda m, cols: _plan_icon(tid, m, cols[0], planned))


def _plan_icon(tid, m, col, planned=()):
    report = m.get("category") == "AI Report" and not m.get("deleted")
    done = report and m.get("batch_id") in planned  # one plan per report (checked on the server too)
    why = ("Action plans are written for AI reports" if not report else
           "You already wrote an action plan for this report (see Action Plans)" if done else None)
    if col.button(":material/flag:", key=f"tnote_p_{m['id']}", disabled=bool(why),
                  help=why or "Action plan for this AI report"):
        st.session_state["tap_done"] = False
        plan_dialog(tid, m)


@st.dialog("My Action Plan", width="large")
def plan_dialog(tid, m):
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge('AI REPORT', 'purple')}", unsafe_allow_html=True)
    st.caption("What will you do in the next lessons? The School Administration reads it. You can change or delete "
               "it until it has been read.")
    st.selectbox("Select recipient", ["School Administration"], key=f"tap_to_{m['id']}",
                 help="Action plans go to the School Administration only (teachers never see each other's surveys).")
    text = st.text_area("My Action Plan *", max_chars=1000, height=150, key=f"tap_text_{m['id']}",
                        placeholder="e.g. Start the next 3 lessons with short worked examples on verb tenses.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"tap_c_{m['id']}"):
        st.rerun()
    if b2.button(":material/send: Send action plan", type="primary", use_container_width=True, key=f"tap_s_{m['id']}",
                 disabled=st.session_state.get("tap_done", False)) and fill_blanks({"My Action Plan *": text}):
        try:
            add_report_plan(tid, m["id"], text, "School Administration")  # checked on the server
            st.session_state["tap_done"] = True
            st.session_state["teacher_msg"] = "Your action plan was sent to the School Administration."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


# =====================================================================
#  MESSAGES: answers from the school (Inbox | History) + what I sent (Sent Messages)
# =====================================================================
@st.dialog("Write to students", width="large")
def write_students_dialog(my_row):
    my_classes = teacher_classes(my_row["_id"])
    if not my_classes:
        st.info("You are not assigned to any class yet.")
        return
    students = load_data(STUDENTS_FILE, STUDENT_COLS)
    students = students[(students["class"].isin(my_classes)) & (students["active"] != "no")]
    c1, c2 = st.columns(2)
    kind = c1.radio("Send to", ["A whole class", "One student"], horizontal=True, key="tw_kind")
    cls = c2.selectbox("Class", my_classes, key="tw_cls")
    names = students[students["class"] == cls]
    labels = dict(zip(names["_id"], names["first_name"] + " " + names["last_name"]))
    who = None
    if kind == "One student":
        who = st.selectbox("Student *", list(labels), format_func=labels.get, index=None,
                           placeholder="Choose a student…", key="tw_who")
    category = st.selectbox("Category", TEACHER_MESSAGE_CATEGORIES, key="tw_cat")
    title = st.text_input("Subject *", max_chars=120, key="tw_title")
    body = st.text_area("Message *", max_chars=2000, height=140, key="tw_body")
    st.caption("Never write survey answers or passwords in a message. You can change or delete it until a student "
               "has read it.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="tw_cancel"):
        st.rerun()
    with b2, st.container(key="vm_green_btn_tw"):
        send = st.button(":material/send: Send message", type="primary", use_container_width=True, key="tw_send",
                         disabled=st.session_state.get("tw_done", False))
    if send and fill_blanks({"Subject *": title, "Message *": body}):
        try:
            if kind == "One student" and who is None:
                raise NotAllowed("Please choose a student.")
            n = teacher_send_message(my_row["_id"], "student" if kind == "One student" else "class",
                                     who if kind == "One student" else cls, title, body, category)
            st.session_state["tw_done"] = True  # one click = one message
            st.session_state["teacher_msg"] = f"Your message was sent to {plural(n, 'student')}."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Write to the parents", width="large")
def write_parents_dialog(my_row, parent_id=None, subject=""):
    """13 Dec: one parent or all parents of one of MY classes (checked on the server). The Admin does not read it."""
    tid = int(my_row["_id"])
    parents = teacher_parents(tid)
    labels = {p["id"]: f"{p['name']} (class {p['class']})" for p in parents}
    c1, c2 = st.columns(2)
    kind = c1.radio("Send to", ["One parent", "Parents of a class"], horizontal=True, key="tpw_kind")
    who, cls = None, None
    if kind == "One parent":
        ids = list(labels)
        who = c2.selectbox("Select recipient *", ids, format_func=labels.get, key="tpw_who",
                           index=ids.index(parent_id) if parent_id in ids else None, placeholder="Choose a parent…")
    else:
        cls = c2.selectbox("Class selection *", teacher_classes(tid), key="tpw_cls")
    category = st.selectbox("Category", TEACHER_MESSAGE_CATEGORIES, key="tpw_cat")
    title = st.text_input("Subject *", value=subject, max_chars=120, key="tpw_title")
    body = st.text_area("Message *", max_chars=2000, height=140, key="tpw_body")
    st.caption("Never write survey answers or passwords. You can change or delete it until the parent has read it.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="tpw_cancel"):
        st.rerun()
    if b2.button(":material/send: Send message", type="primary", use_container_width=True, key="tpw_send",
                 disabled=st.session_state.get("tpw_done", False)) and fill_blanks(
            {"Select recipient *": who if kind == "One parent" else "ok", "Subject *": title, "Message *": body}):
        try:
            n = teacher_send_message(tid, "parent" if kind == "One parent" else "class_parents",
                                     who if kind == "One parent" else cls, title, body, category)
            st.session_state["tpw_done"] = True
            st.session_state["teacher_msg"] = f"Your message was sent to {plural(n, 'parent')}."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Message from a parent", width="large")
def parent_msg_dialog(my_row, m):
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge('FROM A PARENT', 'pink')}", unsafe_allow_html=True)
    st.markdown(overview_boxes(sender=m.get("sender"), sent_to="You", received=m["created_at"], category=m.get("category"),
                               status="Read", edited_by=m.get("sender") if m.get("edited_at") and not m.get("deleted")
                               else None, edited_at=m.get("edited_at")), unsafe_allow_html=True)
    st.markdown("**Message**")
    st.markdown(f"<div class='vm-desc' style='white-space:pre-wrap'>{html.escape(m['body'])}</div>",
                unsafe_allow_html=True)
    if not m["is_read"]:
        mark_message_read(m["msg_id"], "teacher", int(my_row["_id"]))
    st.caption("🔒 Private between you and this parent: the School Administration does not read it. To answer, use "
               "“Write to the parents”.")


@st.dialog("Write to the School Administration", width="large")
def write_admin_dialog(my_row):
    title = st.text_input("Subject *", max_chars=120, key="ta_title")
    body = st.text_area("Message *", max_chars=2000, height=140, key="ta_body")
    st.caption("Only the School Administration reads it. You can change or delete it until it has been read. "
               "You get one answer.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="ta_cancel"):
        st.rerun()
    if b2.button(":material/send: Send", type="primary", use_container_width=True, key="ta_send",
                 disabled=st.session_state.get("ta_done", False)) and fill_blanks({"Subject *": title, "Message *": body}):
        try:
            message_admin("teacher", my_row["_id"], title, body)
            st.session_state["ta_done"] = True
            st.session_state["teacher_msg"] = "Your message was sent to the School Administration."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Message", width="large")
def conversation_dialog(tid, q):
    """My question to the school + the answer(s): the same layout as the Admin and Student windows."""
    qid = q.get("qid", q["id"])  # in the Sent table "id" is the row key, "qid" the real message number
    answers = teacher_admin_answers(tid, qid)
    corner = badge("↩ ANSWERED", "grey") if answers else badge("✓ READ BY ADMIN", "grey") if q["is_read"] \
        else badge("● NOT READ YET", "blue")
    st.markdown(f"**{html.escape(q['title'])}** &nbsp;{corner}"
                + (f" &nbsp;{badge('✎ EDITED', 'grey')}" if q.get("edited_at") else ""), unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="You", sent_to="School Administration", created_at=q["created_at"],
                               status="Answered" if answers else "Read by Admin" if q["is_read"] else "Not read yet",
                               edited_by="You" if q.get("edited_at") else None, edited_at=q.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown("**My message**")
    question_and_answers(q["body"], corner, answers, empty="No answer yet. You get a message when the school answers.")
    for a in answers:
        if not a["is_read"]:
            mark_message_read(a["id"], "teacher", tid)


@st.dialog("Sent message", width="large")
def sent_dialog(m):
    n_read, n_sent = int(m["read"] or 0), int(m["sent"] or 0)
    gone = bool(m["deleted"])
    state = (badge("✕ DELETED", "grey") if gone else badge("✓ READ", "grey") if n_read and n_read == n_sent else
             badge(f"◐ {n_read}/{n_sent} READ", "blue") if n_read else badge("● NOT READ YET", "blue"))
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{state}"
                + (f" &nbsp;{badge('✎ EDITED', 'grey')}" if m.get("edited_at") and not gone else ""),
                unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="You", sent_to=m.get("batch_label") or m.get("to"), created_at=m["created_at"],
                               category=m["category"], status="Deleted" if gone else f"Read by {n_read} of {n_sent}",
                               edited_by="You" if m.get("edited_at") and not gone else None,
                               edited_at=m.get("edited_at")), unsafe_allow_html=True)
    st.markdown("**Message**")
    foot = "✓ Read" if n_sent and n_read == n_sent else f"{n_read}/{n_sent} read" if n_read else "Not read yet"
    st.markdown(f"<div class='vm-desc vm-qbox'><span class='vm-corner'>{state}</span>"
                f"<div style='white-space:pre-wrap'>{html.escape(m['body'])}</div><div class='ft'>{foot}</div></div>",
                unsafe_allow_html=True)
    st.caption("🔒 You can edit or delete a message only until a student has read it.")


@st.dialog("Edit message", width="large")
def edit_sent_dialog(tid, m):
    title = st.text_input("Subject *", value=m["title"], max_chars=120, key=f"tes_t_{m['batch']}")
    body = st.text_area("Message *", value=m["body"], max_chars=2000, height=150, key=f"tes_b_{m['batch']}")
    st.caption("Possible until a student reads it. Students see that it was edited.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"tes_c_{m['batch']}"):
        st.rerun()
    if b2.button(":material/save: Save changes", type="primary", use_container_width=True, key=f"tes_s_{m['batch']}"):
        try:
            if m.get("kind") == "admin":
                edit_admin_message("teacher", tid, m["qid"], title, body)
            else:
                teacher_edit_message(tid, m["batch"], title, body)  # checked again on the server
            st.session_state["teacher_msg"] = "Your message was updated."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Delete message")
def delete_sent_dialog(tid, m):
    st.markdown(f"**Are you sure you want to delete “{html.escape(m['title'])}”?**")
    st.caption("The text disappears for the reader. This cannot be undone.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"tds_c_{m['batch']}"):
        st.rerun()
    if b2.button(":material/delete: Delete", type="primary", use_container_width=True, key=f"tds_d_{m['batch']}"):
        try:
            if m.get("kind") == "admin":
                delete_admin_message("teacher", tid, m["qid"])
            else:
                teacher_delete_message(tid, m["batch"])
            st.session_state["teacher_msg"] = "Your message was deleted."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def _sent_rows(tid):
    """My messages to students and my messages to the School Administration, in one list."""
    rows = [{**m, "kind": "students", "to": m["batch_label"] or "Students"} for m in teacher_sent_messages(tid)]
    for q in my_admin_messages("teacher", tid):
        rows.append({**q, "kind": "admin", "qid": q["id"], "batch": f"a{q['id']}", "to": "School Administration",
                     "batch_label": "School Administration", "sent": 1, "read": int(q["is_read"] or 0),
                     "deleted": 1 if q.get("deleted") == 2 else 0, "category": "Message to the school"})
    return rows


def _sent_status(m):
    if m["kind"] == "admin" and m["deleted"]:
        return badge("✕ CLOSED BY ADMIN", "grey")
    if m["deleted"]:
        return badge("✕ DELETED", "grey")
    n_read, n_sent = int(m["read"] or 0), int(m["sent"] or 0)
    out = (badge("✓ READ", "grey") if n_read and n_read == n_sent else
           badge(f"◐ {n_read}/{n_sent} READ", "blue") if n_read else badge("● NOT READ YET", "blue"))
    return out + ("<div class='vm-small'>✎ Edited</div>" if m.get("edited_at") else "")


def messages_page(my_row, replies, from_parents=()):
    page_title("Messages", "message")
    tid = int(my_row["_id"])
    st.caption("Answers from the School Administration, messages from parents, and the messages you sent. Messages "
               "between you and your students or their parents stay private: the Admin does not read them.")
    b, d, c = st.columns(3, vertical_alignment="center")
    with d, st.container(key="vm_green_btn3"):  # 13 Dec
        if st.button(":material/family_restroom: Write to the parents", type="primary", use_container_width=True,
                     key="t_new_pa"):
            st.session_state["tpw_done"] = False
            write_parents_dialog(my_row)
    with b, st.container(key="vm_green_btn"):
        if st.button(":material/edit: Write to students", type="primary", use_container_width=True, key="t_new_st"):
            st.session_state["tw_done"] = False
            write_students_dialog(my_row)
    with c, st.container(key="vm_green_btn2"):
        if st.button(":material/admin_panel_settings: Write to the School Administration", type="primary",
                     use_container_width=True, key="t_new_ad"):
            st.session_state["ta_done"] = False
            write_admin_dialog(my_row)
    mine = my_admin_messages("teacher", tid)
    convs = []
    for q in mine:  # one row per question I wrote that the school answered
        ans = [r for r in replies if r.get("related_id") == q["id"]]
        if ans:
            convs.append({**q, "answers": len(ans), "is_read": all(r["is_read"] for r in ans),
                          "created_at": max(r["created_at"] for r in ans), "sender": ans[-1].get("sender")})
    convs += [{**m, "id": f"pm{m['id']}", "msg_id": m["id"], "kind": "parent"} for m in from_parents]
    sent = _sent_rows(tid)
    unread = sum(1 for t in convs if not t["is_read"])
    status_tabs([("All", len(convs), "navy"), ("Unread", unread, "blue"), ("Read", len(convs) - unread, "grey")])
    inbox = [t for t in convs if not t["is_read"] or _today(t["created_at"])]
    mode = inbox_or_history("tmv", len(inbox), len(convs), extra=("sent", f":material/send: Sent Messages ({len(sent)})"))
    with st.container(border=True):
        f = st.columns([2.2, 1.2, 1.2] if mode != "inbox" else [1])
        q = f[0].text_input("Search", placeholder="Subject…", key=f"tmv_q_{mode}")
        if mode != "inbox":
            period, order = history_filters(f[1], f[2], f"tmv_{mode}")
    if mode == "sent":
        rows = sort_rows([m for m in sent if in_period(m["created_at"], period) and
                          (not q or q.lower() in m["title"].lower())], "created_at", order)
        with st.container(border=True):
            st.markdown(_h("send", "Sent messages"), unsafe_allow_html=True)

            def actions(m, cols):
                locked = bool(int(m["read"] or 0) or m["deleted"])
                why = "Locked: already read" if locked else None
                if cols[0].button(":material/edit:", key=f"tsent_e_{m['batch']}", help=why or "Edit", disabled=locked):
                    edit_sent_dialog(tid, m)
                if cols[1].button(":material/delete:", key=f"tsent_d_{m['batch']}", help=why or "Delete",
                                  disabled=locked):
                    delete_sent_dialog(tid, m)

            _table("tsent", [{**m, "id": m["batch"]} for m in rows], ["Subject", "Type", "Sent to", "Sent", "Status"],
                   lambda m: [f"<b>{html.escape(m['title'])}</b>",
                              badge("TO THE SCHOOL", "grey") if m["kind"] == "admin" else
                              badge("HELP ANSWER", "purple") if m.get("related_type") == "help" else
                              badge("TO PARENTS", "pink") if m.get("to_role") == "parent" else
                              badge("TO STUDENTS", "blue"), _small(m["to"]), _small(m["created_at"][:16]),
                              _sent_status(m)],
                   lambda m: conversation_dialog(tid, m) if m["kind"] == "admin" else sent_dialog(m),
                   "You have not sent any message yet.", extra=actions)
        return
    rows = inbox if mode == "inbox" else [t for t in convs if in_period(t["created_at"], period)]
    if q:
        rows = [t for t in rows if q.lower() in t["title"].lower()]
    rows = sort_rows(rows, "created_at", order if mode == "history" else "Newest first")
    with st.container(border=True):
        st.markdown(_h("bell" if mode == "inbox" else "clock",
                       "Messages inbox" if mode == "inbox" else "History of messages"), unsafe_allow_html=True)
        _table("tmsg", rows, ["Subject", "Type", "Sent by", "Received", "Status"],
               lambda t: [_subject_cell(t), badge("FROM A PARENT", "pink") if t.get("kind") == "parent" else
                          badge("REPLY · ADMIN", "blue"), _small(t.get("sender") or "School Admin"),
                          _small(t["created_at"][:16]), _status_badge(t["is_read"], t if t.get("kind") == "parent" else None)],
               lambda t: parent_msg_dialog(my_row, t) if t.get("kind") == "parent" else conversation_dialog(tid, t),
               "No answers from the school yet." if not convs else "No new messages today. Older messages are in "
               "History." if mode == "inbox" and not q else "No messages match these filters.")


# =====================================================================
#  HELP REQUESTS sent to this teacher (Inbox | History), one answer per request
# =====================================================================
@st.dialog("Help request", width="large")
def help_dialog(h, my_row):
    tid = int(my_row["_id"])
    if h["status"] == "new":  # opened by the teacher = In Progress (the student can no longer edit it)
        try:
            update_help_request(h["id"], "in_progress", actor=f"teacher:{tid}", teacher_id=tid)
            h["status"] = "in_progress"
        except NotAllowed:
            pass
    text, colour = HELP_BADGE[h["status"]]
    edited = h.get("edited_at") and str(h["edited_at"]) not in ("", "nan", "None")
    st.markdown(f"**{html.escape(h['title'] or h['category'])}** &nbsp;{badge(text, colour)}"
                + (f" &nbsp;{badge('✎ EDITED BY THE STUDENT', 'grey')}" if edited else ""), unsafe_allow_html=True)
    st.markdown(overview_boxes(sender=f"{h['student']} · {h['class']}", sent_to="You", received=h["created_on"],
                               updated_at=h.get("updated_at"), category=h["category"], priority=h["priority"],
                               status=HELP_LABEL.get(h["status"]),
                               edited_by=h["student"] if edited else None, edited_at=h.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown("**Student's question**")
    question_and_answers(h["description"] or "No description provided.", badge(text, colour),
                         teacher_help_answers(tid, h["id"]))
    st.caption("🔒 Only the request is shown here. The student's survey answers stay anonymous.")
    st.caption("✓ Answered: each request gets one answer." if is_answered("help", h["id"]) else
               "To answer, use the ✉ icon in the table (one answer per request; the status then becomes Resolved).")
    st.divider()
    st.markdown("**Update status**")
    c1, c2 = st.columns([2, 1])
    status = c1.selectbox("Status", HELP_STATUSES, index=HELP_STATUSES.index(h["status"]),
                          format_func=HELP_LABEL.get, key=f"ths_{h['id']}")
    c2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    if c2.button(":material/save: Save", type="primary", use_container_width=True, key=f"thsave_{h['id']}"):
        try:
            update_help_request(h["id"], status, actor=f"teacher:{tid}", teacher_id=tid)
            st.session_state["teacher_msg"] = f"The request of {h['student']} was updated."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Answer the student", width="large")
def answer_dialog(h, my_row):
    tid = int(my_row["_id"])
    me = f"{my_row['first_name']} {my_row['last_name']}"
    st.markdown(f"To **{html.escape(h['student'])}** · {html.escape(h['title'] or h['category'])}")
    body = st.text_area("Your answer *", max_chars=2000, height=150, key=f"tha_{h['id']}",
                        placeholder="e.g. Come to room 12 on Monday after the 4th lesson, we will practise together.")
    st.caption("You can answer once. After sending, the request becomes Resolved by itself.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"tha_c_{h['id']}"):
        st.rerun()
    if b2.button(":material/send: Send answer", type="primary", use_container_width=True, key=f"tha_s_{h['id']}",
                 disabled=st.session_state.get(f"tha_done_{h['id']}", False)) and fill_blanks({"Your answer *": body}):
        try:
            send_messages([("student", h["student_id"])], h["student"],
                          f"About your help request: {h['title'] or h['category']}", body, "Help Request Response",
                          actor=f"teacher:{tid}", related=("help", h["id"]), sender=(me, "teacher", tid))
            st.session_state[f"tha_done_{h['id']}"] = True
            st.session_state["teacher_msg"] = f"Your answer was sent to {h['student']}."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def help_page(my_row, my_help):
    page_title("Help Requests", "help")
    st.caption("Help requests that your students sent to you. Only you (and the school Admin) can see them. "
               "Each request gets one answer.")
    count = lambda k: sum(1 for h in my_help if h["status"] == k)
    status_tabs([("All", len(my_help), "navy"), ("New", count("new"), "blue"), ("In Progress", count("in_progress"), "orange"),
                 ("Resolved", count("resolved"), "green"), ("Closed", count("closed"), "grey")])
    inbox = [h for h in my_help if h["status"] in ("new", "in_progress") or _today(h["created_on"])]
    mode = inbox_or_history("thq", len(inbox), len(my_help))
    with st.container(border=True):
        f = st.columns([2.2, 1, 1.4, 1.2, 1.2] if mode == "history" else [2.2, 1, 1.4])
        q = f[0].text_input("Search", placeholder="Student or text…", key="thq_q")
        cls = f[1].selectbox("Class", ["All"] + sorted({h["class"] for h in my_help if h["class"]}), key="thq_cls")
        cat = f[2].selectbox("Category", ["All"] + sorted({h["category"] for h in my_help}), key="thq_cat")
        if mode == "history":
            period, order = history_filters(f[3], f[4], "thq")
    rows = inbox if mode == "inbox" else [h for h in my_help if in_period(h["created_on"], period)]
    if q:
        rows = [h for h in rows if q.lower() in f"{h['student']} {h['title']} {h['description']}".lower()]
    if cls != "All":
        rows = [h for h in rows if h["class"] == cls]
    if cat != "All":
        rows = [h for h in rows if h["category"] == cat]
    rows = sort_rows(rows, "created_on", order if mode == "history" else "Newest first")
    st.markdown(_h("bell" if mode == "inbox" else "clock",
                   "Open help requests" if mode == "inbox" else "History of help requests"), unsafe_allow_html=True)
    w = [1.7, 0.7, 1.4, 1.2, 0.9, 1.3, 1.5]
    with st.container(key="vm_thead_thelp"):
        for col, head in zip(st.columns(w), ["Student", "Class", "Category", "Date", "Priority", "Status", "Actions"]):
            col.markdown(f"**{head.upper()}**")
    if not rows:
        st.info("No help requests yet." if not my_help else "No open requests. Older requests are in History."
                if mode == "inbox" and not q else "No requests match these filters.")
    for h in rows:
        with st.container(key=f"vm_row_thelp_{h['id']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(h['student'])}</b>", unsafe_allow_html=True)
            c[1].markdown(badge(h["class"] or "—", "blue"), unsafe_allow_html=True)
            c[2].markdown(_small(h["category"]), unsafe_allow_html=True)
            c[3].markdown(_small(str(h["created_on"])[:16]), unsafe_allow_html=True)
            c[4].markdown(badge(h["priority"].upper(), PRIO_BADGE[h["priority"]]), unsafe_allow_html=True)
            c[5].markdown(badge(*HELP_BADGE[h["status"]]), unsafe_allow_html=True)
            a = c[6].columns(3)
            if a[0].button(":material/visibility:", key=f"thv_{h['id']}", help="Overview"):
                help_dialog(h, my_row)
            done = is_answered("help", h["id"])
            if a[1].button(":material/mail:", key=f"thm_{h['id']}", disabled=done or h["status"] == "closed",
                           help="Already answered (one answer per request)" if done else
                           "Closed" if h["status"] == "closed" else "Answer the student"):
                answer_dialog(h, my_row)
            can_close = h["status"] in ("in_progress", "resolved")
            if a[2].button(":material/cancel:", key=f"thc_{h['id']}", disabled=not can_close,
                           help="Close request" if can_close else "Only In Progress or Resolved requests can be closed"):
                close_dialog(h, my_row)


@st.dialog("Close help request")
def close_dialog(h, my_row):
    st.markdown(f"**Close the request “{html.escape(h['title'] or h['category'])}” of {html.escape(h['student'])}?**")
    st.caption("The request becomes Closed and is locked for the student. The student gets the message "
               "“Your help request … is now: Closed.”")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"thc_c_{h['id']}"):
        st.rerun()
    if b2.button(":material/cancel: Close request", type="primary", use_container_width=True, key=f"thc_ok_{h['id']}"):
        try:
            tid = int(my_row["_id"])
            update_help_request(h["id"], "closed", actor=f"teacher:{tid}", teacher_id=tid)  # logged, no text
            st.session_state["teacher_msg"] = f"The request of {h['student']} was closed."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


# =====================================================================
#  MY ACCOUNT
# =====================================================================
@st.dialog("Request a new password")
def password_dialog(username):
    st.markdown("**Send a password request to the School Administration?**")
    st.caption("The Admin creates a new password and gives it to you. Your current password works until then.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="tpw_c"):
        st.rerun()
    if b2.button("Send request", type="primary", use_container_width=True, key="tpw_ok"):
        request_password("teacher", username)
        st.session_state["teacher_msg"] = "Your password request was sent to the School Administration."
        st.rerun()


def account_page(my_row):
    page_title("My Account", "users")
    left, right = st.columns([1.3, 1], gap="large")
    with left, st.container(border=True):
        st.markdown(_h("users", "My information"), unsafe_allow_html=True)
        st.markdown(_kv([("First name", my_row["first_name"]), ("Last name", my_row["last_name"]),
                         ("Username", my_row["username"]), ("Email", my_row["email"]), ("Subject", my_row["subject"]),
                         ("Classes", ", ".join(teacher_classes(my_row["_id"])) or "—")]), unsafe_allow_html=True)
        st.caption("Your details are managed by the School Administration. To change something, write to them in "
                   "Messages.")
    with right, st.container(border=True):
        st.markdown(_h("key", "Password"), unsafe_allow_html=True)
        st.caption("For your security, only the Admin can set a new password.")
        if st.button(":material/key: Request a new password", type="primary", use_container_width=True, key="t_pw"):
            password_dialog(my_row["username"])


def question_charts(data, q_keys, prefix):
    """Answer distribution for every question (choice, yes/no and scale questions)."""
    for n, key in enumerate(q_keys, start=1):
        q = QUESTION_BANK[key]
        if key not in data:
            continue
        if q["type"] == "scale":  # clarity is stored as a number (4.0) -> "4"
            answers = pd.to_numeric(data[key], errors="coerce").dropna().astype(int).astype(str)
        elif q["type"] == "multiple":  # checkboxes: every ticked option is counted
            answers = data[key][data[key] != ""].str.split("; ").explode()
        else:
            answers = data[key][data[key] != ""]
        if q["type"] in ("text", "paragraph"):
            st.markdown(f"**{n}. {q['text']}** · {plural(len(answers), 'written answer')} "
                        "(not shown one by one; they are summarised in the AI insight)")
            continue
        if len(answers) == 0:
            continue
        order = {"choice": q.get("options", []), "multiple": q.get("options", []), "yesno": ["Yes", "No"],
                 "scale": ["1", "2", "3", "4", "5"]}.get(q["type"], sorted(answers.unique()))
        counts = answers.value_counts().reindex(order, fill_value=0).rename_axis("answer").reset_index(name="students")
        counts["answer"] = counts["answer"].map(lambda a: q.get("labels", {}).get(a, a))
        fig = px.bar(counts, x="answer", y="students", text="students", color_discrete_sequence=[PURPLE])
        fig.update_layout(height=230, margin=dict(t=10, b=10, l=10, r=10), xaxis_title=None, yaxis_title=None)
        st.markdown(f"**{n}. {q['text']}** · {plural(len(answers), 'answer')}")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False},
                        key=f"{prefix}_{key}")


def _box(title, note=""):
    """The same chart box title as the Admin Analytics and Dashboard."""
    st.markdown(f"#### {title}")
    if note:
        st.caption(note)


def _chart_layout(fig, height=300):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", legend=dict(orientation="h", y=-0.18, title=None))
    return fig


def dashboard_charts(my_row, class_choice, mine):
    """Understanding, progress over time and class breakdown: grouped, anonymous, 5 or more answers only."""
    if len(mine) < MIN:
        st.warning("🔒 Fewer than 5 responses here. Results are hidden to protect student privacy.")
        return
    answered = mine[mine["understood"] != ""]
    left, right = st.columns(2, gap="large")
    with left, st.container(border=True):
        _box(":material/donut_large: Did students understand?",
             f"How well did you understand this lesson? · {plural(len(answered), 'response')}")
        counts = answered["understood"].value_counts().rename_axis("answer").reset_index(name="students")
        counts["answer"] = counts["answer"].map(lambda v: answer_label("understood", v))
        fig = px.pie(counts, names="answer", values="students", hole=0.55, color="answer",
                     color_discrete_map={"Fully understood": GREEN, "Partially understood": AMBER,
                                         "Did not understand": RED})
        fig.update_traces(textinfo="value+percent")
        st.plotly_chart(_chart_layout(fig), use_container_width=True, config={"displayModeBar": False},
                        key="teacher_pie")
    with right, st.container(border=True):
        _box(":material/trending_up: Progress", "Share of students who fully understood, per period "
                                                "(periods with fewer than 5 answers are skipped).")
        progress(mine)
    with st.container(border=True):
        _box(":material/lightbulb: Smart summary", "Calculated by the app from the anonymous answers.")
        st.info(smart_summary(mine))
        for tip in ai_conclusion(mine):
            st.markdown(f"- {tip}")
    if class_choice == "All my classes":
        with st.container(border=True):
            class_breakdown(mine)
    with st.container(border=True):
        mind_map(mine, my_row["subject"])


def progress(mine):
    """How understanding changed over time. Periods with fewer than 5 answers are skipped."""
    view = st.segmented_control("Period", ["Weekly", "Monthly"], default="Weekly", key="teacher_period",
                                label_visibility="collapsed") or "Weekly"
    data = mine[mine["understood"] != ""].copy()
    if data.empty:
        st.info("No responses yet.")
        return
    data["period"] = pd.to_datetime(data["timestamp"].str[:10]).dt.to_period("W" if view == "Weekly" else "M").dt.start_time
    table = data.groupby("period").agg(
        responses=("understood", "size"),
        understood=("understood", lambda x: round((x == "Yes, completely").mean() * 100))).reset_index()
    table = table[table["responses"] >= MIN]
    if table.empty:
        st.info("Not enough responses yet to show progress.")
        return
    table["Period"] = table["period"].dt.strftime("Week of %d %b" if view == "Weekly" else "%B %Y")
    fig = px.line(table, x="Period", y="understood", markers=True, text="understood", range_y=[0, 105],
                  color_discrete_sequence=[GREEN], labels={"understood": "% fully understood", "Period": ""},
                  hover_data={"responses": True})
    fig.update_traces(textposition="top center")
    st.plotly_chart(_chart_layout(fig, 260), use_container_width=True, config={"displayModeBar": False},
                    key="teacher_progress")
    st.caption("Self-reported understanding. This shows how learning develops; it is not a teacher rating.")


# ---------------- AI summary (9 Dec) ----------------
@st.cache_data(ttl=3600, show_spinner=False)
def _ai_summary(facts_json):
    """Cached: the same numbers are never sent to the AI twice within an hour."""
    from utils.ai import ask_assistant
    question = ("Write 2 or 3 short, friendly sentences for the teacher about how their students' understanding "
                "developed. Use ONLY the numbers in the data. Compare only the same standard question with the same "
                "answers between periods. Always mention how many responses the numbers are based on. Do not give "
                "a score, a ranking or any judgement of the teacher.")
    return ask_assistant(question, json.loads(facts_json))[0]


def ai_summary_card(my_row, mine, class_choice):
    """A short AI summary of the teacher's progress, based only on numbers calculated by the app."""
    from utils.ai import AIUnavailable, ai_ready
    with st.container(border=True):
        st.markdown(_h("sparkles", "AI summary"), unsafe_allow_html=True)
        data = mine[mine["understood"] != ""].copy()
        if len(data) < MIN:
            st.caption(f"Not enough responses ({len(data)} of at least {MIN}). The summary appears when there are "
                       "more answers.")
            return
        data["week"] = pd.to_datetime(data["timestamp"].str[:10]).dt.to_period("W").dt.start_time.dt.strftime("%Y-%m-%d")
        weeks = []
        for week, part in data.groupby("week"):
            if len(part) >= MIN:  # small groups are never sent
                weeks.append({"week_starting": week, "responses": len(part),
                              "fully_understood_pct": round((part["understood"] == "Yes, completely").mean() * 100),
                              "partially_pct": round((part["understood"] == "Partly").mean() * 100),
                              "did_not_understand_pct": round((part["understood"] == "No").mean() * 100)})
        facts = {"subject": my_row["subject"], "classes": class_choice,
                 "question": "How well did you understand this lesson?",
                 "answers": ["Fully understood", "Partially understood", "Did not understand"],
                 "total_responses": len(data), "weeks": weeks[-6:]}
        if not ai_ready():
            st.caption("The AI is switched off or not set up, so there is no AI summary. All numbers and charts on "
                       "this page still work.")
            return
        try:
            with st.spinner("Writing the summary…"):
                st.markdown(_ai_summary(json.dumps(facts, sort_keys=True)))
            st.caption(f"Based on {plural(len(data), 'anonymous response')}. The numbers are calculated by the app; "
                       "the AI only explains them and can make mistakes.")
        except AIUnavailable as problem:
            st.caption(f"The AI summary is not available right now ({problem}). The rest of the dashboard works.")
        except Exception:  # noqa: BLE001 - never break the dashboard
            st.caption("The AI summary is not available right now. The rest of the dashboard works.")


# ---------------- My Surveys (9 Dec): Active / Closed only, sortable table ----------------
SV_COLS = [("title", "Survey name"), ("subject", "Subject"), ("created_by", "Created by"), ("classes", "Class"),
           ("assigned", "Date assigned"), ("state", "Status")]


@st.dialog("Survey", width="large")
def survey_dialog(s, data, answered, expected):
    state = badge("● ACTIVE", "blue") if s["state"] == "open" else badge("✕ CLOSED", "grey")
    st.markdown(f"**{html.escape(s['title'])}** &nbsp;{state}", unsafe_allow_html=True)
    rate = round(answered / expected * 100) if expected else 0
    st.markdown(_kv([("Subject", s["subject"]), ("Topic", s["topic"] or "—"), ("Classes", s["classes"].replace(",", ", ")),
                     ("Date assigned", s["assigned"]), ("Deadline", s["deadline"] or "no deadline"),
                     ("Answered", f"{answered} of {expected} ({rate}%)")]), unsafe_allow_html=True)
    if s["state"] == "open" and expected and rate < 50:
        st.warning(f"📉 Low participation: only {rate}% of students answered so far.")
    if len(data) < MIN:
        st.info("🔒 Fewer than 5 responses. Results are hidden to protect student privacy.")
    else:
        q_keys = [k for k in str(s["questions"]).split(",") if k in QUESTION_BANK]
        question_charts(data, q_keys, f"q_{s['survey_id']}")
    st.caption("AI reports from the school are in Notifications.")


def my_surveys_page(my_surveys, mine, participation):
    page_title("My Surveys", "clipboard")
    st.caption("Surveys of your lessons that were sent to your classes. Results appear at 5 or more responses.")
    if my_surveys.empty:
        st.info("No surveys have been sent for your lessons yet.")
        return
    dates = survey_assigned_dates()
    rows = my_surveys.assign(created_by="School Administration",
                             assigned=my_surveys["survey_id"].map(lambda x: dates.get(x, "")))
    key, asc = st.session_state.get("tsv_sort", ("assigned", False))
    rows = rows.sort_values(key, ascending=asc, key=lambda c: c.astype(str).str.lower())
    w = [2.4, 1.1, 1.6, 1.4, 1.3, 1.0, 0.6]
    st.markdown("<style>.st-key-vm_thead_tsv button { color:#FFFFFF !important; font-size:.74rem !important; "
                "font-weight:700 !important; letter-spacing:.6px; padding:0 !important; min-height:0 !important; "
                "justify-content:flex-start; } .st-key-vm_thead_tsv button p { color:#FFFFFF !important; "
                "font-weight:700 !important; }</style>", unsafe_allow_html=True)
    with st.container(key="vm_thead_tsv"):
        cols = st.columns(w)
        for col, (k, name) in zip(cols, SV_COLS):  # click a heading to sort (again = other direction)
            arrow = (" ↑" if asc else " ↓") if k == key else ""
            if col.button(f"{name.upper()}{arrow}", key=f"tsv_h_{k}", type="tertiary"):
                st.session_state["tsv_sort"] = (k, not asc if k == key else True)
                st.rerun()
        cols[-1].markdown("**ACTIONS**")
    for _, s in rows.iterrows():
        s = s.to_dict()
        with st.container(key=f"vm_row_tsv_{s['survey_id']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(s['title'])}</b>", unsafe_allow_html=True)
            c[1].markdown(_small(s["subject"]), unsafe_allow_html=True)
            c[2].markdown(_small(s["created_by"]), unsafe_allow_html=True)
            c[3].markdown(" ".join(badge(x, "blue") for x in str(s["classes"]).split(",") if x), unsafe_allow_html=True)
            c[4].markdown(_small(s["assigned"]), unsafe_allow_html=True)
            c[5].markdown(badge("● ACTIVE", "blue") if s["state"] == "open" else badge("✕ CLOSED", "grey"),
                          unsafe_allow_html=True)
            if c[6].button(":material/visibility:", key=f"tsv_v_{s['survey_id']}", help="Overview"):
                answered, expected = participation(s)
                survey_dialog(s, mine[mine["survey_id"] == s["survey_id"]], answered, expected)


# ---------------- Students (9 Dec): read-only list, the same look as the Admin's Students page ----------------
ST_COLS = [("name", "Student"), ("gender", "Gender"), ("class", "Class"), ("status", "Status")]


def _clear_ts_filters():
    for k in ("ts_search", "ts_class", "ts_gender", "ts_status"):
        st.session_state.pop(k, None)


def students_page(tid):
    page_title("Students", "cap")
    st.caption("The students of your classes (read-only). Accounts are managed by the School Administration. "
               "No email, username, password or survey participation is shown.")
    students = pd.DataFrame(teacher_students(tid),  # only my classes, checked on the server
                            columns=["id", "first_name", "last_name", "gender", "class", "status"])
    students["name"] = students["first_name"] + " " + students["last_name"]
    active_n = int((students["status"] == "Active").sum())
    status_tabs([("All", len(students), "navy"), ("Active", active_n, "green"),
                 ("Inactive", len(students) - active_n, "grey")])
    with st.container(border=True):
        st.markdown("**▽ Filters**")
        f1, f2, f3, f4, f5 = st.columns([3, 2, 2, 2, 1])
        search = f1.text_input("Search", placeholder="Student name…", key="ts_search")
        cls = f2.selectbox("Class", ["All Classes"] + teacher_classes(tid), key="ts_class")
        gen = f3.selectbox("Gender", ["All Genders", "Female", "Male", "Other"], key="ts_gender")
        status = f4.selectbox("Status", ["All", "Active", "Inactive"], key="ts_status")
        f5.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        f5.button(":material/close: Clear", on_click=_clear_ts_filters, use_container_width=True, key="ts_clear")
    view = students
    if search:
        view = view[view["name"].str.contains(search, case=False, regex=False)]  # name only
    if cls != "All Classes":
        view = view[view["class"] == cls]
    if gen != "All Genders":
        view = view[view["gender"] == gen]
    if status != "All":
        view = view[view["status"] == status]
    key, asc = st.session_state.get("ts_sort", ("class", True))
    view = view.sort_values([key, "name"], ascending=[asc, True], key=lambda c: c.astype(str).str.lower())
    st.markdown(f"**{plural(len(view), 'student')}**")
    page = paginate(view, "tstudents")
    widths = [3.2, 1.4, 1.2, 1.4]
    st.markdown("<style>.st-key-vm_thead_tstudents button { color:#FFFFFF !important; font-size:.74rem !important; "
                "font-weight:700 !important; letter-spacing:.6px; padding:0 !important; min-height:0 !important; "
                "justify-content:flex-start; } .st-key-vm_thead_tstudents button p { color:#FFFFFF !important; "
                "font-weight:700 !important; } [class*='st-key-vm_row_ts'] .vm-pill { white-space:nowrap; } "
                "@media (max-width: 640px) { [class*='st-key-vm_row_ts'] .vm-pill { font-size:.62rem; padding:2px 6px; } }"
                "</style>", unsafe_allow_html=True)
    with st.container(key="vm_thead_tstudents"):
        for col, (k, name) in zip(st.columns(widths), ST_COLS):  # click a heading to sort
            arrow = (" ↑" if asc else " ↓") if k == key else ""
            if col.button(f"{name.upper()}{arrow}", key=f"ts_h_{k}", type="tertiary"):
                st.session_state["ts_sort"] = (k, not asc if k == key else True)
                st.rerun()
    if page.empty:
        st.info("No students match these filters." if len(students) else "No students in your classes yet.")
    for _, s in page.iterrows():
        with st.container(key=f"vm_row_ts{s['id']}"):
            c = st.columns(widths, vertical_alignment="center")
            c[0].markdown(f'<span class="vm-avatar-sm">{html.escape((s["first_name"] or "?")[0].upper())}</span> '
                          f'<b>{html.escape(s["name"])}</b>', unsafe_allow_html=True)
            c[1].write(s["gender"] or "—")
            c[2].write(s["class"])
            c[3].markdown(badge("ACTIVE", "green") if s["status"] == "Active" else badge("INACTIVE", "grey"),
                          unsafe_allow_html=True)
