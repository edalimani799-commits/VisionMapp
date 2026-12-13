"""
Parent panel.

Rules (decided 6 Dec):
  - Only the Admin creates parent accounts and passwords. A parent cannot sign up
    and cannot change the password ("Forgot password?" asks the Admin).
  - A parent only sees the children the Admin linked to them.
  - A parent never sees any survey answers.
"""
import streamlit as st

from utils.auth import check_password
from utils.database import get_conn
import html
from datetime import datetime, timedelta

import plotly.graph_objects as go

from app_pages.common import forgot_password_box
from app_pages.student import CSS as PANEL_CSS, _h, _small, _status_badge, _subject_cell, _table
from utils.inbox_view import history_filters, in_period, inbox_or_history, sort_rows
from utils.notifications import (delete_admin_message, edit_admin_message, mark_message_read,
                                 message_admin, messages_for, my_admin_messages, parent_delete_message,
                                 parent_edit_message, parent_sent_messages, parent_teachers, parent_write_teacher,
                                 hide_received_message, request_password)
from utils.storage import (
    NotAllowed, NotYourChild, children_of, parent_child_info, parent_child_surveys, parent_class_overview,
    parent_support_plans, parent_theme, set_parent_theme,
)
from utils.styles import (plural, apply_dark_mode, fill_blanks, dark_mode_button, overview_boxes,
    GREEN, ORANGE, RED, badge, menu_title, page_title, stat_cards, status_tabs, topbar, welcome_banner,
)


def _find_parent(username):
    conn = get_conn()
    try:
        return conn.execute("SELECT * FROM parents WHERE username = ?", (username,)).fetchone()
    finally:
        conn.close()


def _logged_in_parent():
    """Returns the parent row while the login is still valid, otherwise None."""
    user = st.session_state.get("parent_user")
    if not user:
        return None
    row = _find_parent(user)
    if row and row["active"] == 1 and str(row["session_version"]) == str(st.session_state.get("parent_version")):
        return row
    # account disabled, deleted or password changed by the Admin: this login has ended
    st.session_state.pop("parent_user", None)
    return None


def parent_name():
    row = _logged_in_parent()
    return f"{row['first_name']} {row['last_name']}" if row else None


