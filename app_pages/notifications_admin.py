"""
VisionMap AI – Admin: Notification Center (7 Dec).

Four workspaces, one at a time:  Password Requests | Help Requests | Surveys Activity | Send Messages
  - every number comes from the database (utils/notifications.py)
  - a new password is shown once to the Admin and is NEVER written into a message
  - help requests show the student's request only, never survey answers
  - messages go into the one Notifications box of students, teachers and parents
"""
import html
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils.config import CLASSES
from utils.exports import export_buttons, paginate
from utils.notifications import (
    AI_REPORT, HELP_CATEGORIES, HELP_STATUSES, MESSAGE_CATEGORIES, send_teacher_report,
    teacher_report_rows, PRIORITIES, approve_password_request, batch_recipients,
    help_requests, message_history, password_requests, pending_students, recipients, send_messages,
    set_password_request_status, survey_activity, update_help_request,
)
from utils.storage import NotAllowed, all_accounts
from utils.styles import BLUE, GREEN, NAVY, ORANGE, PURPLE, RED, _html, badge, page_title, plural, stat_cards, svg_icon

PW_BADGE = {"pending": ("PENDING", "orange"), "approved": ("APPROVED", "blue"), "rejected": ("REJECTED", "red"),
            "completed": ("COMPLETED", "green")}
HELP_BADGE = {"new": ("NEW", "purple"), "in_progress": ("IN PROGRESS", "orange"), "waiting": ("WAITING FOR RESPONSE", "blue"),
              "resolved": ("RESOLVED", "green"),
              "closed": ("CLOSED", "grey")}
HELP_LABEL = {"new": "New", "in_progress": "In Progress", "waiting": "Waiting for Response", "resolved": "Resolved",
              "closed": "Closed"}
PRIO_BADGE = {"High": "red", "Normal": "blue", "Low": "grey"}
ROLE_BADGE = {"student": "blue", "teacher": "purple", "parent": "pink"}
SURVEY_BADGE = {"published": ("ACTIVE", "green"), "closed": ("CLOSED", "grey"), "archived": ("ARCHIVED", "dark")}
TABS = ["pw", "help", "activity", "reports", "send"]
REPORT_BADGE = {"too_few": ("UNDER 5 RESPONSES", "grey"), "not_analysed": ("NOT ANALYSED", "orange"),
                "ready": ("READY TO REVIEW", "purple"), "sent": ("SENT", "blue"), "read": ("READ BY TEACHER", "green")}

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


def _guard():
    if not st.session_state.get("host_ok"):
        st.error("Only the Admin can open this page.")
        st.stop()


def _flash():
    if st.session_state.get("nc_msg"):
        kind, text = st.session_state.pop("nc_msg")
        (st.success if kind == "ok" else st.error)(text)


def _kv(pairs):
    return "<div class='vm-kv'>" + "".join(
        f"<div><span>{html.escape(k)}</span><b>{html.escape(str(v) if v not in (None, '') else '—')}</b></div>"
        for k, v in pairs) + "</div>"


