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

from app_pages.common import forgot_password_box, messages_box
from utils.storage import (
    NotYourChild, children_of, parent_child_info, parent_child_surveys, parent_class_overview,
    parent_support_plans, set_parent_email_notifications,
)
from utils.styles import (plural,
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
    st.markdown("### 👪 Parent Login")
    st.caption("Use the username and password given to you by the school. "
               "Parent accounts are created only by the school Admin.")
    with st.form("parent_login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        ok = st.form_submit_button("Log in")
    if ok:
        row = _find_parent(username.strip().lower())
        if row is None or not check_password(password, row["password_hash"]):
            st.error("Wrong username or password.")
        elif row["active"] != 1:
            st.error("This account has been disabled. Please contact the school administration.")
        else:
            st.session_state["parent_user"] = row["username"]
            st.session_state["parent_version"] = row["session_version"]
            st.rerun()
    forgot_password_box("parent")


PARENT_MENU = {"Dashboard": "📊", "Surveys": "📝", "Class Overview": "🏫", "Support Plans": "🎯",
               "Notifications": "🔔", "Settings": "⚙️"}


def _parent_menu():
    current = st.session_state.get("parent_page", "Dashboard")
    menu_title("MY CHILD")
    for page, icon in PARENT_MENU.items():
        if st.sidebar.button(f"{icon}  {page}", key=f"pmenu_{page}", use_container_width=True,
                             type="primary" if page == current else "secondary"):
            st.session_state["parent_page"] = page
            st.rerun()
    return current


def _nice(deadline):
    try:
        return datetime.strptime(deadline, "%Y-%m-%d %H:%M").strftime("%d %b %Y, %H:%M")
    except (ValueError, TypeError):
        return "No deadline"


def parent_page():
    me = _logged_in_parent()
    if me is None:
        parent_login()
        return
    name = f"{me['first_name']} {me['last_name']}"
    page = _parent_menu()
    topbar(page, name)

    kids = children_of(me["id"])
    if not kids:
        welcome_banner(name, "No child is linked to your account yet.")
        st.info("The school Admin has not linked a child to your account yet. Please contact the school.")
        return
    labels = [f"{k['first_name']} {k['last_name']} ({k['class']})" for k in kids]
    pick = 0
    if len(kids) > 1:
        pick = labels.index(st.selectbox("👧 Choose your child", labels, key="parent_child"))
    child_id = kids[pick]["id"]
    try:
        child = parent_child_info(me["id"], child_id)
        surveys = parent_child_surveys(me["id"], child_id)
    except NotYourChild as problem:
        st.error(str(problem))
        return

    now = datetime.now()
    soon = (now + timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    pending = [s for s in surveys if s["state"] == "Pending"]
    completed = [s for s in surveys if s["state"] == "Completed"]
    due_soon = [s for s in pending if s["deadline"] and s["deadline"] <= soon]

    if page == "Dashboard":
        welcome_banner(name, f"Here is how {child['first_name']} is doing with the school surveys.")
        messages_box("parent", me["id"])
        stat_cards([
            (f"{child['first_name']} {child['last_name']}", "Child", "navy", "🎓", f"Class {child['class']}"),
            (child["class_teacher"] or "—", "Class teacher", "blue", "✔", child["academic_year"]),
            (len(pending), "Pending surveys", "orange", "⏳"),
            (len(completed), "Completed surveys", "green", "✅"),
        ])
        answerable = len(completed) + len(pending) + len([s for s in surveys if s["state"] == "Closed"])
        rate = round(len(completed) / answerable * 100) if answerable else 0
        st.markdown(f"#### ✅ {len(completed)} of {plural(answerable, 'survey')} completed ({rate}%)")
        st.progress(rate / 100)
        for s in due_soon:
            st.warning(f"⏰ **{html.escape(s['title'])}** ({html.escape(s['subject'])}): the deadline is approaching "
                       f"({_nice(s['deadline'])}).")
        st.markdown("#### 📅 Open surveys and deadlines")
        upcoming = sorted(pending, key=lambda s: s["deadline"] or "9999")[:6]
        if not upcoming:
            st.success("No open surveys at the moment.")
        for s in upcoming:
            when = f"until {_nice(s['deadline'])}" if s["deadline"] else "no deadline"
            st.markdown(f"- **{html.escape(s['title'])}** · {html.escape(s['subject'])} · {when}")
        st.info("🔒 For privacy, individual answers are not shown. You only see whether a survey was completed.")

    elif page == "Surveys":
        page_title(f"Surveys of {child['first_name']}", "📝")
        status_tabs([("All", len(surveys), "navy"), ("Completed", len(completed), "green"),
                     ("Pending", len(pending), "orange"),
                     ("Closed", len([s for s in surveys if s["state"] == "Closed"]), "grey")])
        f1, f2, _ = st.columns([2, 2, 4])
        subjects = sorted({s["subject"] for s in surveys if s["subject"]})
        subj = f1.selectbox("Subject", ["All subjects"] + subjects, key="ps_subj")
        state = f2.selectbox("Status", ["All", "Completed", "Pending", "Closed"], key="ps_state")
        view = [s for s in surveys if (subj == "All subjects" or s["subject"] == subj)
                and (state == "All" or s["state"] == state)]
        colours = {"Completed": "green", "Pending": "orange", "Closed": "grey"}
        rows = "".join(
            f"<tr><td><b>{html.escape(s['title'])}</b></td><td>{html.escape(s['subject'])}</td>"
            f"<td>{html.escape(s['teacher'] or '—')}</td><td>{_nice(s['deadline'])}</td>"
            f"<td>{badge(s['state'].upper(), colours[s['state']])}"
            f"{' ⏰' if s in due_soon else ''}</td></tr>" for s in view)
        st.markdown(f'<table class="vm-table"><tr><th>Survey</th><th>Subject</th><th>Teacher</th>'
                    f'<th>Deadline</th><th>Status</th></tr>{rows}</table>', unsafe_allow_html=True)
        if not view:
            st.info("No surveys match these filters.")
        st.caption("Questions and answers are never shown to parents. Closed = the survey ended without an answer.")

    elif page == "Class Overview":
        page_title(f"Class {child['class']} overview", "🏫")
        st.caption("Grouped results of the whole class. No individual data. "
                   "With fewer than 5 responses the result is hidden to protect the students.")
        overview = parent_class_overview(me["id"], child_id)
        if not overview:
            st.info("No results for this class yet.")
        for o in overview:
            st.markdown(f"**{html.escape(o['subject'])} · Class {html.escape(child['class'])}** "
                        f"<span style='color:#6B7488'>({plural(o['responses'], 'response')})</span>", unsafe_allow_html=True)
            if o["hidden"]:
                st.info("🔒 Not enough responses.")
                continue
            fig = go.Figure()
            for label, colour in (("Fully understood", GREEN), ("Partially", ORANGE), ("Did not understand", RED)):
                fig.add_trace(go.Bar(y=[o["subject"]], x=[o[label]], name=label, orientation="h",
                                     marker_color=colour, text=f"{o[label]}%", textposition="inside"))
            fig.update_layout(barmode="stack", height=130, margin=dict(t=10, b=10, l=10, r=10),
                              xaxis=dict(range=[0, 100], visible=False), yaxis=dict(visible=False),
                              legend=dict(orientation="h", y=-0.3, traceorder="normal"),
                              paper_bgcolor="rgba(0,0,0,0)",
                              plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False},
                            key=f"pov_{o['subject']}")

    elif page == "Support Plans":
        page_title("Support plans", "🎯")
        st.caption("What the teachers plan for your child's class after reading the anonymous feedback.")
        plans = parent_support_plans(me["id"], child_id)
        if not plans:
            st.info("No support plans have been shared yet.")
        for p in plans:
            with st.container(border=True):
                st.markdown(f"{badge(p['subject'] or 'Plan', 'purple')} · "
                            f"<span style='color:#6B7488;font-size:0.8rem'>{p['created_at'][:10]}</span>",
                            unsafe_allow_html=True)
                st.write(p["text"])

    elif page == "Notifications":
        page_title("Notifications", "🔔")
        messages_box("parent", me["id"])
        notes = [f"⏰ **{html.escape(s['title'])}** ({html.escape(s['subject'])}) closes within 24 hours "
                 f"and is still pending." for s in due_soon]
        notes += [f"📝 New survey for {html.escape(child['first_name'])}: **{html.escape(s['title'])}** "
                  f"({html.escape(s['subject'])})" for s in pending if s not in due_soon][:5]
        plans = parent_support_plans(me["id"], child_id)
        if plans:
            notes.append(f"🎯 {len(plans)} support plan(s) shared with parents. See Support Plans.")
        if not notes:
            st.success("No new notifications.")
        for n in notes:
            st.markdown(n)
        st.caption("Notifications never contain answers. Email reminders follow your Settings.")

    else:  # Settings
        page_title("Settings", "⚙️")
        with st.container(border=True):
            st.markdown("**👤 Profile**")
            st.write(f"Name: {name}")
            st.write(f"Relation: {me['relation'] or 'Parent'}")
            st.write(f"Email: {me['email'] or '—'}")
            st.write(f"Username: {me['username']}")
            st.caption("To change these details, please contact the school Admin.")
        with st.container(border=True):
            st.markdown("**🔔 Email notifications**")
            on = st.toggle("Send me emails about new surveys and deadlines",
                           value=bool(me["email_notifications"]), key="parent_mail_toggle")
            if on != bool(me["email_notifications"]):
                set_parent_email_notifications(me["id"], on)
                st.rerun()
        with st.container(border=True):
            st.markdown("**🌐 Language**")
            st.selectbox("Language", ["English"], key="parent_lang", disabled=True)
        with st.container(border=True):
            st.markdown("**🔑 Password**")
            st.caption("Only the school Admin can change passwords. Use 'Forgot your password?' "
                       "on the login page, or contact the school.")