def parent_login():
    st.markdown("###  Parent Login")
    st.caption("Use the username and password given to you by the school. "
               "Parent accounts are created only by the school Admin.")
    with st.form("parent_login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        ok = st.form_submit_button("Log in")
    if ok and fill_blanks({"Username": username, "Password": password}):
        row = _find_parent(username.strip().lower())
        if row is None or not check_password(password, row["password_hash"]):
            st.error("Wrong username or password.")
        elif row["active"] != 1:
            st.error("This account has been disabled. Please contact the school administration.")
        else:
            st.session_state["parent_user"] = row["username"]
            st.session_state["parent_page"] = "Dashboard"  # every login starts on the Dashboard
            st.session_state["parent_version"] = row["session_version"]
            st.rerun()
    forgot_password_box("parent")


PAGES = ["Dashboard", "Surveys", "Class Overview", "Support Plans", "Notifications", "Messages", "My Account"]
ICONS = {"Dashboard": ":material/dashboard:", "Surveys": ":material/assignment:",
         "Class Overview": ":material/apartment:", "Support Plans": ":material/flag:",
         "Notifications": ":material/notifications:", "Messages": ":material/mail:",
         "My Account": ":material/account_circle:"}
STATE_BADGE = {"Completed": ("✓ COMPLETED", "grey"), "Pending": ("● PENDING", "blue"), "Closed": ("✕ CLOSED", "grey")}


def _menu(counts):
    """13 Dec: the same left menu as the Admin, Teacher and Student panels."""
    current = st.session_state.get("parent_page", "Dashboard")
    if current not in PAGES:
        current = "Dashboard"
    menu_title("MY CHILD")
    for page in PAGES:
        if page == "Notifications":
            menu_title("COMMUNICATION")
        elif page == "My Account":
            menu_title("ACCOUNT")
        n = counts.get(page, 0)
        if st.sidebar.button(f"{ICONS[page]}  {page}" + (f"  ({n})" if n else ""), key=f"pmenu_{page}",
                             use_container_width=True, type="primary" if page == current else "secondary"):
            st.session_state["parent_page"] = page
            st.rerun()
    return current


def _nice(deadline):
    try:
        return datetime.strptime(deadline, "%Y-%m-%d %H:%M").strftime("%d %b %Y, %H:%M")
    except (ValueError, TypeError):
        return "No deadline"


def _today(when):
    return str(when or "")[:10] == datetime.now().strftime("%Y-%m-%d")


def _flash():
    if st.session_state.get("parent_msg"):
        text = st.session_state.pop("parent_msg")
        st.toast(text, icon=":material/check_circle:")
        st.success(text)


def parent_page():
    me = _logged_in_parent()
    if me is None:
        parent_login()
        return
    st.markdown(PANEL_CSS, unsafe_allow_html=True)
    name = f"{me['first_name']} {me['last_name']}"
    pid = int(me["id"])
    everything = messages_for("parent", pid)
    from_teachers = [m for m in everything if m.get("sender_role") == "teacher"]  # 13 Dec: private teacher messages
    notes = [m for m in everything if m.get("related_type") != "inbox" and m.get("sender_role") != "teacher"]
    replies = [m for m in everything if m.get("related_type") == "inbox"]   # answers to my messages to the school
    page = _menu({"Notifications": sum(1 for m in notes if not m["is_read"]),
                  "Messages": sum(1 for m in replies + from_teachers if not m["is_read"])})
    dark = parent_theme(pid) == "dark"  # the same Dark mode button as in every panel
    if dark_mode_button(dark, "parent_dark_btn"):
        set_parent_theme(pid, "light" if dark else "dark")
        st.rerun()
    if dark:
        apply_dark_mode()
    topbar(page, name)
    _flash()
    if page == "Notifications":
        return notifications_page(pid, notes)
    if page == "Messages":
        return messages_page(pid, replies, from_teachers)
    if page == "My Account":
        return account_page(me)

    kids = children_of(pid)
    if not kids:
        welcome_banner(name, "No child is linked to your account yet.")
        st.info("The school has not linked a child to your account yet. Please contact the School Administration.")
        return
    labels = [f"{k['first_name']} {k['last_name']} ({k['class']})" for k in kids]
    pick = 0
    if len(kids) > 1:
        pick = labels.index(st.selectbox("Choose your child", labels, key="parent_child"))
    child_id = kids[pick]["id"]
    try:  # the link parent ↔ child is checked on the server every time
        child = parent_child_info(pid, child_id)
        surveys = parent_child_surveys(pid, child_id)
    except NotYourChild as problem:
        st.error(str(problem))
        return
    soon = (datetime.now() + timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    pending = [s for s in surveys if s["state"] == "Pending"]
    completed = [s for s in surveys if s["state"] == "Completed"]
    closed = [s for s in surveys if s["state"] == "Closed"]
    due_soon = [s for s in pending if s["deadline"] and s["deadline"] <= soon]

    if page == "Dashboard":
        welcome_banner(name, f"Here is how {child['first_name']} is doing with the school surveys.")
        stat_cards([(f"{child['first_name']} {child['last_name']}", "Child", "navy", "cap", f"Class {child['class']}"),
                    (child["class_teacher"] or "—", "Class teacher", "blue", "teacher", child["academic_year"]),
                    (len(pending), "Pending surveys", "orange", "clock", "still open"),
                    (len(completed), "Completed surveys", "green", "check", f"of {len(surveys)}")])
        answerable = len(completed) + len(pending) + len(closed)
        rate = round(len(completed) / answerable * 100) if answerable else 0
        left, right = st.columns([1.2, 1], gap="large")
        with left, st.container(border=True):
            st.markdown(_h("check", "Survey participation"), unsafe_allow_html=True)
            st.markdown(f"**{len(completed)} of {plural(answerable, 'survey')} completed ({rate}%)**")
            st.progress(rate / 100)
            st.caption("🔒 For privacy you only see whether a survey was completed, never the questions or answers.")
        with right, st.container(border=True):
            todo = [f"⏰ **{html.escape(s['title'])}** ({html.escape(s['subject'])}) closes soon "
                    f"({_nice(s['deadline'])})." for s in due_soon]
            todo += [f"📝 Open survey: **{html.escape(s['title'])}** ({html.escape(s['subject'])}), "
                     f"{'until ' + _nice(s['deadline']) if s['deadline'] else 'no deadline'}."
                     for s in sorted(pending, key=lambda s: s["deadline"] or "9999") if s not in due_soon][:5]
            st.markdown(_h("bell", f"To do ({len(todo)})"), unsafe_allow_html=True)
            if not todo:
                st.caption("No open surveys at the moment.")
            for t in todo:
                st.markdown(t)
    elif page == "Surveys":
        surveys_page(child, surveys, completed, pending, closed, due_soon)
    elif page == "Class Overview":
        class_overview_page(pid, child_id, child, surveys)
    else:
        support_plans_page(pid, child_id)


# ---------------- Surveys: participation only, never questions or answers ----------------
SV_COLS = [("title", "Survey"), ("subject", "Subject"), ("teacher", "Teacher"), ("deadline", "Deadline"),
           ("state", "Status")]


@st.dialog("Survey", width="large")
def survey_dialog(s, child):
    text, colour = STATE_BADGE[s["state"]]
    st.markdown(f"**{html.escape(s['title'])}** &nbsp;{badge(text, colour)}", unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="School Administration", sent_to=f"Class {child['class']}",
                               category=s["subject"], status=s["state"],
                               extra=[("Teacher", s["teacher"] or None), ("Deadline", _nice(s["deadline"]))]),
                unsafe_allow_html=True)
    st.caption("🔒 Questions and answers are never shown to parents. You only see whether your child completed it.")


def surveys_page(child, surveys, completed, pending, closed, due_soon):
    page_title(f"Surveys of {child['first_name']}", "clipboard")
    status_tabs([("All", len(surveys), "navy"), ("Completed", len(completed), "green"),
                 ("Pending", len(pending), "orange"), ("Closed", len(closed), "grey")])
    with st.container(border=True):
        f1, f2, f3 = st.columns([2.2, 1.5, 1.3])
        q = f1.text_input("Search", placeholder="Survey or teacher…", key="ps_q")
        subj = f2.selectbox("Subject", ["All subjects"] + sorted({s["subject"] for s in surveys if s["subject"]}),
                            key="ps_subj")
        state = f3.selectbox("Status", ["All", "Completed", "Pending", "Closed"], key="ps_state")
    view = [s for s in surveys if (subj == "All subjects" or s["subject"] == subj)
            and (state == "All" or s["state"] == state)
            and (not q or q.lower() in f"{s['title']} {s['teacher']}".lower())]
    key, asc = st.session_state.get("ps_sort", ("deadline", False))
    view = sorted(view, key=lambda s: str(s.get(key) or "").lower(), reverse=not asc)
    w = [2.6, 1.3, 1.6, 1.6, 1.2, 0.6]
    st.markdown("<style>.st-key-vm_thead_psv button { color:#FFFFFF !important; font-size:.74rem !important; "
                "font-weight:700 !important; letter-spacing:.6px; padding:0 !important; min-height:0 !important; "
                "justify-content:flex-start; } .st-key-vm_thead_psv button p { color:#FFFFFF !important; "
                "font-weight:700 !important; }</style>", unsafe_allow_html=True)
    with st.container(key="vm_thead_psv"):
        cols = st.columns(w)
        for col, (k, title) in zip(cols, SV_COLS):  # click a heading to sort
            arrow = (" ↑" if asc else " ↓") if k == key else ""
            if col.button(f"{title.upper()}{arrow}", key=f"ps_h_{k}", type="tertiary"):
                st.session_state["ps_sort"] = (k, not asc if k == key else True)
                st.rerun()
        cols[-1].markdown("**ACTIONS**")
    if not view:
        st.info("No surveys match these filters.")
    for s in view:
        with st.container(key=f"vm_row_psv_{s['id']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(s['title'])}</b>" + (" ⏰" if s in due_soon else ""), unsafe_allow_html=True)
            c[1].markdown(_small(s["subject"]), unsafe_allow_html=True)
            c[2].markdown(_small(s["teacher"] or "—"), unsafe_allow_html=True)
            c[3].markdown(_small(_nice(s["deadline"])), unsafe_allow_html=True)
            c[4].markdown(badge(*STATE_BADGE[s["state"]]), unsafe_allow_html=True)
            if c[5].button(":material/visibility:", key=f"ps_v_{s['id']}", help="Overview"):
                survey_dialog(s, child)
    st.caption("⏰ = the deadline is within 24 hours. Closed = the survey ended without an answer.")


# ---------------- Class overview (13 Dec): only MY child's class + participation + AI summary ----------------
def _chart_layout(fig, height=260):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", legend=dict(orientation="h", y=-0.2, title=None))
    return fig


@st.cache_data(ttl=3600, show_spinner=False)
def _ai_summary(facts_json):
    """The same AI pipeline as the teacher's AI summary (cached: the same numbers are never sent twice in an hour)."""
    import json
    from utils.ai import ask_assistant
    question = ("Write 3 short, friendly sentences for a parent. Summarise (1) how regularly their child took part "
                "in the school surveys and (2) how well the child's CLASS understood the lessons, and how that changed "
                "over time. Use ONLY the numbers in the data, always mention how many responses a number is based "
                "on, never invent anything, never give a score or ranking, and never talk about single students.")
    return ask_assistant(question, json.loads(facts_json))[0]


def class_overview_page(pid, child_id, child, surveys):
    import json
    from utils.ai import AIUnavailable, ai_ready
    from utils.storage import parent_class_trend
    page_title(f"Class {child['class']} overview", "chart")
    st.caption(f"Only {child['first_name']}'s participation and the grouped results of class {child['class']}. "
               "Other classes and other students are never shown. Groups under 5 responses are hidden.")
    done = [s for s in surveys if s["state"] == "Completed"]
    answerable = [s for s in surveys if s["state"] in ("Completed", "Pending", "Closed")]
    rate = round(len(done) / len(answerable) * 100) if answerable else 0
    overview = parent_class_overview(pid, child_id)     # checked on the server: only this parent's child
    period = st.segmented_control("Progress by", ["Week", "Month"], default="Week", key="pco_period",
                                  label_visibility="collapsed") or "Week"
    trend = parent_class_trend(pid, child_id, "W" if period == "Week" else "M")
    # ---- AI summary card (the same system as elsewhere; numbers come from the app) ----
    with st.container(border=True):
        st.markdown(_h("sparkles", "AI summary"), unsafe_allow_html=True)
        total = sum(o["responses"] for o in overview if not o["hidden"])
        if total < 5 and not answerable:
            st.caption("Not enough responses yet. The summary appears when there are more answers.")
        elif not ai_ready():
            st.caption("The AI is switched off or not set up, so there is no AI summary. The charts below still work.")
        else:
            facts = {"child_participation": {"completed": len(done), "answerable_surveys": len(answerable),
                                             "rate_pct": rate},
                     "class": child["class"], "question": "How well did you understand this lesson?",
                     "class_results_by_subject": [o for o in overview if not o["hidden"]],
                     f"class_progress_by_{period.lower()}": trend[-6:]}
            try:
                with st.spinner("Writing the summary…"):
                    st.markdown(_ai_summary(json.dumps(facts, sort_keys=True)))
                st.caption(f"Based on {plural(total, 'anonymous class response')} and {plural(len(answerable), 'survey')} "
                           "of your child. The numbers are calculated by the app; the AI only explains them.")
            except AIUnavailable as problem:
                st.caption(f"The AI summary is not available right now ({problem}). The charts below still work.")
            except Exception:  # noqa: BLE001 - never break the page
                st.caption("The AI summary is not available right now. The charts below still work.")
    left, right = st.columns(2, gap="large")
    with left, st.container(border=True):  # participation of MY child
        st.markdown(f"#### :material/task_alt: {child['first_name']}'s participation")
        st.caption(f"{len(done)} of {plural(len(answerable), 'survey')} completed ({rate}%). Only whether a survey "
                   "was completed is shown, never the answers.")
        counts = {k: sum(1 for s in surveys if s["state"] == k) for k in ("Completed", "Pending", "Closed")}
        if sum(counts.values()):
            fig = go.Figure(go.Pie(labels=list(counts), values=list(counts.values()), hole=0.55, sort=False,
                                   marker=dict(colors=[GREEN, ORANGE, "#9AA3B5"]), textinfo="value"))
            st.plotly_chart(_chart_layout(fig), use_container_width=True, config={"displayModeBar": False},
                            key="pco_part")
        else:
            st.info("No surveys yet.")
    with right, st.container(border=True):  # activity: completed surveys per week (my child only)
        st.markdown(f"#### :material/calendar_month: {child['first_name']}'s activity")
        st.caption("Surveys completed per week.")
        weeks = {}
        for s in done:
            d = datetime.strptime(str(s["submitted"])[:10], "%Y-%m-%d") if s.get("submitted") else None
            if d:
                key = (d - timedelta(days=d.weekday())).strftime("%d %b")
                weeks[key] = weeks.get(key, 0) + 1
        if weeks:
            keys = sorted(weeks, key=lambda k: datetime.strptime(k + " 2000", "%d %b %Y"))[-8:]
            fig = go.Figure(go.Bar(x=keys, y=[weeks[k] for k in keys], marker_color="#7950D8",
                                   text=[weeks[k] for k in keys], textposition="outside"))
            st.plotly_chart(_chart_layout(fig), use_container_width=True, config={"displayModeBar": False},
                            key="pco_act")
        else:
            st.info("No completed surveys yet.")
    with st.container(border=True):  # understanding vs not understanding, per subject (class, grouped)
        st.markdown(f"#### :material/donut_large: Class {child['class']}: understanding by subject")
        st.caption("How well did you understand this lesson? Grouped answers of the whole class.")
        if not overview:
            st.info("No results for this class yet.")
        for o in overview:
            if o["hidden"]:
                st.caption(f"🔒 {o['subject']}: not enough responses ({o['responses']} of at least 5).")
                continue
            fig = go.Figure()
            for label, shown, colour in (("Fully understood", "Fully understood", GREEN),
                                         ("Partially", "Partially understood", ORANGE),
                                         ("Did not understand", "Did not understand", RED)):
                fig.add_trace(go.Bar(y=[f"{o['subject']} (n={o['responses']})"], x=[o[label]], name=shown,
                                     orientation="h", marker_color=colour, text=f"{o[label]}%", textposition="inside",
                                     showlegend=o is next(x for x in overview if not x["hidden"])))
            fig.update_layout(barmode="stack", xaxis=dict(range=[0, 100], visible=False))
            st.plotly_chart(_chart_layout(fig, 120), use_container_width=True, config={"displayModeBar": False},
                            key=f"pov_{o['subject']}")
    with st.container(border=True):  # progress over time (class, grouped, 5+ per period)
        st.markdown(f"#### :material/trending_up: Class {child['class']}: progress by {period.lower()}")
        st.caption("Share of the class that fully understood. Periods with fewer than 5 answers are left out.")
        if not trend:
            st.info("Not enough answers yet to show progress.")
        else:
            labels = [t["period"] for t in trend]
            fig = go.Figure()
            for label, shown, colour in (("Fully understood", "Fully understood", GREEN),
                                         ("Did not understand", "Did not understand", RED)):
                fig.add_trace(go.Scatter(x=labels, y=[t[label] for t in trend], name=shown, mode="lines+markers+text",
                                         text=[f"{t[label]}%" for t in trend], textposition="top center",
                                         line=dict(color=colour), customdata=[t["responses"] for t in trend],
                                         hovertemplate="%{x}: %{y}% (n=%{customdata})<extra></extra>"))
            fig.update_yaxes(range=[0, 105])
            st.plotly_chart(_chart_layout(fig, 280), use_container_width=True, config={"displayModeBar": False},
                            key="pco_trend")


# ---------------- Support plans the Admin shared with parents ----------------
@st.dialog("Support plan", width="large")
def plan_dialog(p):
    st.markdown(f"**{html.escape(p['title'])}** &nbsp;{badge('SUPPORT PLAN', 'purple')}", unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="Teacher (shared by the School Administration)", sent_to="Parents of the class",
                               created_at=p["created_at"], category=p["subject"] or None), unsafe_allow_html=True)
    st.markdown("**The plan**")
    st.markdown(f"<div class='vm-desc' style='white-space:pre-wrap'>{html.escape(p['text'])}</div>",
                unsafe_allow_html=True)