def _head(key, widths, names):
    with st.container(key=f"vm_thead_{key}"):
        for col, name in zip(st.columns(widths), names):
            col.markdown(f"**{name.upper()}**")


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
    if b2.button(":material/send: Send message", type="primary", use_container_width=True, key=f"{key}_send",
                 disabled=not people):
        try:
            n = send_messages(people, label, title, body, cat, prio, related=related)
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
                     ("Requested", r["created_at"][:16]), ("Last change", (r.get("updated_at") or "")[:16])]),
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
    with st.container(border=True):
        f = st.columns([2.2, 1.2, 1.3, 1.8])
        q = f[0].text_input("Search", placeholder="Name or username…", key="pw_q")
        role = f[1].selectbox("Role", ["All", "Student", "Teacher", "Parent"], key="pw_role")
        status = f[2].selectbox("Status", ["All", "Pending", "Approved", "Rejected", "Completed"], key="pw_status")
        days = f[3].date_input("Request date", value=(), key="pw_days")
    view = reqs.copy()
    if q and len(view):
        view = view[(view["name"] + " " + view["username"]).str.contains(q, case=False, regex=False)]
    if role != "All":
        view = view[view["role"] == role.lower()]
    if status != "All":
        view = view[view["status"] == status.lower()]
    if isinstance(days, (tuple, list)) and len(days) == 2 and len(view):
        d = pd.to_datetime(view["created_at"].str[:10]).dt.date
        view = view[(d >= days[0]) & (d <= days[1])]
    if reqs.empty:
        st.info("No password requests yet. They appear here when someone presses “Forgot your password?”.")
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
                               "Password Request Response", f"pwmsg_{r['id']}")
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
    text, colour = HELP_BADGE[h["status"]]
    st.markdown(f"**{html.escape(h['student'])}** &nbsp;{badge(text, colour)} "
                f"{badge(h['priority'].upper() + ' PRIORITY', PRIO_BADGE[h['priority']])}", unsafe_allow_html=True)
    st.markdown(_kv([("Class", h["class"]), ("Username", h["username"]),
                     ("Category", h["category"]), ("Subject", h["subject"]), ("Submitted", h["created_on"]),
                     ("Priority", h["priority"])]),
                unsafe_allow_html=True)
    st.markdown("**Full request**")
    st.markdown(f"<div class='vm-nc-full'>{html.escape(h['description'] or 'No description.')}</div>",
                unsafe_allow_html=True)
    st.caption("🔒 Only the request is shown here. The student's survey answers stay anonymous.")
    st.divider()
    st.markdown("**Update status**")
    c1, c2, c3 = st.columns([1.2, 1.2, 1])
    status = c1.selectbox("Status", HELP_STATUSES, index=HELP_STATUSES.index(h["status"]),
                          format_func=HELP_LABEL.get, key=f"hs_{h['id']}")
    prio = c2.selectbox("Priority", PRIORITIES, index=PRIORITIES.index(h["priority"]), key=f"hp_{h['id']}")
    c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    if c3.button(":material/save: Save", use_container_width=True, key=f"hsave_{h['id']}"):
        try:
            update_help_request(h["id"], status, prio)
            st.session_state["nc_msg"] = ("ok", f"The help request of {h['student']} was updated.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))
    with st.expander(":material/reply: Respond to the student", expanded=False):
        st.caption("After sending, the status becomes the one chosen above (choose “In Progress” or “Resolved”).")
        _compose([("student", h["student_id"])], h["student"], f"About your help request ({h['category']})",
                 "Help Request Response", f"hmsg_{h['id']}",
                 after=lambda: update_help_request(h["id"], status if status != h["status"] else "in_progress"
                                                   if h["status"] == "new" else status, prio),
                 related=("help", h["id"]))


def _help_panel():
    rows = help_requests()
    helps = pd.DataFrame(rows, columns=["id", "student_id", "class_id", "subject_id", "survey_id", "created_on",
                                        "status", "category", "description", "priority", "updated_at", "student",
                                        "username", "class", "subject", "title", "to_role", "teacher", "cancelled"])
    helps["sent_to"] = [("Teacher: " + t if r == "teacher" else "School Administrator")
                        for r, t in zip(helps["to_role"], helps["teacher"])]
    mine = helps[(helps["to_role"] == "admin") & (helps["cancelled"] == 0)]
    n = mine["status"].value_counts().to_dict() if len(mine) else {}
    stat_cards([(len(mine), "Requests to the Admin", "navy", "help"), (n.get("new", 0), "New requests", "purple", "bell"),
                (n.get("in_progress", 0), "In progress", "orange", "clock"),
                (n.get("resolved", 0), "Resolved", "green", "check", f"{n.get('closed', 0)} closed")])
    with st.container(border=True):
        f = st.columns([2, 0.9, 1.5, 1.4, 1.6])
        q = f[0].text_input("Search", placeholder="Student, username or text…", key="hr_q")
        to = f[4].selectbox("Sent to", ["School Administrator", "Teachers", "Everyone"], key="hr_to",
                            help="Requests sent to a teacher are answered in the Teacher panel. You can follow them here.")
        cls = f[1].selectbox("Class", ["All"] + CLASSES, key="hr_cls")
        cat = f[2].selectbox("Category", ["All"] + HELP_CATEGORIES, key="hr_cat")
        status = f[3].selectbox("Status", ["All"] + [HELP_LABEL[s] for s in HELP_STATUSES], key="hr_status")
    if helps.empty:
        st.info("No help requests yet. Students can ask for help in their panel or after a survey.")
        return
    view = helps.copy()
    if to != "Everyone":
        view = view[view["to_role"] == ("admin" if to == "School Administrator" else "teacher")]
    if q:
        view = view[(view["student"] + " " + view["username"] + " " + view["title"] + " " + view["description"])
                    .str.contains(q, case=False, regex=False)]
    if cls != "All":
        view = view[view["class"] == cls]
    if cat != "All":
        view = view[view["category"] == cat]
    if status != "All":
        view = view[view["status"] == {v: k for k, v in HELP_LABEL.items()}[status]]
    export_buttons(pd.DataFrame({
        "Student": view["student"], "Username": view["username"],
        "Class": view["class"], "Category": view["category"], "Description": view["description"],
        "Submitted": view["created_on"], "Priority": view["priority"], "Sent to": view["sent_to"],
        "Status": view["status"].map(HELP_LABEL)}), "Help requests", "nc_help")
    page = paginate(view, "nc_help")
    w = [1.6, 0.65, 1.3, 2.4, 1.0, 0.9, 1.1, 1.9]
    _head("nc_help", w, ["Student", "Class", "Category", "Request", "Date", "Priority", "Status", "Actions"])
    if page.empty:
        st.info("No requests match these filters.")
    for _, h in page.iterrows():
        h = h.to_dict()
        h["id"], h["student_id"] = int(h["id"]), int(h["student_id"])
        with st.container(key=f"vm_row_nchelp_{h['id']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(h['student'])}</b><span class='vm-small'>{html.escape(h['username'])}</span>",
                          unsafe_allow_html=True)
            c[1].markdown(badge(h["class"] or "—", "blue"), unsafe_allow_html=True)
            c[2].markdown(f"<span style='font-size:.84rem'>{html.escape(h['category'])}</span>", unsafe_allow_html=True)
            c[3].markdown((f"<b style='font-size:.85rem'>{html.escape(h['title'])}</b>" if h["title"] else "")
                          + f"<div class='vm-nc-desc'>{html.escape(h['description'] or '—')}</div>"
                          + (f"<span class='vm-small'>→ {html.escape(h['sent_to'])}</span>" if h["to_role"] == "teacher"
                             else ""), unsafe_allow_html=True)
            c[4].markdown(f"<span style='font-size:.85rem'>{h['created_on']}</span>", unsafe_allow_html=True)
            c[5].markdown(badge(h["priority"].upper(), PRIO_BADGE[h["priority"]]), unsafe_allow_html=True)
            c[6].markdown(badge("CANCELLED BY STUDENT", "grey") if h["cancelled"] else badge(*HELP_BADGE[h["status"]]),
                          unsafe_allow_html=True)
            a = c[7].columns(4)
            if a[0].button(":material/open_in_full:", key=f"hv_{h['id']}", help="View full request / update status"):
                help_dialog(h)
            if a[1].button(":material/mail:", key=f"hm_{h['id']}", help="Send message"):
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
#  3. SURVEYS ACTIVITY
# =====================================================================
def _alerts(df):
    """Only alerts the data really supports (one alert per survey, not per class). Returns list of (kind, text)."""
    out = []
    now = datetime.now()
    live = df[df["status"] == "published"]
    soon = (now + timedelta(hours=48)).strftime("%Y-%m-%d %H:%M")
    now_s = now.strftime("%Y-%m-%d %H:%M")
    recent = (now - timedelta(days=2)).strftime("%Y-%m-%d")
    for (sid, title), g in df.groupby(["survey_id", "title"], sort=False):
        assigned, done = int(g["assigned"].sum()), int(g["completed"].sum())
        pct = round(done / assigned * 100) if assigned else 0
        name = html.escape(title)
        full = g[(g["assigned"] > 0) & (g["completed"] >= g["assigned"])]["class"].tolist()
        if assigned and done >= assigned:
            out.append(("good", f"<b>{name}</b> reached 100% completion ({done}/{assigned})."))
        elif full:
            out.append(("good", f"<b>{name}</b>: class {', '.join(full)} reached 100% completion."))
        live_g = g[g["status"] == "published"]
        if len(live_g) and assigned >= 5 and pct < 40:
            low = live_g.assign(p=live_g["completed"] / live_g["assigned"].where(live_g["assigned"] > 0))
            worst = ", ".join(f"{r['class']} {r['completed']}/{r['assigned']}" for _, r in
                              low.sort_values("p").head(3).iterrows())
            out.append(("bad", f"<b>{name}</b> has a low completion rate: {pct}% ({done}/{assigned}). "
                               f"Lowest: {html.escape(worst)}. Consider sending a reminder."))
        firsts = g["first_at"].dropna()
        if done == 1 and len(firsts) and str(firsts.min())[:10] >= recent:
            out.append(("info", f"<b>{name}</b> received its first response."))
        deadline = g["deadline"].iloc[0]
        if len(live_g) and deadline and now_s <= deadline <= soon:
            out.append(("warn", f"The deadline of <b>{name}</b> is {deadline} and "
                                f"{plural(int(live_g['pending'].sum()), 'response')} are still missing."))
    for cls, g in live.groupby("class"):
        missing = int(g["pending"].sum())
        if missing >= 10:
            out.append(("warn", f"Class <b>{html.escape(cls)}</b> has {plural(missing, 'outstanding response')} "
                                f"in {plural(g['survey_id'].nunique(), 'active survey')}."))
    order = {"bad": 0, "warn": 1, "good": 2, "info": 3}
    return sorted(out, key=lambda a: order[a[0]])


def _activity_facts(df, by_survey, by_class):
    lines = [f"Surveys: {df['survey_id'].nunique()}. Expected responses (students x surveys): "
             f"{int(df['assigned'].sum())}, received: {int(df['completed'].sum())}, missing: {int(df['pending'].sum())}."]
    for _, r in by_survey.iterrows():
        lines.append(f"Survey '{r['title']}' ({r['subject']}, {r['status']}): {r['completed']} of {r['assigned']} "
                     f"expected responses = {r['pct']}%")
    for _, r in by_class.iterrows():
        lines.append(f"Class {r['class']} (all its surveys together): {r['completed']} of {r['assigned']} expected "
                     f"responses = {r['pct']}%")
    return "\n".join(lines)


AI_ACTIVITY_PROMPT = """You help a school administrator understand survey PARTICIPATION (not answers).
Use ONLY the numbers given. Never invent numbers, names or reasons. Write in simple English.
Say "expected responses", never "students", for totals (a student is counted once per survey).
Reminders are sent inside VisionMap AI (Notification Center), not by email.
Give 3 to 5 short bullet points: the most completed survey, low completion surveys or classes, what needs attention,
and one practical suggestion (for example sending a reminder). If there is too little data, say so.
No headings, no tables, no teacher ranking."""


@st.dialog("Survey activity", width="large")
def activity_dialog(rows):
    _guard()
    r0 = rows.iloc[0]
    st.markdown(f"**{html.escape(r0['title'])}** &nbsp;{badge(*SURVEY_BADGE.get(r0['status'], ('—', 'grey')))}",
                unsafe_allow_html=True)
    st.markdown(_kv([("Subject", r0["subject"]), ("Teacher", r0["teacher"]), ("Topic", r0["topic"]),
                     ("Deadline", r0["deadline"] or "No deadline")]), unsafe_allow_html=True)
    for _, r in rows.iterrows():
        pct = round(r["completed"] / r["assigned"] * 100) if r["assigned"] else 0
        a, b = st.columns([1, 3])
        a.markdown(f"**Class {html.escape(r['class'])}**  \n{r['completed']} of {r['assigned']} answered")
        b.markdown(_bar(pct), unsafe_allow_html=True)
    st.caption("Assigned = active students of the class. Each student can submit a survey only once.")


def _activity_panel():
    df, days = survey_activity()
    if df.empty:
        st.info("No published surveys yet. Activity appears here after a survey is published.")
        return
    with st.container(border=True):
        f = st.columns([2, 1.4, 1, 1.4])
        q = f[0].text_input("Search survey", placeholder="Title or topic…", key="sa_q")
        subj = f[1].selectbox("Subject", ["All"] + sorted(df["subject"].unique()), key="sa_subj")
        cls = f[2].selectbox("Class", ["All"] + sorted(df["class"].unique()), key="sa_cls")
        stat = f[3].selectbox("Survey status", ["Active & closed", "Active", "Closed", "Archived", "All"], key="sa_stat")
    view = df.copy()
    if q:
        view = view[(view["title"] + " " + view["topic"]).str.contains(q, case=False, regex=False)]
    if subj != "All":
        view = view[view["subject"] == subj]
    if cls != "All":
        view = view[view["class"] == cls]
    keep = {"Active & closed": ["published", "closed"], "Active": ["published"], "Closed": ["closed"],
            "Archived": ["archived"], "All": ["published", "closed", "archived"]}[stat]
    view = view[view["status"].isin(keep)]
    if view.empty:
        st.info("No surveys match these filters.")
        return

    assigned, done, pending = int(view["assigned"].sum()), int(view["completed"].sum()), int(view["pending"].sum())
    rate = round(done / assigned * 100) if assigned else 0
    stat_cards([(view["survey_id"].nunique(), "Total surveys", "navy", "clipboard"),
                (assigned, "Assigned students", "blue", "users", "per survey and class"),
                (done, "Total responses", "green", "check"), (f"{rate}%", "Completion rate", "purple", "chart"),
                (pending, "Pending responses", "orange", "clock")])

    by_survey = view.groupby(["survey_id", "title", "subject", "status"], as_index=False)[["assigned", "completed"]].sum()
    by_survey["pct"] = (by_survey["completed"] / by_survey["assigned"].where(by_survey["assigned"] > 0) * 100) \
        .fillna(0).round().astype(int)
    by_class = view.groupby("class", as_index=False)[["assigned", "completed"]].sum()
    by_class["pct"] = (by_class["completed"] / by_class["assigned"].where(by_class["assigned"] > 0) * 100) \
        .fillna(0).round().astype(int)

    st.caption("Assigned = active students of each class the survey was sent to. Archived surveys (by default) and "
               "students who are no longer active are not counted, so totals can differ a little from Analytics, "
               "which counts every saved answer in a date period.")

    # ---- alerts + AI ----
    left, right = st.columns([1.15, 1], gap="large")
    with left:
        st.markdown(f"#### {svg_icon('bell', 18, ORANGE)} Activity alerts", unsafe_allow_html=True)
        alerts = _alerts(view)
        if not alerts:
            st.success("Nothing needs your attention right now.")
        icons = {"good": "check", "bad": "alert", "warn": "clock", "info": "bell"}
        colours = {"good": GREEN, "bad": RED, "warn": ORANGE, "info": BLUE}
        for kind, text in alerts[:8]:
            st.markdown(f"<div class='vm-nc-alert {kind}'>{svg_icon(icons[kind], 18, colours[kind])}<div>{text}</div>"
                        "</div>", unsafe_allow_html=True)
        if len(alerts) > 8:
            st.caption(f"+ {len(alerts) - 8} more alerts. Use the filters to narrow them down.")
    with right:
        st.markdown(f"<div class='vm-nc-ai'><h4>{svg_icon('sparkles', 18, PURPLE)} AI Alerts & Insights</h4>"
                    "<div class='vm-small'>The AI reads only the participation numbers above (never answers) "
                    "and explains them. Numbers are calculated by the app.</div></div>", unsafe_allow_html=True)
        facts = _activity_facts(view, by_survey, by_class)
        saved = st.session_state.get("sa_ai")
        if st.button(":material/auto_awesome: Generate AI insights", key="sa_ai_btn", use_container_width=True):
            from utils.ai import AIUnavailable, _call, ai_ready
            if not ai_ready():
                st.warning("AI is switched off or not set up. The alerts on the left still work.")
            else:
                with st.spinner("The AI is reading the participation numbers…"):
                    try:
                        text, _ = _call([{"role": "system", "content": AI_ACTIVITY_PROMPT},
                                         {"role": "user", "content": facts}])
                        st.session_state["sa_ai"] = (facts, text)
                        saved = (facts, text)
                    except AIUnavailable as problem:
                        st.error(str(problem))
        if saved:
            if saved[0] != facts:
                st.caption("⚠️ These insights were made for other filters. Press the button again to update them.")
            st.markdown(saved[1])

    # ---- charts ----
    st.markdown("#### Charts")
    g1, g2 = st.columns(2, gap="large")
    with g1, st.container(border=True):
        st.markdown("**Survey completion**")
        top = by_survey.sort_values("pct").tail(12)
        fig = px.bar(top, x="pct", y="title", orientation="h", text=top["pct"].astype(str) + "%",
                     color="pct", color_continuous_scale=[[0, RED], [0.5, ORANGE], [1, GREEN]], range_color=[0, 100])
        fig.update_layout(height=max(220, 60 + 34 * len(top)), coloraxis_showscale=False, xaxis_title=None,
                          yaxis_title=None, margin=dict(l=10, r=30, t=6, b=6), paper_bgcolor="rgba(0,0,0,0)",
                          plot_bgcolor="rgba(0,0,0,0)", xaxis=dict(range=[0, 105]))
        fig.update_traces(hovertemplate="%{y}: %{x}%<extra></extra>")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False}, key="sa_c1")
    with g2, st.container(border=True):
        st.markdown("**Class participation**")
        fig = px.bar(by_class, x="class", y="pct", text=by_class["pct"].astype(str) + "%",
                     color_discrete_sequence=[PURPLE])
        fig.update_layout(height=280, xaxis_title=None, yaxis_title="Completion %", yaxis=dict(range=[0, 105]),
                          margin=dict(l=10, r=10, t=6, b=6), paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
        fig.update_traces(hovertemplate="Class %{x}: %{y}%<extra></extra>")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False}, key="sa_c2")
    g3, g4 = st.columns([1, 1.6], gap="large")
    with g3, st.container(border=True):
        st.markdown("**Response distribution**")
        fig = go.Figure(go.Pie(labels=["Completed", "Pending"], values=[done, pending], hole=0.62,
                               marker=dict(colors=[GREEN, "#E3E7EF"]), textinfo="value"))
        fig.update_layout(height=280, margin=dict(l=10, r=10, t=6, b=6), paper_bgcolor="rgba(0,0,0,0)",
                          legend=dict(orientation="h", y=-0.1),
                          annotations=[dict(text=f"<b>{rate}%</b>", x=0.5, y=0.5, showarrow=False, font_size=22)])
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False}, key="sa_c3")
    with g4, st.container(border=True):
        st.markdown("**Activity over time**")
        d = days.merge(view[["survey_id", "class"]].drop_duplicates(), on=["survey_id", "class"])
        d = d.groupby("day", as_index=False)["n"].sum().sort_values("day")
        if d["day"].nunique() < 2:
            st.info("Not enough history yet: responses on at least 2 different days are needed.")
        else:
            fig = px.line(d, x="day", y="n", markers=True, color_discrete_sequence=[BLUE])
            fig.update_layout(height=280, xaxis_title=None, yaxis_title="Responses per day",
                              margin=dict(l=10, r=10, t=6, b=6), paper_bgcolor="rgba(0,0,0,0)",
                              plot_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False}, key="sa_c4")

    # ---- table ----
    st.markdown("#### Survey activity table")
    view = view.copy()
    view["pct"] = (view["completed"] / view["assigned"].where(view["assigned"] > 0) * 100).fillna(0).round().astype(int)
    export_buttons(pd.DataFrame({
        "Survey": view["title"], "Topic": view["topic"], "Subject": view["subject"], "Class": view["class"],
        "Assigned": view["assigned"], "Completed": view["completed"], "Pending": view["pending"],
        "Completion %": view["pct"], "Status": view["status"].str.title()}), "Survey activity", "nc_sa")
    page = paginate(view, "nc_sa")
    w = [2.3, 1.2, 0.7, 0.9, 0.95, 0.85, 1.4, 1.0, 1.2]
    _head("nc_sa", w, ["Survey", "Subject", "Class", "Assigned", "Completed", "Pending", "Completion", "Status",
                       "Actions"])
    for i, r in page.iterrows():
        with st.container(key=f"vm_row_ncsa_{r['survey_id']}_{r['class']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(r['title'])}</b><span class='vm-small'>{html.escape(r['topic'] or '—')}"
                          "</span>", unsafe_allow_html=True)
            c[1].markdown(f"<span style='font-size:.85rem'>{html.escape(r['subject'])}</span>", unsafe_allow_html=True)
            c[2].markdown(badge(r["class"], "blue"), unsafe_allow_html=True)
            c[3].markdown(f"**{r['assigned']}**")
            c[4].markdown(f"<b style='color:{GREEN}'>{r['completed']}</b>", unsafe_allow_html=True)
            c[5].markdown(f"<b style='color:{ORANGE if r['pending'] else '#6B7489'}'>{r['pending']}</b>",
                          unsafe_allow_html=True)
            c[6].markdown(_bar(r["pct"]), unsafe_allow_html=True)
            c[7].markdown(badge(*SURVEY_BADGE.get(r["status"], (r["status"].upper(), "grey"))), unsafe_allow_html=True)
            a = c[8].columns(2)
            if a[0].button(":material/visibility:", key=f"sav_{i}", help="Overview (all classes)"):
                activity_dialog(df[df["survey_id"] == r["survey_id"]])
            can_remind = r["status"] == "published" and r["pending"] > 0
            if a[1].button(":material/notifications_active:", key=f"sar_{i}", help="Send a reminder to students "
                           "who have not answered", disabled=not can_remind):
                people = pending_students(r["survey_id"], r["class"])
                message_dialog(people, f"Class {r['class']} – students who have not answered",
                               f"Reminder: {r['title']}", "Survey Reminder", f"sarm_{i}",
                               note="Only students who have not submitted this survey yet get the reminder. "
                                    "Their answers stay anonymous.")


