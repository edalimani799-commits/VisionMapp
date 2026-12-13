"""
VisionMap AI – Admin: Notification Center (7 Dec).

Three workspaces, one at a time:  Teacher Reports | Help Requests | Password Requests
(Surveys Activity was removed on 8 Dec; messages are in the Messages section.)
  - every number comes from the database (utils/notifications.py)
  - a new password is shown once to the Admin and is NEVER written into a message
  - help requests show the student's request only, never survey answers
  - messages go into the one Notifications box of students, teachers and parents
"""
import html
from datetime import date, datetime, timedelta

import pandas as pd
import streamlit as st

from utils.config import CLASSES
from utils.exports import export_buttons, paginate
from utils.notifications import (
    AI_REPORT, HELP_CATEGORIES, HELP_STATUSES, MESSAGE_CATEGORIES, send_teacher_report,
    teacher_report_rows, PRIORITIES, approve_password_request, batch_recipients,
    help_requests, is_answered, latest_shared_insights, linked_answers, mark_report_reviewed, message_history, password_requests, pending_students, recipients, send_messages,
    set_password_request_status, survey_activity, update_help_request,
)
from utils.storage import NotAllowed, all_accounts
from utils.styles import BLUE, GREEN, NAVY, ORANGE, PURPLE, RED, _html, badge, overview_boxes, page_title, plural, stat_cards, svg_icon

PW_BADGE = {"pending": ("● PENDING", "blue"), "approved": ("◐ APPROVED", "blue"), "rejected": ("✕ REJECTED", "grey"),
            "completed": ("✓ COMPLETED", "grey")}  # blue = still open, grey = finished (text + sign, never colour only)
HELP_BADGE = {"new": ("● NEW", "blue"), "in_progress": ("◐ IN PROGRESS", "blue"),
              "resolved": ("✓ RESOLVED", "grey"),
              "closed": ("✕ CLOSED", "grey")}  # same blue/grey as the people tables
HELP_LABEL = {"new": "New", "in_progress": "In Progress", "resolved": "Resolved",
              "closed": "Closed"}
PRIO_BADGE = {"High": "red", "Normal": "blue", "Low": "grey"}
ROLE_BADGE = {"student": "blue", "teacher": "purple", "parent": "pink"}
SURVEY_BADGE = {"published": ("ACTIVE", "green"), "closed": ("CLOSED", "grey"), "archived": ("ARCHIVED", "dark")}
REPORT_BADGE = {"too_few": ("UNDER 5 RESPONSES", "grey"), "not_analysed": ("⏳ ANALYSIS PENDING", "grey"),
                "ready": ("● READY TO REVIEW", "blue"), "reviewed": ("👁 REVIEWED", "blue"),
                "sent": ("➤ SENT TO TEACHER", "blue"), "read": ("✓ READ BY TEACHER", "grey")}
# 8 Dec: every status changes by itself: pending -> ready (AI done) -> reviewed (Admin opened it) -> sent -> read
TABS = ["reports", "help", "pw"]  # Surveys Activity removed (8 Dec): participation is on the Dashboard and Analytics