def support_plans_page(pid, child_id):
    page_title("Support plans", "trophy")
    st.caption("What the teachers plan for your child's class after reading the anonymous feedback. "
               "Only plans the school chose to share with parents are shown.")
    plans = [{**p, "id": i, "is_read": True} for i, p in enumerate(parent_support_plans(pid, child_id))]
    with st.container(border=True):
        st.markdown(_h("clock", "Shared support plans"), unsafe_allow_html=True)
        _table("ppl", plans, ["Survey", "Subject", "Shared by", "Date", "Type"],
               lambda p: [f"<b>{html.escape(p['title'])}</b>", _small(p["subject"] or "—"),
                          _small("School Administration"), _small(p["created_at"][:10]), badge("PLAN", "purple")],
               plan_dialog, "No support plans have been shared yet.")


# ---------------- Notifications: school messages (Inbox | History) ----------------
@st.dialog("Notification", width="large")
def note_dialog(pid, m):
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge('MESSAGE', 'blue')}", unsafe_allow_html=True)
    st.markdown(overview_boxes(sender=m.get("sender") or "School Administration", sent_to="You",
                               received=m["created_at"], category=m.get("category"), priority=m.get("priority"),
                               status="Read", edited_by=(m.get("sender") or "School Administration")
                               if m.get("edited_at") and not m.get("deleted") else None,
                               edited_at=m.get("edited_at")), unsafe_allow_html=True)
    st.markdown("**Message**")
    st.markdown(f"<div class='vm-desc' style='white-space:pre-wrap'>{html.escape(m['body'])}</div>",
                unsafe_allow_html=True)
    if not m["is_read"]:
        mark_message_read(m["id"], "parent", pid)
        st.caption("Marked as read.")