# =====================================================================
#  4. TEACHER REPORTS: AI analysis -> the Admin reviews it -> sent to that survey's teacher only
# =====================================================================
def _survey_row(r):
    return {"survey_id": r["survey_id"], "title": r["title"], "subject": r["subject"], "topic": r["topic"]}


@st.dialog("AI report preview", width="large")
def report_preview_dialog(r):
    _guard()
    from app_pages.surveys_admin import CSS as SURVEY_CSS, _insight_cards
    from reports import teacher_pdf
    from utils.storage import latest_insights, survey_responses
    st.markdown(f"**{html.escape(r['title'])}** &nbsp;{badge(*REPORT_BADGE[r['state']])}", unsafe_allow_html=True)
    st.markdown(_kv([("Teacher", r["teacher"]), ("Subject", r["subject"]), ("Topic", r["topic"]),
                     ("Classes", r["classes"]), ("Responses", r["responses"]),
                     ("AI analysis", (r["analysed_at"] or "")[:16])]), unsafe_allow_html=True)
    info = latest_insights().get(r["survey_id"])
    if not info:
        st.info("No AI analysis yet.")
        return
    st.markdown(SURVEY_CSS, unsafe_allow_html=True)  # the coloured insight cards
    _insight_cards(info["text"])
    st.caption("🔒 Built only from anonymous, grouped answers. The numbers are calculated by the app; the AI only "
               "explains them. Read it before you send it.")
    data = survey_responses(r["survey_id"]).copy()
    if "clarity" in data:
        data["clarity"] = pd.to_numeric(data["clarity"], errors="coerce")
    if "student" in data:
        data = data.drop(columns=["student"])
    try:
        pdf = teacher_pdf(r["teacher"], r["subject"], r["classes"] or "All classes", data, [(r["title"], info)])
        st.download_button(":material/picture_as_pdf: Download PDF report", pdf, mime="application/pdf",
                           file_name=f"VisionMapAI_{r['title'][:30]}.pdf".replace(" ", "_"), key=f"rp_pdf_{r['survey_id']}")
    except Exception:
        st.caption("The PDF could not be created for this survey. The report itself can still be sent.")