CSS = _html(f"""
<style>
.st-key-nc_tab [data-testid="stButtonGroup"] {{ display:flex; flex-wrap:nowrap; overflow-x:auto; gap:0;
  border-bottom:2px solid #E3E7EF; width:100%; padding-bottom:0; scrollbar-width:thin; }}
.st-key-nc_tab [data-testid="stButtonGroup"] button {{ border:none !important; background:transparent !important;
  border-radius:0 !important; padding:10px 18px !important; white-space:nowrap; color:#5B6478 !important;
  font-weight:700; box-shadow:none !important; border-bottom:3px solid transparent !important; margin-bottom:-2px; }}
.st-key-nc_tab [data-testid="stButtonGroup"] button[aria-checked="true"] {{ color:{PURPLE} !important;
  border-bottom:3px solid {PURPLE} !important; }}
.st-key-nc_tab [data-testid="stButtonGroup"] button:hover {{ color:{NAVY} !important; background:#F4F1FB !important; }}
.vm-pill.pink {{ background:#FCE4F1; color:#B0236B; }}
.vm-nc-id {{ font-family:ui-monospace,Menlo,monospace; font-size:.8rem; color:#5B6478; font-weight:700; }}
.vm-nc-desc {{ font-size:.84rem; color:#3B4457; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical;
  overflow:hidden; }}
.vm-nc-card {{ border:1px solid #E3E7EF; border-radius:14px; padding:12px 14px; background:#FAFBFD; margin-bottom:8px; }}
.vm-nc-card b {{ color:{NAVY}; }}
.vm-nc-alert {{ display:flex; gap:10px; align-items:flex-start; border-radius:12px; padding:10px 12px; margin-bottom:8px;
  font-size:.88rem; line-height:1.4; }}
.vm-nc-alert.good {{ background:#E9F7EE; border-left:4px solid {GREEN}; }}
.vm-nc-alert.warn {{ background:#FFF4E5; border-left:4px solid {ORANGE}; }}
.vm-nc-alert.bad {{ background:#FDECEC; border-left:4px solid {RED}; }}
.vm-nc-alert.info {{ background:#EEF3FE; border-left:4px solid {BLUE}; }}
.vm-nc-bar {{ height:8px; border-radius:6px; background:#E9ECF3; overflow:hidden; margin-top:4px; }}
.vm-nc-bar span {{ display:block; height:100%; border-radius:6px; }}
.vm-nc-ai {{ background:linear-gradient(135deg,#F4F0FF,#EEF4FF); border:1px solid #DCD3FA; border-radius:16px;
  padding:14px 18px; }}
.vm-nc-ai h4 {{ margin:0 0 6px 0; color:{PURPLE}; display:flex; gap:8px; align-items:center; }}
.vm-nc-full {{ white-space:pre-wrap; background:#F7F8FB; border:1px solid #E3E7EF; border-radius:12px; padding:12px 14px;
  font-size:.92rem; color:#172033; }}
.vm-kv {{ display:grid; grid-template-columns:repeat(2,1fr); gap:8px; margin-bottom:10px; }}
.vm-kv div {{ border:1px solid #E3E7EF; border-radius:12px; padding:8px 12px; background:#FAFBFD; }}
.vm-kv span {{ display:block; font-size:.68rem; color:#6B7489; text-transform:uppercase; letter-spacing:.5px; font-weight:700; }}
.vm-kv b {{ font-size:.9rem; color:#172033; word-break:break-word; }}
</style>
""")


def question_and_answers(question, corner, answers, empty="No answer yet."):
    """The same chat-style window part in every panel: the question with its status in the top-right corner,
    then every answer oldest first; "Edited" / "Read" at the bottom of each box (like WhatsApp)."""
    st.markdown(f"<div class='vm-desc vm-qbox'><span class='vm-corner'>{corner}</span>{html.escape(question)}</div>",
                unsafe_allow_html=True)
    answers = sorted([a for a in answers if not str(a.get("title", "")).startswith("Status update:")],
                     key=lambda a: a["created_at"])
    st.markdown("**Answers**")
    if not answers:
        st.caption(empty)
    for r in answers:
        who = f"{r.get('sender') or 'School Admin'} ({'Teacher' if r.get('sender_role') == 'teacher' else 'School Administrator'})"
        foot = " · ".join(x for x in [f"✎ Edited {str(r['edited_at'])[11:16]}" if r.get("edited_at") else "",
                                      "✓ Read" if r.get("is_read") else "Not read yet"] if x)
        st.markdown(f"<div class='vm-msg unread'><div class='top'><span><b>{html.escape(who)}</b></span>"
                    f"<span>{r['created_at'][:16]}</span></div><div class='pv' style='white-space:pre-wrap'>"
                    f"{html.escape(r['body'])}</div><div class='ft'>{foot}</div></div>", unsafe_allow_html=True)


def _guard():
    if not st.session_state.get("host_ok"):
        st.error("Only the Admin can open this page.")
        st.stop()


def _flash():
    if st.session_state.get("nc_msg"):
        kind, text = st.session_state.pop("nc_msg")
        st.session_state.pop("nc_sent_keys", None)  # the window was closed: the next one may send again
        if kind == "ok":
            st.toast(text, icon=":material/check_circle:")
        (st.success if kind == "ok" else st.error)(text)


def _kv(pairs):
    return "<div class='vm-kv'>" + "".join(
        f"<div><span>{html.escape(k)}</span><b>{html.escape(str(v) if v not in (None, '') else '—')}</b></div>"
        for k, v in pairs) + "</div>"


def _head(key, widths, names):
    with st.container(key=f"vm_thead_{key}"):
        for col, name in zip(st.columns(widths), names):
            col.markdown(f"**{name.upper()}**")


from utils.inbox_view import (ORDERS, PERIODS, apply_history, history_filters, in_period,  # noqa: E402
                              inbox_or_history, is_today)

def _bar(pct):
    colour = GREEN if pct >= 75 else ORANGE if pct >= 40 else RED
    return (f"<b>{pct}%</b><div class='vm-nc-bar'><span style='width:{min(pct, 100)}%;background:{colour}'></span>"
            "</div>")