def notifications_page(pid, notes):
    page_title("Notifications", "bell")
    unread = [m for m in notes if not m["is_read"]]
    st.caption(f"Messages from the School Administration · {plural(len(unread), 'unread notification')}. "
               "Notifications never contain survey answers.")
    status_tabs([("All", len(notes), "navy"), ("Unread", len(unread), "blue"), ("Read", len(notes) - len(unread), "grey")])
    inbox = [m for m in notes if not m["is_read"] or _today(m["created_at"])]
    mode = inbox_or_history("pnt", len(inbox), len(notes))
    with st.container(border=True):
        f = st.columns([2.2, 1.2, 1.2] if mode == "history" else [1])
        q = f[0].text_input("Search", placeholder="Subject or text…", key="pnt_q")
        if mode == "history":
            period, order = history_filters(f[1], f[2], "pnt")
    rows = inbox if mode == "inbox" else [m for m in notes if in_period(m["created_at"], period)]
    if q:
        rows = [m for m in rows if q.lower() in f"{m['title']} {m['body']}".lower()]
    rows = sort_rows(rows, "created_at", order if mode == "history" else "Newest first")
    with st.container(border=True):
        st.markdown(_h("bell" if mode == "inbox" else "clock",
                       "Notifications inbox" if mode == "inbox" else "History of notifications"), unsafe_allow_html=True)
        _table("pnote", rows, ["Subject", "Category", "Sent by", "Received", "Status"],
               lambda m: [_subject_cell(m), _small(m.get("category") or "Message"),
                          _small(m.get("sender") or "School Admin"), _small(m["created_at"][:16]),
                          _status_badge(m["is_read"], m)],
               lambda m: note_dialog(pid, m),
               "No notifications yet." if not notes else "Nothing new today. Older notifications are in History."
               if mode == "inbox" and not q else "No notifications match these filters.")