@st.dialog("Send AI report")
def report_send_dialog(r):
    _guard()
    again = r["state"] in ("sent", "read")
    st.markdown(f"**Send the AI report of “{html.escape(r['title'])}” to {html.escape(r['teacher'])}?**")
    st.caption(("This teacher already received a report for this survey. " if again else "") +
               "The report appears in the teacher's Notifications. Only this teacher receives it.")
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
    from app_pages.surveys_admin import run_ai
    from utils.ai import ai_ready
    rows = pd.DataFrame(teacher_report_rows())
    if rows.empty:
        st.info("No published surveys yet. Reports appear here after students answer a survey.")
        return
    for col in ("analysed_at", "classes", "teacher", "topic", "subject", "shared_at"):
        rows[col] = rows[col].fillna("").astype(str)
    rows["insight_id"] = rows["insight_id"].fillna(0).astype(int)
    n = rows["state"].value_counts().to_dict()
    stat_cards([(n.get("ready", 0), "Ready to review", "purple", "sparkles", "AI analysis not sent yet"),
                (n.get("not_analysed", 0), "Not analysed", "orange", "clock", "5+ responses, no AI yet"),
                (n.get("sent", 0), "Sent", "blue", "send", "waiting to be read"),
                (n.get("read", 0), "Read by teacher", "green", "check")])
    st.caption("How it works: students answer → the AI analyses the anonymous results → you review the report → "
               "you send it → the teacher reads it and writes an action plan. Each report goes only to the teacher "
               "of that survey.")
    with st.container(border=True):
        f = st.columns([2, 1.4, 1.3, 1.6])
        q = f[0].text_input("Search survey", placeholder="Title or topic…", key="tr_q")
        teacher = f[1].selectbox("Teacher", ["All"] + sorted(t for t in rows["teacher"].unique() if t), key="tr_t")
        subj = f[2].selectbox("Subject", ["All"] + sorted(rows["subject"].unique()), key="tr_s")
        states = {"All": None, "Ready to review": "ready", "Not analysed": "not_analysed", "Sent": "sent",
                  "Read by teacher": "read", "Under 5 responses": "too_few"}
        state = f[3].selectbox("Report status", list(states), key="tr_state")
    view = rows.copy()
    if q:
        view = view[(view["title"] + " " + view["topic"]).str.contains(q, case=False, regex=False)]
    if teacher != "All":
        view = view[view["teacher"] == teacher]
    if subj != "All":
        view = view[view["subject"] == subj]
    if states[state]:
        view = view[view["state"] == states[state]]
    order = {"ready": 0, "not_analysed": 1, "sent": 2, "read": 3, "too_few": 4}
    view = view.assign(o=view["state"].map(order)).sort_values(["o", "created_at"], ascending=[True, False])
    export_buttons(pd.DataFrame({
        "Survey": view["title"], "Teacher": view["teacher"], "Subject": view["subject"], "Classes": view["classes"],
        "Responses": view["responses"], "AI analysis": view["analysed_at"].fillna("").str[:16],
        "Report status": view["state"].map(lambda s: REPORT_BADGE[s][0].title())}), "Teacher reports", "nc_tr")
    page = paginate(view, "nc_tr")
    w = [2.2, 1.45, 1.05, 1.1, 0.95, 1.15, 1.5, 1.6]
    _head("nc_tr", w, ["Survey", "Teacher", "Subject", "Classes", "Responses", "AI analysis", "Report status", "Actions"])
    if page.empty:
        st.info("No surveys match these filters.")
    for _, r in page.iterrows():
        r = r.to_dict()
        sid = r["survey_id"]
        with st.container(key=f"vm_row_nctr_{sid}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(r['title'])}</b><span class='vm-small'>{html.escape(r['topic'] or '—')}"
                          "</span>", unsafe_allow_html=True)
            c[1].markdown(f"<span style='font-size:.86rem'>{html.escape(r['teacher'] or '—')}</span>",
                          unsafe_allow_html=True)
            c[2].markdown(f"<span style='font-size:.84rem'>{html.escape(r['subject'])}</span>", unsafe_allow_html=True)
            c[3].markdown(f"<span style='font-size:.84rem'>{html.escape(r['classes'] or '—')}</span>",
                          unsafe_allow_html=True)
            c[4].markdown(f"**{r['responses']}**")
            c[5].markdown(f"<span style='font-size:.82rem'>{(r['analysed_at'] or '—')[:16]}</span>",
                          unsafe_allow_html=True)
            c[6].markdown(badge(*REPORT_BADGE[r["state"]]), unsafe_allow_html=True)
            a = c[7].columns(3)
            if a[0].button(":material/visibility:", key=f"trv_{sid}", help="Preview the report",
                           disabled=not r["insight_id"]):
                report_preview_dialog(r)
            if a[1].button(":material/auto_awesome:", key=f"tra_{sid}",
                           help="Create a new AI analysis" if r["insight_id"]
                           else "Create the AI analysis",
                           disabled=r["state"] == "too_few" or not ai_ready()):
                ok, text = run_ai(_survey_row(r))
                st.session_state["nc_msg"] = ("ok" if ok else "error", text)
                st.rerun()
            if a[2].button(":material/send:", key=f"trs_{sid}", help="Send to the teacher",
                           disabled=r["state"] in ("too_few", "not_analysed") or not r["teacher"]):
                report_send_dialog(r)
    if not ai_ready():
        st.caption("⚠️ The AI is switched off or not set up, so new analyses cannot be created. "
                   "Existing analyses can still be sent.")