# =====================================================================
#  MESSAGE WINDOW (used by every workspace)
# =====================================================================
def _compose(people, label, subject, category, key, after=None, note="", related=None):
    """Subject + message for a fixed list of people. `after` runs only when the messages were really saved."""
    st.markdown(f"**To:** {html.escape(label)} &nbsp;{badge(plural(len(people), 'recipient').upper(), 'blue')}",
                unsafe_allow_html=True)
    if note:
        st.caption(note)
    c1, c2 = st.columns(2)
    cat = c1.selectbox("Category", MESSAGE_CATEGORIES, index=MESSAGE_CATEGORIES.index(category), key=f"{key}_cat")
    prio = c2.selectbox("Priority", PRIORITIES, index=1, key=f"{key}_prio")
    title = st.text_input("Subject *", value=subject, max_chars=120, key=f"{key}_title")
    body = st.text_area("Message *", max_chars=2000, height=150, key=f"{key}_body",
                        placeholder="Write your message…")
    st.caption("🔒 Never write a password or survey answers in a message. It appears in the person's Notifications.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"{key}_cancel"):
        st.rerun()
    done = st.session_state.setdefault("nc_sent_keys", set())
    if b2.button(":material/send: Send message", type="primary", use_container_width=True, key=f"{key}_send",
                 disabled=not people or key in done):
        if key in done:  # a double click never sends twice
            return
        try:
            n = send_messages(people, label, title, body, cat, prio, related=related)
            done.add(key)
            if after:
                after()
            st.session_state["nc_msg"] = ("ok", f"Message sent to {plural(n, 'person')}.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Send message", width="large")
def message_dialog(people, label, subject, category, key, after=None, note="", related=None):
    _guard()
    _compose(people, label, subject, category, key, after, note, related)


# =====================================================================
#  1. PASSWORD REQUESTS
# =====================================================================
@st.dialog("Password request", width="large")
def pw_overview_dialog(r):
    _guard()
    text, colour = PW_BADGE[r["status"]]
    st.markdown(f"**{html.escape(r['name'])}** &nbsp;{badge(r['role'].upper(), ROLE_BADGE[r['role']])} "
                f"{badge(text, colour)}", unsafe_allow_html=True)
    st.markdown(_kv([("Username", r["username"]),
                     ("Role", r["role"].title()), ("Class", r["class"]),
                     ("Requested", str(r["created_at"])[:16]),
                     ("Last change", str(r["updated_at"])[:16] if isinstance(r.get("updated_at"), str) else "—")]),
                unsafe_allow_html=True)
    st.caption({"pending": "Waiting for you. Approve creates a new password; Reject closes the request.",
                "approved": "A new password was created. Give it to the person, then mark the request as completed.",
                "rejected": "This request was rejected. No password was changed.",
                "completed": "Done. The person has the new password."}[r["status"]])


@st.dialog("Approve password request", width="large")
def pw_approve_dialog(r):
    _guard()
    key = f"pw_new_{r['id']}"
    if st.session_state.get(key):
        name, user, password = st.session_state[key]
        st.success(f"A new password for {name} was created. It is shown only now.")
        st.markdown(f"**Username:** `{user}`")
        st.code(password, language=None)
        st.caption("Give it to the person in school or by phone. It is also kept in the encrypted password safe. "
                   "The message below tells them where to get it, it never contains the password.")
        people = [(r["role"], r["person_id"])]
        with st.expander(":material/send: Tell the person (without the password)", expanded=True):
            _compose(people, name, "Your password was reset",
                     "Password Request Response", f"pwa_{r['id']}",
                     after=lambda: set_password_request_status(r["id"], "completed", notify=False),  # told -> Completed
                     note="Suggested text: Your password was reset. Please collect your new password from the school "
                          "administrator.", related=("password", r["id"]))
        if st.button("Done", key=f"pw_done_{r['id']}", use_container_width=True):
            st.session_state.pop(key, None)
            st.rerun()
        return
    st.markdown(f"**Are you sure you want to approve the request of {html.escape(r['name'])}?**")
    st.caption("A new random password is created at once. The old password stops working and open logins end.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key=f"pwap_c_{r['id']}"):
        st.rerun()
    if c2.button(":material/key: Approve & reset password", type="primary", use_container_width=True,
                 key=f"pwap_ok_{r['id']}"):
        try:
            st.session_state[key] = approve_password_request(r["id"])
            st.rerun(scope="fragment")
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Reject password request")
def pw_reject_dialog(r):
    _guard()
    st.markdown(f"**Are you sure you want to reject the request of {html.escape(r['name'])}?**")
    st.caption("The password does not change. You can tell the person why in a message.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key=f"pwrj_c_{r['id']}"):
        st.rerun()
    if c2.button("Reject", type="primary", use_container_width=True, key=f"pwrj_ok_{r['id']}"):
        try:
            set_password_request_status(r["id"], "rejected")
            st.session_state["nc_msg"] = ("ok", f"The request of {r['name']} was rejected.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def _password_panel():
    reqs = pd.DataFrame(password_requests(), columns=["id", "role", "username", "created_at", "status", "updated_at",
                                                      "person_id", "name", "class"])
    n = reqs["status"].value_counts().to_dict() if len(reqs) else {}
    stat_cards([(len(reqs), "Total requests", "navy", "key"), (n.get("pending", 0), "Pending", "orange", "clock"),
                (n.get("approved", 0), "Approved", "blue", "check"),
                (n.get("completed", 0), "Completed", "green", "check", f"{n.get('rejected', 0)} rejected")])
    # Inbox: today's requests + the ones that still need you (Pending, or Approved but the person not told yet)
    waiting = reqs["status"].isin(["pending", "approved"]) | is_today(reqs["created_at"]) if len(reqs) else []
    mode = inbox_or_history("pw", int(sum(waiting)) if len(reqs) else 0, len(reqs))
    with st.container(border=True):
        f = st.columns([2.2, 1.2, 1.3, 1.3] if mode == "history" else [2.2, 1.2, 2.6])
        q = f[0].text_input("Search", placeholder="Name or username…", key="pw_q")
        role = f[1].selectbox("Role", ["All", "Student", "Teacher", "Parent"], key="pw_role")
        if mode == "history":
            period, order = history_filters(f[2], f[3], "pw")
    view = reqs[waiting] if mode == "inbox" and len(reqs) else reqs.copy()
    if q and len(view):
        view = view[(view["name"] + " " + view["username"]).str.contains(q, case=False, regex=False)]
    if role != "All":
        view = view[view["role"] == role.lower()]
    if mode == "history":
        view = apply_history(view, "created_at", period, order)
    if reqs.empty:
        st.info("No password requests yet. They appear here when someone presses “Forgot your password?”.")
        return
    if mode == "inbox" and view.empty:
        st.success("Nothing waits for you here. Older requests are in History.")
        return
    export_buttons(pd.DataFrame({
        "Name": view["name"], "Role": view["role"].str.title(),
        "Username": view["username"], "Class": view["class"], "Requested": view["created_at"].str[:16],
        "Status": view["status"].str.title()}), "Password requests", "nc_pw")
    page = paginate(view, "nc_pw")
    w = [1.9, 0.95, 1.45, 0.75, 1.35, 1.1, 2.3]
    _head("nc_pw", w, ["User name", "Role", "Username", "Class", "Request date", "Status", "Actions"])
    if page.empty:
        st.info("No requests match these filters.")
    for _, r in page.iterrows():
        r = r.to_dict()
        r["id"] = int(r["id"])
        with st.container(key=f"vm_row_ncpw_{r['id']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(r['name'])}</b>", unsafe_allow_html=True)
            c[1].markdown(badge(r["role"].upper(), ROLE_BADGE[r["role"]]), unsafe_allow_html=True)
            c[2].markdown(f"<span class='vm-nc-id'>{html.escape(r['username'])}</span>", unsafe_allow_html=True)
            c[3].markdown(html.escape(r["class"] or "—"))
            c[4].markdown(f"<span style='font-size:.85rem'>{r['created_at'][:16]}</span>", unsafe_allow_html=True)
            c[5].markdown(badge(*PW_BADGE[r["status"]]), unsafe_allow_html=True)
            a = c[6].columns(5)
            alive = r["person_id"] is not None and not pd.isna(r["person_id"])
            if alive:
                r["person_id"] = int(r["person_id"])
            if a[0].button(":material/visibility:", key=f"pwo_{r['id']}", help="Overview"):
                pw_overview_dialog(r)
            if a[1].button(":material/check:", key=f"pwa_{r['id']}", help="Approve (new password)",
                           disabled=r["status"] != "pending" or not alive):
                pw_approve_dialog(r)
            if a[2].button(":material/block:", key=f"pwr_{r['id']}", help="Reject",
                           disabled=r["status"] != "pending"):
                pw_reject_dialog(r)
            if a[3].button(":material/mail:", key=f"pwm_{r['id']}", help="Send message", disabled=not alive):
                message_dialog([(r["role"], r["person_id"])], r["name"], "About your password request",
                               "Password Request Response", f"pwmsg_{r['id']}",
                               after=(lambda rid=r["id"]: set_password_request_status(rid, "completed", notify=False))
                               if r["status"] == "approved" else None)  # told about the new password -> Completed
            if a[4].button(":material/task_alt:", key=f"pwc_{r['id']}", help="Mark as completed",
                           disabled=r["status"] != "approved"):
                try:
                    set_password_request_status(r["id"], "completed")
                    st.session_state["nc_msg"] = ("ok", f"The request of {r['name']} is completed.")
                    st.rerun()
                except NotAllowed as problem:
                    st.error(str(problem))
    st.caption("Approve creates a new password that is shown once to you. Passwords are never written into messages.")


# =====================================================================
#  2. HELP REQUESTS
# =====================================================================
@st.dialog("Help request", width="large")
def help_dialog(h):
    _guard()
    # the same window layout as the Student panel: title + badge, facts, the question, the answers
    if h["status"] == "new" and h.get("to_role") == "admin":  # 8 Dec: opened by the Admin = In Progress
        try:
            update_help_request(h["id"], "in_progress")
            h["status"] = "in_progress"
        except NotAllowed:
            pass
    text, colour = HELP_BADGE[h["status"]]
    answers = linked_answers("help", h["id"])
    edited = h.get("edited_at") and str(h["edited_at"]) not in ("", "nan", "None")
    st.markdown(f"**{html.escape(h['title'] or h['category'])}** &nbsp;{badge(text, colour)}"
                + (f" &nbsp;{badge('✎ EDITED BY THE STUDENT', 'grey')}" if edited else ""),
                unsafe_allow_html=True)  # 8 Dec: the Edited mark lives in the window, not in the table
    st.markdown(overview_boxes(sender=f"{h['student']} · {h['class']}", sent_to=h.get("sent_to", ""),
                               received=h["created_on"], updated_at=h.get("updated_at"), category=h["category"],
                               priority=h["priority"], status=HELP_LABEL.get(h["status"]),
                               edited_by=h["student"] if edited else None, edited_at=h.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown("**Student's question**")
    question_and_answers(h["description"] or "No description provided.", badge(text, colour), answers)
    st.caption("🔒 Only the request is shown here. The student's survey answers stay anonymous.")
    st.divider()
    st.markdown("**Update status**")
    c1, c2, c3 = st.columns([1.2, 1.2, 1])
    status = c1.selectbox("Status", HELP_STATUSES, index=HELP_STATUSES.index(h["status"]),
                          format_func=HELP_LABEL.get, key=f"hs_{h['id']}")
    prio = c2.selectbox("Priority", PRIORITIES, index=PRIORITIES.index(h["priority"]), key=f"hp_{h['id']}")
    c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    if c3.button(":material/save: Save", type="primary", use_container_width=True, key=f"hsave_{h['id']}"):
        try:
            update_help_request(h["id"], status, prio)
            st.session_state["nc_msg"] = ("ok", f"The help request of {h['student']} was updated.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))
    st.caption("✓ Answered: each request gets one answer." if is_answered("help", h["id"]) else
               "To answer, use the ✉ icon in the table (one answer per request; the status then becomes Resolved).")


def _help_panel():
    rows = help_requests()
    helps = pd.DataFrame(rows, columns=["id", "student_id", "class_id", "subject_id", "survey_id", "created_on",
                                        "status", "category", "description", "priority", "updated_at", "student",
                                        "username", "class", "subject", "title", "to_role", "teacher", "cancelled",
                                        "edited_at"])
    helps["edited_at"] = helps["edited_at"].fillna("").astype(str)
    helps["sent_to"] = [("Teacher: " + t if r == "teacher" else "School Administrator")
                        for r, t in zip(helps["to_role"], helps["teacher"])]
    mine = helps[(helps["to_role"] == "admin") & (helps["cancelled"] == 0)]
    n = mine["status"].value_counts().to_dict() if len(mine) else {}
    stat_cards([(len(mine), "Requests to the Admin", "navy", "help"), (n.get("new", 0), "New requests", "purple", "bell"),
                (n.get("in_progress", 0), "In progress", "orange", "clock"),
                (n.get("resolved", 0), "Resolved", "green", "check", f"{n.get('closed', 0)} closed")])
    # Inbox: today's requests + the ones still open (New, In Progress). History: everything.
    waiting = (helps["status"].isin(["new", "in_progress"]) | is_today(helps["created_on"])) if len(helps) else []
    mode = inbox_or_history("hr", int(sum(waiting)) if len(helps) else 0, len(helps))
    with st.container(border=True):
        f = st.columns([2, 0.9, 1.5, 1.6, 1.2, 1.2] if mode == "history" else [2, 0.9, 1.5, 1.6])
        q = f[0].text_input("Search", placeholder="Student or text…", key="hr_q")
        to = f[3].selectbox("Sent to", ["School Administrator", "Teachers", "Everyone"], key="hr_to",
                            help="Requests sent to a teacher are answered in the Teacher panel. You can follow them here.")
        cls = f[1].selectbox("Class", ["All"] + CLASSES, key="hr_cls")
        cat = f[2].selectbox("Category", ["All"] + HELP_CATEGORIES, key="hr_cat")
        if mode == "history":
            period, order = history_filters(f[4], f[5], "hr")
    if helps.empty:
        st.info("No help requests yet. Students can ask for help in their panel or after a survey.")
        return
    view = helps[waiting].copy() if mode == "inbox" else helps.copy()
    if to != "Everyone":
        view = view[view["to_role"] == ("admin" if to == "School Administrator" else "teacher")]
    if q:
        view = view[(view["student"] + " " + view["title"] + " " + view["description"])
                    .str.contains(q, case=False, regex=False)]
    if cls != "All":
        view = view[view["class"] == cls]
    if cat != "All":
        view = view[view["category"] == cat]
    if mode == "history":
        view = apply_history(view, "created_on", period, order)
    export_buttons(pd.DataFrame({
        "Student": view["student"], "Class": view["class"], "Category": view["category"],
        "Submitted": view["created_on"], "Priority": view["priority"], "Sent to": view["sent_to"],
        "Status": view["status"].map(HELP_LABEL)}), "Help requests", "nc_help")
    page = paginate(view, "nc_help")
    w = [1.8, 0.7, 1.5, 1.4, 1.0, 0.9, 1.3, 1.9]
    _head("nc_help", w, ["Student", "Class", "Category", "Sent to", "Date", "Priority", "Status", "Actions"])
    if page.empty:
        st.info("No requests match these filters.")
    for _, h in page.iterrows():
        h = h.to_dict()
        h["id"], h["student_id"] = int(h["id"]), int(h["student_id"])
        with st.container(key=f"vm_row_nchelp_{h['id']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(h['student'])}</b>", unsafe_allow_html=True)  # name only, no username
            c[1].markdown(badge(h["class"] or "—", "blue"), unsafe_allow_html=True)
            c[2].markdown(f"<span style='font-size:.84rem'>{html.escape(h['category'])}</span>", unsafe_allow_html=True)
            c[3].markdown(f"<span style='font-size:.84rem'>{html.escape(h['sent_to'])}</span>",
                          unsafe_allow_html=True)  # the text itself opens with the eye icon
            c[4].markdown(f"<span style='font-size:.85rem'>{h['created_on']}</span>", unsafe_allow_html=True)
            c[5].markdown(badge(h["priority"].upper(), PRIO_BADGE[h["priority"]]), unsafe_allow_html=True)
            c[6].markdown(badge(*HELP_BADGE[h["status"]]), unsafe_allow_html=True)  # Edited: shown in the window
            a = c[7].columns(4)
            if a[0].button(":material/visibility:", key=f"hv_{h['id']}", help="View the request / update status"):
                help_dialog(h)
            done = is_answered("help", h["id"])
            if a[1].button(":material/mail:", key=f"hm_{h['id']}",
                           help="Already answered (one answer per request)" if done else
                           "Closed" if h["status"] == "closed" else "Answer the student",
                           disabled=done or h["status"] == "closed"):
                message_dialog([("student", h["student_id"])], h["student"], f"About your help request ({h['category']})",
                               "Help Request Response", f"hmm_{h['id']}", related=("help", h["id"]))
            if a[2].button(":material/task_alt:", key=f"hr_{h['id']}", help="Mark as resolved",
                           disabled=h["status"] in ("resolved", "closed")):
                update_help_request(h["id"], "resolved")
                st.session_state["nc_msg"] = ("ok", f"The help request of {h['student']} was marked as resolved.")
                st.rerun()
            if a[3].button(":material/cancel:", key=f"hc_{h['id']}", help="Close request",
                           disabled=h["status"] == "closed"):
                update_help_request(h["id"], "closed")
                st.session_state["nc_msg"] = ("ok", f"The help request of {h['student']} was closed.")
                st.rerun()


# =====================================================================
#  3. TEACHER REPORTS: AI analysis -> the Admin reviews it -> sent to that survey's teacher only
# =====================================================================
@st.dialog("AI report preview", width="large")
def report_preview_dialog(r, charts=False):
    _guard()
    from app_pages.surveys_admin import CSS as SURVEY_CSS, _insight_cards
    from utils.storage import latest_insights
    st.markdown(f"**{html.escape(r['title'])}** &nbsp;{badge(*REPORT_BADGE[r['state']])}", unsafe_allow_html=True)
    st.markdown(_kv([("Teacher", r["teacher"]), ("Subject", r["subject"]), ("Topic", r["topic"]),
                     ("Classes", r["classes"]), ("Responses", r["responses"]),
                     ("Last updated", (r["analysed_at"] or "")[:16])]), unsafe_allow_html=True)
    info = latest_insights().get(r["survey_id"])
    sent = r["state"] in ("sent", "read")
    if sent:  # 9 Dec: show exactly the version the teacher received (the same record)
        info = latest_shared_insights().get(r["survey_id"]) or info
    if not info:
        st.info("No AI analysis yet.")
    else:
        if r["insight_id"] and r["state"] == "ready":
            mark_report_reviewed(r["insight_id"])  # status becomes "Reviewed" by itself
        if sent:
            st.caption(f"This is the report the teacher received on {str(info.get('shared_at') or '')[:16]}."
                       + (" A newer analysis exists; it is kept here for you and is not sent again."
                          if r.get("insight_id") and r.get("sent_insight_id") and
                          int(r["insight_id"]) != int(r["sent_insight_id"]) else ""))
        st.markdown(SURVEY_CSS, unsafe_allow_html=True)  # the coloured insight cards
        _insight_cards(info["text"])
        st.caption("🔒 Built only from anonymous, grouped answers. The numbers are calculated by the app; the AI "
                   "only explains them. The teacher reads it inside the app (Notifications).")
    if charts:  # Surveys → AI Report: the survey's result charts in the same window
        from app_pages.surveys_admin import survey_result_charts
        survey_result_charts(r["survey_id"])


def send_icon(r, col, key):
    """9 Dec: the ONE Send to Teacher button, used in Teacher Reports AI and in Surveys (same dialog, same backend)."""
    sent = r["state"] in ("sent", "read")
    why = (f"You already sent it to the teacher ({str(r.get('last_shared'))[:16]})" if sent else
           "Not enough responses (at least 5)" if r["state"] == "too_few" else
           "No AI analysis yet" if r["state"] == "not_analysed" else
           "This survey has no teacher" if not r.get("teacher") else
           "Close the survey first, so the teacher gets the final results" if not r.get("closed") else
           "Send to Teacher")
    if col.button(":material/send:", key=key, help=why, disabled=why != "Send to Teacher"):
        report_send_dialog(r)


@st.dialog("Send AI report")
def report_send_dialog(r):
    _guard()
    if r["state"] in ("sent", "read"):
        st.warning(f"You already sent this report to {html.escape(r['teacher'])}. It cannot be sent again.")
        return
    if not r.get("closed"):
        st.warning("Close the survey first, so the teacher gets the final results.")
        return
    st.markdown(f"**Send the AI report of “{html.escape(r['title'])}” to {html.escape(r['teacher'])}?**")
    st.caption("The report appears in the teacher's Notifications. Only this teacher receives it, and it can be "
               "sent only once.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key=f"rs_c_{r['survey_id']}"):
        st.rerun()
    if c2.button(":material/send: Send report", type="primary", use_container_width=True, key=f"rs_ok_{r['survey_id']}"):
        try:
            send_teacher_report(r["survey_id"])
            st.session_state["nc_msg"] = ("ok", f"The AI report of “{r['title']}” was sent to {r['teacher']}.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def _reports_panel():
    from utils.ai import ai_ready
    rows = pd.DataFrame(teacher_report_rows())
    if rows.empty:
        st.info("No published surveys yet. Reports appear here after students answer a survey.")
        return
    for col in ("analysed_at", "classes", "teacher", "topic", "subject", "shared_at"):
        rows[col] = rows[col].fillna("").astype(str)
    rows["insight_id"] = rows["insight_id"].fillna(0).astype(int)
    n = rows["state"].value_counts().to_dict()
    stat_cards([(n.get("ready", 0) + n.get("reviewed", 0), "Ready to review", "purple", "sparkles",
                 f"{n.get('reviewed', 0)} reviewed, not sent yet"),
                (n.get("not_analysed", 0), "Analysis pending", "orange", "clock", "made automatically"),
                (n.get("sent", 0), "Sent to teacher", "blue", "send", "waiting to be read"),
                (n.get("read", 0), "Read by teacher", "green", "check")])
    st.caption("How it works: students answer → the AI analyses the anonymous results → you review the report → "
               "you send it → the teacher reads it and writes an action plan. Each report goes only to the teacher "
               "of that survey.")
    # the date of the last thing that happened to the report: sent, else analysed, else survey created
    rows["when"] = [str(x or y or z) for x, y, z in zip(rows["last_shared"].fillna("").astype(str)
                                                       if "last_shared" in rows else rows["shared_at"],
                                                       rows["analysed_at"], rows["created_at"].astype(str))]
    # Inbox: reports that wait for you (Ready to review / Reviewed) + everything that happened today
    waiting = rows["state"].isin(["ready", "reviewed"]) | is_today(rows["when"])
    mode = inbox_or_history("tr", int(waiting.sum()), len(rows))
    with st.container(border=True):
        f = st.columns([2, 1.4, 1.3, 1.2, 1.2] if mode == "history" else [2, 1.4, 1.3])
        q = f[0].text_input("Search survey", placeholder="Title or topic…", key="tr_q")
        teacher = f[1].selectbox("Teacher", ["All"] + sorted(t for t in rows["teacher"].unique() if t), key="tr_t")
        subj = f[2].selectbox("Subject", ["All"] + sorted(rows["subject"].unique()), key="tr_s")
        if mode == "history":
            period, sort = history_filters(f[3], f[4], "tr")
    view = rows[waiting].copy() if mode == "inbox" else rows.copy()
    if q:
        view = view[(view["title"] + " " + view["topic"]).str.contains(q, case=False, regex=False)]
    if teacher != "All":
        view = view[view["teacher"] == teacher]
    if subj != "All":
        view = view[view["subject"] == subj]
    if mode == "history":
        view = apply_history(view, "when", period, sort)
    else:
        order = {"ready": 0, "reviewed": 1, "not_analysed": 2, "sent": 3, "read": 4, "too_few": 5}
        view = view.assign(o=view["state"].map(order)).sort_values(["o", "created_at"], ascending=[True, False])
    if mode == "inbox" and view.empty:
        st.success("Nothing waits for you here. Older reports are in History.")
    export_buttons(pd.DataFrame({
        "Survey": view["title"], "Teacher": view["teacher"], "Subject": view["subject"], "Classes": view["classes"],
        "Responses": view["responses"], "Report status": view["state"].map(lambda s: REPORT_BADGE[s][0].title())}), "Teacher reports", "nc_tr")
    page = paginate(view, "nc_tr")
    w = [2.4, 1.5, 1.1, 1.1, 0.95, 1.5, 1.1]
    _head("nc_tr", w, ["Survey", "Teacher", "Subject", "Classes", "Responses", "Report status", "Actions"])
    if page.empty:
        st.info("No surveys match these filters.")
    for _, r in page.iterrows():
        r = r.to_dict()
        sid = r["survey_id"]
        with st.container(key=f"vm_row_nctr_{sid}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(r['title'])}</b>", unsafe_allow_html=True)  # title only
            c[1].markdown(f"<span style='font-size:.86rem'>{html.escape(r['teacher'] or '—')}</span>",
                          unsafe_allow_html=True)
            c[2].markdown(f"<span style='font-size:.84rem'>{html.escape(r['subject'])}</span>", unsafe_allow_html=True)
            c[3].markdown(f"<span style='font-size:.84rem'>{html.escape(r['classes'] or '—')}</span>",
                          unsafe_allow_html=True)
            c[4].markdown(f"**{r['responses']}**")
            c[5].markdown(badge(*REPORT_BADGE[r["state"]]), unsafe_allow_html=True)
            a = c[6].columns(2)
            if a[0].button(":material/visibility:", key=f"trv_{sid}", help="Preview the report",
                           disabled=not r["insight_id"]):
                report_preview_dialog(r)
            send_icon(r, a[1], f"trs_{sid}")
    if not ai_ready():
        st.caption("⚠️ The AI is switched off or not set up, so new analyses are not made automatically. "
                   "Existing analyses can still be sent; all numbers and charts keep working.")


# =====================================================================
#  Recipient types (used by the Messages section)
# =====================================================================
RECIPIENT_TYPES = {"One student": "student", "One teacher": "teacher", "One parent": "parent",
                   "A whole class (students)": "class", "Parents of a class": "class_parents",
                   "All students": "all_students", "All teachers": "all_teachers", "All parents": "all_parents",
                   "Selected users": "selected"}


# =====================================================================
#  PAGE
# =====================================================================
def notification_count():
    pw = sum(1 for r in password_requests() if r["status"] == "pending")
    return pw + sum(1 for h in help_requests("admin") if h["status"] == "new")


def notifications_section():
    _guard()
    st.markdown(CSS, unsafe_allow_html=True)
    page_title("Notification Center", "🔔")
    st.caption("Requests, survey participation and messages in one place. Every number comes from the database.")
    _flash()
    pw_pending = sum(1 for r in password_requests() if r["status"] == "pending")
    help_new = sum(1 for h in help_requests("admin") if h["status"] == "new")
    ready = sum(1 for r in teacher_report_rows() if r["state"] == "ready")
    names = {"pw": f":material/key: Password Requests{f' ({pw_pending})' if pw_pending else ''}",
             "help": f":material/support: Help Requests{f' ({help_new})' if help_new else ''}",
             "reports": f":material/auto_awesome: Teacher Reports AI{f' ({ready})' if ready else ''}"}
    if st.session_state.get("nc_tab_pick") not in TABS:
        st.session_state["nc_tab_pick"] = "reports"
    with st.container(key="nc_tab"):
        tab = st.segmented_control("Notification Center", TABS, format_func=names.get,
                                   key="nc_tab_pick", label_visibility="collapsed")
    st.write("")
    {"pw": _password_panel, "help": _help_panel, "reports": _reports_panel}[tab or "reports"]()