# ---------------- Messages: write to the School Administration (13 Dec) ----------------
@st.dialog("Write to the School Administration", width="large")
def write_admin_dialog(pid, subject=""):
    if subject:
        st.session_state["pw_title"] = subject
    title = st.text_input("Subject *", max_chars=120, key="pw_title")
    body = st.text_area("Message *", max_chars=2000, height=140, key="pw_body")
    st.caption("Only the School Administration reads it. You can change or delete it until it has been read. "
               "You get one answer. Never write passwords here.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="pw_cancel"):
        st.rerun()
    if b2.button(":material/send: Send", type="primary", use_container_width=True, key="pw_send",
                 disabled=st.session_state.get("pw_done", False)) and fill_blanks({"Subject *": title, "Message *": body}):
        try:
            message_admin("parent", pid, title, body)  # the sender is the logged-in parent (checked on the server)
            st.session_state["pw_done"] = True
            st.session_state["parent_msg"] = "Your message was sent to the School Administration."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Write to the Teacher", width="large")
def write_teacher_dialog(pid, teacher_id=None, subject=""):
    """13 Dec: only the teachers of my child's class (checked on the server). The Admin does not read it."""
    teachers = parent_teachers(pid)
    labels = {}
    for t in teachers:  # one entry per teacher (a teacher can teach several classes of my children)
        labels.setdefault(t["id"], f"{t['name']} · {t['subject']} (class {t['class']})")
    if teacher_id in labels:
        st.session_state["pt_who"] = teacher_id
    if subject:
        st.session_state["pt_title"] = subject
    if st.session_state.get("pt_who") not in labels:
        st.session_state["pt_who"] = None  # no teacher chosen yet (no warning about two default values)
    who = st.selectbox("Select recipient *", list(labels), format_func=labels.get,
                       placeholder="Choose a teacher…", key="pt_who")
    title = st.text_input("Subject *", max_chars=120, key="pt_title")
    body = st.text_area("Message *", max_chars=2000, height=140, key="pt_body")
    st.caption("Only this teacher reads it (not the School Administration). You can change or delete it until the "
               "teacher has read it. Never write passwords or survey answers.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="pt_cancel"):
        st.rerun()
    if b2.button(":material/send: Send", type="primary", use_container_width=True, key="pt_send",
                 disabled=st.session_state.get("pt_done", False)) and fill_blanks(
            {"Select recipient *": who, "Subject *": title, "Message *": body}):
        try:
            parent_write_teacher(pid, who, title, body)
            st.session_state["pt_done"] = True
            st.session_state["parent_msg"] = "Your message was sent to the teacher."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Message from a teacher", width="large")
def teacher_msg_dialog(pid, m):
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge('FROM A TEACHER', 'purple')}", unsafe_allow_html=True)
    st.markdown(overview_boxes(sender=m.get("sender"), sent_to="You", received=m["created_at"], category=m.get("category"),
                               status="Read", edited_by=m.get("sender") if m.get("edited_at") and not m.get("deleted")
                               else None, edited_at=m.get("edited_at")), unsafe_allow_html=True)
    st.markdown("**Message**")
    st.markdown(f"<div class='vm-desc' style='white-space:pre-wrap'>{html.escape(m['body'])}</div>",
                unsafe_allow_html=True)
    if not m["is_read"]:
        mark_message_read(m["msg_id"], "parent", pid)
    st.caption("To answer, use “Write to the Teacher”.")


@st.dialog("Sent message", width="large")
def sent_teacher_dialog(t):
    state = "Deleted" if t.get("deleted") else "Read by the teacher" if t["admin_read"] else "Not read yet"
    st.markdown(f"**{html.escape(t['title'])}** &nbsp;{badge('TO A TEACHER', 'purple')}", unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="You", sent_to=t.get("batch_label"), created_at=t["created_at"], status=state,
                               edited_by="You" if t.get("edited_at") and not t.get("deleted") else None,
                               edited_at=t.get("edited_at")), unsafe_allow_html=True)
    st.markdown("**My message**")
    st.markdown(f"<div class='vm-desc' style='white-space:pre-wrap'>{html.escape(t['body'])}</div>",
                unsafe_allow_html=True)