# =====================================================================
#  4. SEND MESSAGES
# =====================================================================
RECIPIENT_TYPES = {"One student": "student", "One teacher": "teacher", "One parent": "parent",
                   "A whole class (students)": "class", "Parents of a class": "class_parents",
                   "All students": "all_students", "All teachers": "all_teachers", "All parents": "all_parents",
                   "Selected users": "selected"}


@st.dialog("Sent message", width="large")
def history_dialog(m):
    _guard()
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge(m['category'].upper(), 'purple')} "
                f"{badge(m['priority'].upper(), PRIO_BADGE.get(m['priority'], 'blue'))}", unsafe_allow_html=True)
    st.caption(f"To {m['batch_label']} · sent {m['created_at'][:16]}")
    st.markdown(f"<div class='vm-nc-full'>{html.escape(m['body'])}</div>", unsafe_allow_html=True)
    people = pd.DataFrame(batch_recipients(m["batch"]))
    st.markdown(f"**Delivery:** delivered to {plural(len(people), 'person')} · read by {int(people['read'].sum())}")
    people["Status"] = people["read"].map(lambda r: "Read" if r else "Not read yet")
    st.dataframe(people.rename(columns={"name": "Name", "role": "Role", "read_at": "Read at"})[
        ["Name", "Role", "Status", "Read at"]], hide_index=True, use_container_width=True)