@st.dialog("Message", width="large")
def conversation_dialog(pid, q, replies):
    from app_pages.notifications_admin import question_and_answers
    answers = [r for r in replies if r.get("related_id") == q["id"]]
    read = q.get("admin_read", q["is_read"])
    corner = (badge("✕ CLOSED BY ADMIN", "grey") if q.get("deleted") == 2 else badge("↩ ANSWERED", "grey") if answers
              else badge("✓ READ BY ADMIN", "grey") if read else badge("● NOT READ YET", "blue"))
    st.markdown(f"**{html.escape(q['title'])}** &nbsp;{corner}", unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="You", sent_to="School Administration", created_at=q["created_at"],
                               status="Answered" if answers else "Read by Admin" if read else "Not read yet",
                               edited_by="You" if q.get("edited_at") else None, edited_at=q.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown("**My message**")
    question_and_answers(q["body"], corner, answers, empty="No answer yet. You get a message when the school answers.")
    for a in answers:
        if not a["is_read"]:
            mark_message_read(a["id"], "parent", pid)


@st.dialog("Edit my message", width="large")
def edit_dialog(pid, q):
    title = st.text_input("Subject *", value=q["title"], max_chars=120, key=f"pe_t_{q['id']}")
    body = st.text_area("Message *", value=q["body"], max_chars=2000, height=150, key=f"pe_b_{q['id']}")
    st.caption("Possible until the School Administration reads it. They see that it was edited.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"pe_c_{q['id']}"):
        st.rerun()
    if b2.button(":material/save: Save changes", type="primary", use_container_width=True, key=f"pe_s_{q['id']}"):
        try:
            if q.get("kind") == "teacher":
                parent_edit_message(pid, q["msg_id"], title, body)  # only until the teacher has read it
            else:
                edit_admin_message("parent", pid, q["id"], title, body)
            st.session_state["parent_msg"] = "Your message was updated."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Delete my message")
def delete_dialog(pid, q):
    st.markdown(f"**Are you sure you want to delete “{html.escape(q['title'])}”?**")
    st.caption("It disappears for you and for the School Administration. This cannot be undone.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"pd_c_{q['id']}"):
        st.rerun()
    if b2.button(":material/delete: Delete", type="primary", use_container_width=True, key=f"pd_d_{q['id']}"):
        try:
            if q.get("kind") == "teacher":
                parent_delete_message(pid, q["msg_id"])
            else:
                delete_admin_message("parent", pid, q["id"])
            st.session_state["parent_msg"] = "Your message was deleted."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def messages_page(pid, replies, from_teachers=()):
    page_title("Messages", "message")
    a, b, c = st.columns([2.2, 1.6, 1.4], vertical_alignment="center")
    a.caption("Write to the School Administration or to your child's teachers and read their answers. Never write "
              "passwords or survey answers.")
    with c, st.container(key="vm_green_btn2"):  # 13 Dec
        if st.button(":material/school: Write to the Teacher", type="primary", use_container_width=True, key="p_new_te"):
            for k in ("pt_who", "pt_title", "pt_body"):  # a new, empty window
                st.session_state.pop(k, None)
            st.session_state["pt_done"] = False
            write_teacher_dialog(pid)
    with b, st.container(key="vm_green_btn"):
        if st.button(":material/edit: Write to the School Administration", type="primary", use_container_width=True,
                     key="p_new_ad"):
            for k in ("pw_title", "pw_body"):
                st.session_state.pop(k, None)
            st.session_state["pw_done"] = False
            write_admin_dialog(pid)
    mine = my_admin_messages("parent", pid)
    convs = []
    for q in mine:  # one row per message I wrote; answered ones are conversations
        ans = [r for r in replies if r.get("related_id") == q["id"]]
        convs.append({**q, "admin_read": bool(q["is_read"]), "answers": len(ans),
                      "is_read": all(r["is_read"] for r in ans) if ans else True,
                      "last": max([r["created_at"] for r in ans] + [q["created_at"]])})
    answered = [t for t in convs if t["answers"]]
    answered += [{**m, "id": f"tm{m['id']}", "msg_id": m["id"], "kind": "teacher", "last": m["created_at"],
                  "answers": 1} for m in from_teachers]  # messages from my child's teachers
    unread = sum(1 for t in answered if not t["is_read"])
    status_tabs([("All", len(answered), "navy"), ("Unread", unread, "blue"), ("Read", len(answered) - unread, "grey")])
    inbox = [t for t in answered if not t["is_read"] or _today(t["last"])]
    mode = inbox_or_history("pmv", len(inbox), len(answered), extra=("sent", f":material/send: Sent Messages ({len(mine)})"))
    with st.container(border=True):
        f = st.columns([2.2, 1.2, 1.2] if mode != "inbox" else [1])
        q = f[0].text_input("Search", placeholder="Subject…", key=f"pmv_q_{mode}")
        if mode != "inbox":
            period, order = history_filters(f[1], f[2], f"pmv_{mode}")
    if mode == "sent":
        to_teachers = [{**m, "id": f"st{m['id']}", "msg_id": m["id"], "kind": "teacher", "answers": 0,
                        "admin_read": bool(m["is_read"])} for m in parent_sent_messages(pid)]
        rows = sort_rows([t for t in convs + to_teachers if in_period(t["created_at"], period) and
                          (not q or q.lower() in t["title"].lower())], "created_at", order)

        def actions(t, cols):
            locked = bool(t.get("deleted") or t["admin_read"])  # only until the school has read it
            why = "Locked: the School Administration has read it" if locked else None
            if t.get("kind") == "teacher":
                why = "Locked: the teacher has read it" if locked else None
            if cols[0].button(":material/edit:", key=f"psent_e_{t['id']}", help=why or "Edit", disabled=locked):
                edit_dialog(pid, t)
            if cols[1].button(":material/delete:", key=f"psent_d_{t['id']}", help=why or "Delete", disabled=locked):
                delete_dialog(pid, t)

        with st.container(border=True):
            st.markdown(_h("send", "Messages I sent"), unsafe_allow_html=True)
            _table("psent", rows, ["Subject", "Type", "Sent to", "Sent", "Status"],
                   lambda t: [f"<b>{html.escape(t['title'])}</b>",
                              badge("TO A TEACHER", "purple") if t.get("kind") == "teacher" else badge("TO THE SCHOOL", "grey"),
                              _small(t.get("batch_label") if t.get("kind") == "teacher" else "School Administration"),
                              _small(t["created_at"][:16]),
                              badge("✕ DELETED", "grey") if t.get("kind") == "teacher" and t.get("deleted") else
                              badge("✕ CLOSED BY ADMIN", "grey") if t.get("deleted") == 2 else
                              badge("↩ ANSWERED", "grey") if t["answers"] else
                              badge("✓ READ", "grey") if t["admin_read"] else badge("● NOT READ YET", "blue")],
                   lambda t: sent_teacher_dialog(t) if t.get("kind") == "teacher" else conversation_dialog(pid, t, replies),
                   "You have not written to the school or a teacher yet.", extra=actions)
        return
    rows = inbox if mode == "inbox" else [t for t in answered if in_period(t["last"], period)]
    if q:
        rows = [t for t in rows if q.lower() in t["title"].lower()]
    rows = sort_rows(rows, "last", order if mode == "history" else "Newest first")
    with st.container(border=True):
        st.markdown(_h("bell" if mode == "inbox" else "clock",
                       "Messages inbox" if mode == "inbox" else "History of messages"), unsafe_allow_html=True)
        _table("pmsg", rows, ["Subject", "Type", "Sent by", "Received", "Status"],
               lambda t: [_subject_cell(t), badge("FROM A TEACHER", "purple") if t.get("kind") == "teacher" else
                          badge("REPLY · ADMIN", "blue"), _small(t.get("sender") if t.get("kind") == "teacher"
                                                                 else "School Admin"),
                          _small(t["last"][:16]), _status_badge(t["is_read"], t if t.get("kind") == "teacher" else None)],
               lambda t: teacher_msg_dialog(pid, t) if t.get("kind") == "teacher" else conversation_dialog(pid, t, replies),
               "No answers from the school yet." if not answered else "No new messages today. Older messages are in "
               "History." if mode == "inbox" and not q else "No messages match these filters.",
               extra=lambda t, cols: _inbox_actions(pid, t, cols, replies), icons=4,
               widths=[2.3, 1.4, 1.5, 1.15, 1.1, 1.75])


def _inbox_actions(pid, t, cols, replies):
    """13 Dec: the same icons and rules as the other panels: ✉ answer, ✏️ edit (only my own text and only until it
    was read), 🗑 delete (removes the received message from MY list only)."""
    teacher = t.get("kind") == "teacher"
    if cols[0].button(":material/mail:", key=f"pmsg_r_{t['id']}",
                      help="Answer the teacher" if teacher else "Write to the School Administration again"):
        subject = f"Re: {t['title']}"[:120]
        if teacher:
            st.session_state.pop("pt_body", None)
            st.session_state["pt_done"] = False
            write_teacher_dialog(pid, t.get("sender_id"), subject)
        else:
            st.session_state.pop("pw_body", None)
            st.session_state["pw_done"] = False
            write_admin_dialog(pid, subject)
    why = ("Only the teacher who wrote it can change it" if teacher else
           "Locked: the School Administration has read it" if t.get("admin_read") else None)
    if cols[1].button(":material/edit:", key=f"pmsg_e_{t['id']}", help=why or "Edit", disabled=bool(why)):
        edit_dialog(pid, t)
    if cols[2].button(":material/delete:", key=f"pmsg_d_{t['id']}", help="Delete from my messages"):
        hide_dialog(pid, t, replies)


@st.dialog("Delete message")
def hide_dialog(pid, t, replies):
    st.markdown(f"**Delete “{html.escape(t['title'])}” from your messages?**")
    st.caption("It disappears from your list only. The sender's copy does not change. This cannot be undone.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"ph_c_{t['id']}"):
        st.rerun()
    if b2.button(":material/delete: Delete", type="primary", use_container_width=True, key=f"ph_d_{t['id']}"):
        try:
            ids = [t["msg_id"]] if t.get("kind") == "teacher" else [r["id"] for r in replies
                                                                     if r.get("related_id") == t["id"]]
            for mid in ids:
                hide_received_message("parent", pid, mid)  # only messages addressed to me (server check)
            st.session_state["parent_msg"] = "The message was deleted from your list."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


# ---------------- My Account ----------------
@st.dialog("Request a new password")
def password_dialog(username):
    st.markdown("**Send a password request to the School Administration?**")
    st.caption("The school makes a new password and gives it to you. Your current password works until then. "
               "You get a notification about every decision.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="ppw_c"):
        st.rerun()
    if b2.button("Send request", type="primary", use_container_width=True, key="ppw_ok"):
        request_password("parent", username)
        st.session_state["parent_msg"] = "Your password request was sent to the School Administration."
        st.rerun()


def account_page(me):
    page_title("My Account", "users")
    left, right = st.columns([1.3, 1], gap="large")
    with left, st.container(border=True):
        st.markdown(_h("users", "My information"), unsafe_allow_html=True)
        kids = children_of(int(me["id"]))
        st.markdown(overview_boxes(extra=[("First name", me["first_name"]), ("Last name", me["last_name"]),
                                          ("Username", me["username"]), ("Relation", me["relation"] or "Parent"),
                                          ("Email", me["email"] or None),
                                          ("Children", ", ".join(f"{k['first_name']} {k['last_name']} ({k['class']})"
                                                                 for k in kids) or None)]), unsafe_allow_html=True)
        st.caption("Your details and linked children are managed by the School Administration. To change something, "
                   "write to them in Messages.")
    with right, st.container(border=True):
        st.markdown(_h("key", "Password"), unsafe_allow_html=True)
        st.caption("For your security, only the School Administration can set a new password.")
        if st.button(":material/key: Request a new password", type="primary", use_container_width=True, key="p_pw"):
            password_dialog(me["username"])