def _send_panel():
    if st.session_state.pop("sm_clear", False):
        for k in ("sm_title", "sm_body", "sm_pick", "sm_sel"):
            st.session_state.pop(k, None)
    accounts = all_accounts()
    accounts = accounts[accounts["active"] == 1].copy()
    accounts["label"] = accounts["first_name"] + " " + accounts["last_name"] + accounts["detail"].map(
        lambda d: f" ({d})" if d else "")
    with st.container(border=True):
        st.markdown(f"#### {svg_icon('send', 18, PURPLE)} New message", unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        rtype = c1.selectbox("Recipient type *", list(RECIPIENT_TYPES), key="sm_type")
        kind = RECIPIENT_TYPES[rtype]
        people, label = [], ""
        if kind in ("student", "teacher", "parent"):
            opts = accounts[accounts["role"] == kind.title()].sort_values("label")
            pick = c2.selectbox("Select recipient *", opts["_id"].tolist(), index=None, key="sm_pick",
                                format_func=dict(zip(opts["_id"], opts["label"])).get, placeholder="Choose a person…")
            if pick is not None:
                people, label = recipients(kind, pick)
        elif kind in ("class", "class_parents"):
            cls = c2.selectbox("Class selection *", CLASSES, key="sm_cls")
            people, label = recipients(kind, cls)
        elif kind == "selected":
            opts = accounts.sort_values(["role", "label"])
            keys = [f"{r}|{i}" for r, i in zip(opts["role"].str.lower(), opts["_id"])]
            names = dict(zip(keys, opts["role"].str[0] + " · " + opts["label"]))
            sel = c2.multiselect("Select users *", keys, format_func=names.get, key="sm_sel",
                                 placeholder="Search and pick people…")
            people, label = recipients("selected", [(k.split("|")[0], int(k.split("|")[1])) for k in sel])
        else:
            people, label = recipients(kind)
            c2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        c2.markdown(badge(f"{plural(len(people), 'recipient')}".upper(), "green" if people else "grey"),
                    unsafe_allow_html=True)
        c3, c4 = st.columns(2)
        cat = c3.selectbox("Message category *", MESSAGE_CATEGORIES, key="sm_cat")
        prio = c4.selectbox("Message priority", PRIORITIES, index=1, key="sm_prio")
        title = st.text_input("Message subject *", max_chars=120, key="sm_title")
        body = st.text_area("Message content *", max_chars=2000, height=160, key="sm_body",
                            placeholder="Write your message…")
        st.caption("🔒 Never write passwords or survey answers in a message. Only active accounts receive it.")
        b1, b2, _ = st.columns([1, 1.4, 2.6])
        if b1.button("Cancel", use_container_width=True, key="sm_cancel"):
            st.session_state["sm_clear"] = True
            st.rerun()
        if b2.button(":material/send: Send message", type="primary", use_container_width=True, key="sm_send",
                     disabled=not people):
            try:
                n = send_messages(people, label, title, body, cat, prio)
                st.session_state["nc_msg"] = ("ok", f"Message sent to {plural(n, 'person')} ({label}).")
                st.session_state["sm_clear"] = True
                st.rerun()
            except NotAllowed as problem:
                st.error(str(problem))

    st.markdown(f"#### {svg_icon('message', 18, NAVY)} Message history", unsafe_allow_html=True)
    hist = pd.DataFrame(message_history(), columns=["batch", "first_id", "created_at", "title", "body", "category",
                                                    "priority", "batch_label", "sent", "read", "roles", "one_role",
                                                    "one_id"])
    if hist.empty:
        st.info("No messages sent yet.")
        return
    h1, h2 = st.columns([2.4, 1.6])
    q = h1.text_input("Search messages", placeholder="Subject or recipient…", key="mh_q")
    hc = h2.selectbox("Category", ["All"] + MESSAGE_CATEGORIES + [AI_REPORT], key="mh_cat")
    if q:
        hist = hist[(hist["title"] + " " + hist["batch_label"]).str.contains(q, case=False, regex=False)]
    if hc != "All":
        hist = hist[hist["category"] == hc]
    hist["role_txt"] = hist["roles"].map(lambda r: ", ".join(sorted({x.title() for x in str(r).split(",")})))
    export_buttons(pd.DataFrame({"Recipient": hist["batch_label"], "Role": hist["role_txt"], "Subject": hist["title"],
                                 "Category": hist["category"], "Date sent": hist["created_at"].str[:16],
                                 "Delivered": hist["sent"], "Read": hist["read"]}), "Message history", "nc_mh")
    page = paginate(hist, "nc_mh")
    w = [1.9, 0.95, 2.0, 1.55, 1.15, 1.35, 0.6]
    _head("nc_mh", w, ["Recipient", "Role", "Subject", "Category", "Date sent", "Delivery", ""])
    for _, m in page.iterrows():
        with st.container(key=f"vm_row_ncmh_{m['batch']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(m['batch_label'])}</b>", unsafe_allow_html=True)
            c[1].markdown(" ".join(badge(r.upper(), ROLE_BADGE.get(r.lower(), "grey")) for r in m["role_txt"].split(", ")),
                          unsafe_allow_html=True)
            c[2].markdown(f"<span style='font-size:.88rem'>{html.escape(m['title'])}</span>", unsafe_allow_html=True)
            c[3].markdown(f"<span style='font-size:.82rem'>{html.escape(m['category'])}</span>", unsafe_allow_html=True)
            c[4].markdown(f"<span style='font-size:.84rem'>{m['created_at'][:16]}</span>", unsafe_allow_html=True)
            read = int(m["read"] or 0)
            c[5].markdown(badge("DELIVERED", "green") + f"<span class='vm-small'>{read}/{m['sent']} read</span>",
                          unsafe_allow_html=True)
            if c[6].button(":material/visibility:", key=f"mh_{m['batch']}", help="View message"):
                history_dialog(m.to_dict())


# =====================================================================
#  PAGE
# =====================================================================
def notification_count():
    pw = sum(1 for r in password_requests() if r["status"] == "pending")
    return pw + sum(1 for h in help_requests("admin") if h["status"] == "new" and not h["cancelled"])


def notifications_section():
    _guard()
    st.markdown(CSS, unsafe_allow_html=True)
    page_title("Notification Center", "🔔")
    st.caption("Requests, survey participation and messages in one place. Every number comes from the database.")
    _flash()
    pw_pending = sum(1 for r in password_requests() if r["status"] == "pending")
    help_new = sum(1 for h in help_requests("admin") if h["status"] == "new" and not h["cancelled"])
    ready = sum(1 for r in teacher_report_rows() if r["state"] == "ready")
    names = {"pw": f":material/key: Password Requests{f' ({pw_pending})' if pw_pending else ''}",
             "help": f":material/support: Help Requests{f' ({help_new})' if help_new else ''}",
             "activity": ":material/monitoring: Surveys Activity",
             "reports": f":material/auto_awesome: Teacher Reports{f' ({ready})' if ready else ''}",
             "send": ":material/send: Send Messages"}
    with st.container(key="nc_tab"):
        tab = st.segmented_control("Notification Center", TABS, format_func=names.get, default="pw",
                                   key="nc_tab_pick", label_visibility="collapsed")
    st.write("")
    {"pw": _password_panel, "help": _help_panel, "activity": _activity_panel, "reports": _reports_panel,
     "send": _send_panel}[tab or "pw"]()
