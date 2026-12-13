"""
VisionMap AI – Student panel (redesign 7 Dec).

Menu: Dashboard · My Surveys (open + completed) · Notifications · Messages · Help Request · My Account
Privacy (unchanged): WHO answered (completions) and WHAT was answered (responses, no name) are saved
separately. A student sees their own answers only with their private answer code.
Every data function checks the logged-in student on the server (utils/student_data.py, utils/storage.py).
"""
import hashlib
import html
import secrets
from datetime import date, datetime

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from utils.auth import check_password
from utils.config import (
    DEFAULT_QUESTIONS, MAX_ANSWER_CHARS, QUESTION_BANK, RESPONSE_COLS, RESPONSES_FILE, STUDENTS_FILE, STUDENT_COLS,
    SUBJECTS, SURVEYS_FILE, SURVEY_COLS,
)
from utils.notifications import DELETED_NOTE
from utils.inbox_view import history_filters, in_period, inbox_or_history, sort_rows
from utils.notifications import delete_admin_message, edit_admin_message, message_admin, my_admin_messages
from utils.notifications import HELP_CATEGORIES, PRIORITIES, ask_for_help, mark_all_read, mark_message_read, \
    messages_for, request_password, student_cancel_help, student_edit_help, student_teachers
from utils.storage import AlreadySubmitted, NotAllowed, SurveyChanged, SurveyNotAvailable, load_data, school_info, session_ok, \
    check_answer_code, set_student_theme, student_theme, submit_survey, update_answers
from utils.student_data import student_help_requests, student_password_requests, student_profile, student_surveys
from utils.vault import make_key, save_code
from utils.styles import BLUE, GREEN, NAVY, ORANGE, PURPLE, RED, _html, fill_blanks, badge, menu_title, page_title, plural, \
    apply_dark_mode, dark_mode_button, overview_boxes, stat_cards, status_tabs, svg_icon, topbar

PAGES = ["Dashboard", "My Surveys", "Notifications", "Messages", "Help Request", "My Account"]
ICONS = {"Dashboard": ":material/dashboard:", "My Surveys": ":material/assignment:",
         "Survey History": ":material/history:", "Notifications": ":material/notifications:",
         "Messages": ":material/mail:", "Help Request": ":material/support:", "My Account": ":material/account_circle:"}
STATE_BADGE = {"done": ("✓ COMPLETED", "grey"), "open": ("PENDING", "orange"),
               "due_soon": ("⏰ DUE SOON", "purple"), "overdue": ("✗ NOT DONE · OVERDUE", "red")}
HELP_BADGE = {"new": ("● NEW", "blue"), "in_progress": ("◐ IN PROGRESS", "blue"),
              "resolved": ("✓ RESOLVED", "grey"),
              "closed": ("✕ CLOSED", "grey")}  # Admin style: blue = open, grey = finished, always with text + sign
SUBJECT_COLOURS = [PURPLE, BLUE, GREEN, ORANGE, "#E0338A", NAVY]

CSS = _html(f"""
<style>
.vm-st-card {{ background:#fff; border-radius:18px; padding:16px 18px; box-shadow:0 2px 12px rgba(15,37,87,.07);
  margin-bottom:12px; }}
.vm-st-h {{ display:flex; align-items:center; gap:10px; font-weight:800; font-size:1.05rem; color:{NAVY}; margin-bottom:8px; }}
.vm-st-h span {{ width:32px; height:32px; border-radius:10px; display:inline-flex; align-items:center;
  justify-content:center; background:linear-gradient(135deg,{PURPLE},{BLUE}); }}
.vm-st-prof {{ display:flex; gap:14px; align-items:center; }}
.vm-st-av {{ width:56px; height:56px; border-radius:16px; background:linear-gradient(135deg,{PURPLE},{BLUE}); color:#fff;
  font-weight:800; font-size:1.2rem; display:flex; align-items:center; justify-content:center; flex-shrink:0; }}
.vm-st-kv {{ display:grid; grid-template-columns:repeat(2,1fr); gap:8px; margin-top:10px; }}
.vm-st-kv div {{ border:1px solid #E3E7EF; border-radius:12px; padding:8px 12px; background:#FAFBFD; }}
.vm-st-kv span {{ display:block; font-size:.68rem; color:#6B7489; text-transform:uppercase; letter-spacing:.5px; font-weight:700; }}
.vm-st-kv b {{ font-size:.92rem; color:#172033; word-break:break-word; }}
.vm-ring {{ display:flex; align-items:center; gap:18px; }}
.vm-ring .txt b {{ display:block; font-size:1.05rem; color:{NAVY}; }}
.vm-ring .txt span {{ font-size:.85rem; color:#5B6478; }}
.vm-act {{ display:flex; gap:12px; padding:10px 0; border-bottom:1px solid #EEF1F7; }}
.vm-act:last-child {{ border-bottom:none; }}
.vm-act .ic {{ min-width:34px; height:34px; border-radius:10px; background:#F1ECFD; display:flex; align-items:center;
  justify-content:center; }}
.vm-act b {{ color:{NAVY}; font-size:.92rem; }}
.vm-act .t {{ font-size:.84rem; color:#4A5368; }}
.vm-act .w {{ font-size:.74rem; color:#8A93A6; }}
.vm-act.unread b:after {{ content:" ●"; color:{PURPLE}; font-size:.7rem; }}
.vm-sv {{ background:#fff; border-radius:16px; padding:14px 16px; box-shadow:0 2px 12px rgba(15,37,87,.07);
  border-left:5px solid var(--c); margin-bottom:4px; }}
.vm-sv .top {{ display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; align-items:center; }}
.vm-sv h4 {{ margin:0; padding:0; font-size:1.02rem; color:{NAVY}; }}
.vm-sv .meta {{ font-size:.83rem; color:#5B6478; margin-top:4px; line-height:1.5; }}
.vm-hello {{ background:linear-gradient(135deg,#F4F0FF,#EEF4FF); border:1px solid #DCD3FA; border-radius:16px;
  padding:14px 18px; margin-bottom:12px; }}
.vm-hello b {{ color:{PURPLE}; font-size:1.1rem; }}
.vm-hello div {{ font-size:.9rem; color:#3B4457; margin-top:2px; }}
.vm-msg {{ border:1px solid #E3E7EF; border-radius:14px; padding:12px 14px; background:#fff; margin-bottom:6px; }}
.vm-msg.unread {{ border-left:4px solid {PURPLE}; background:#FBF9FF; }}
.vm-msg .top {{ display:flex; justify-content:space-between; gap:8px; flex-wrap:wrap; font-size:.78rem; color:#6B7488; }}
.vm-msg b {{ color:{NAVY}; }}
.vm-msg .pv {{ font-size:.86rem; color:#3B4457; margin-top:4px; }}
[class*="st-key-vm_green_btn"] button {{ background:{GREEN} !important; border-color:{GREEN} !important; color:#fff !important; }}
[class*="st-key-vm_green_btn"] button:hover {{ background:#1B8A3B !important; }}
.vm-desc {{ white-space:pre-wrap; background:#F7F8FB; border:1px solid #E3E7EF; border-radius:12px; padding:12px 14px;
  margin-bottom:10px; color:#172033; }}
.vm-stq-grid {{ display:grid; grid-template-columns:repeat(2,1fr); gap:10px; margin:6px 0 10px 0; }}
@media (max-width: 800px) {{ .vm-stq-grid {{ grid-template-columns:1fr; }} }}
.vm-stq {{ display:flex; gap:10px; background:#fff; border-radius:14px; padding:12px 14px; border-top:4px solid var(--c);
  box-shadow:0 2px 12px rgba(15,37,87,.07); }}
.vm-stq > span {{ min-width:28px; height:28px; border-radius:9px; background:var(--c); color:#fff; font-weight:800;
  display:inline-flex; align-items:center; justify-content:center; }}
.vm-stq b {{ color:{NAVY}; font-size:.92rem; }}
.vm-stq .o {{ font-size:.8rem; color:#5B6478; margin-top:3px; }}
.vm-code {{ background:linear-gradient(135deg,{NAVY},{PURPLE}); color:#fff; border-radius:18px; padding:18px 20px;
  text-align:center; margin:8px 0; }}
.vm-code .c {{ font-family:ui-monospace,Menlo,monospace; font-size:2rem; letter-spacing:4px; font-weight:800; }}
</style>
""")


# ---------- Answer codes (unchanged) ----------
def make_code():
    """A random private code like 4F9-A1C. Only the student sees it."""
    raw = secrets.token_hex(3).upper()
    return f"{raw[:3]}-{raw[3:]}"


def code_hash(code):
    """Codes are stored hashed, so nobody can read them from the file."""
    clean = str(code).replace("-", "").replace(" ", "").strip().upper()
    return hashlib.sha256(clean.encode()).hexdigest()


def nice(deadline):
    try:
        return datetime.strptime(deadline, "%Y-%m-%d %H:%M").strftime("%d %b %Y, %H:%M")
    except (ValueError, TypeError):
        return "No deadline"


def _today(when):
    return str(when or "")[:10] == date.today().isoformat()


def _h(icon, text):
    return f"<div class='vm-st-h'><span>{svg_icon(icon, 18, '#fff')}</span>{html.escape(text)}</div>"


def _colour(subject):
    return SUBJECT_COLOURS[sum(map(ord, subject or "x")) % len(SUBJECT_COLOURS)]


def _kv(pairs):
    return "<div class='vm-st-kv'>" + "".join(
        f"<div><span>{html.escape(k)}</span><b>{html.escape(str(v) if v not in (None, '') else '—')}</b></div>"
        for k, v in pairs) + "</div>"


def _go(page, **extra):
    st.session_state["student_page"] = page
    for k, v in extra.items():
        st.session_state[k] = v
    st.rerun()


# ---------- Login ----------
def student_login():
    """Shows the login form. Returns the logged-in student row, or None."""
    students = load_data(STUDENTS_FILE, STUDENT_COLS)
    if st.session_state.get("student_user"):
        me = students[students["username"] == st.session_state["student_user"]]
        if not me.empty and session_ok(me.iloc[0], st.session_state.get("student_version")):
            return me.iloc[0]
        st.session_state.pop("student_user", None)  # account disabled, deleted or password changed
        st.info("Your session has ended. Please log in again.")

    st.markdown(CSS, unsafe_allow_html=True)
    left, mid, right = st.columns([1, 1.6, 1])
    with mid:
        st.markdown(f"<div class='vm-st-card' style='text-align:center'><div class='vm-st-av' style='margin:0 auto 8px'>"
                    f"{svg_icon('book', 28, '#fff')}</div><h3 style='margin:0'>Student Login</h3>"
                    "<div style='color:#5B6478;font-size:.9rem;margin-top:4px'>Use the username and password your "
                    "school gave you. Students cannot register themselves.</div></div>", unsafe_allow_html=True)
        with st.form("student_login"):
            username = st.text_input("Username", placeholder="e.g. student12")
            password = st.text_input("Password", type="password")
            ok = st.form_submit_button(":material/login: Log in", type="primary", use_container_width=True)
        if ok and fill_blanks({"Username": username, "Password": password}):
            me = students[students["username"] == username.strip().lower()]
            if me.empty or not check_password(password, me.iloc[0]["password"]):
                st.error("Wrong username or password.")
            elif me.iloc[0]["active"] == "no":
                st.error("This account has been disabled. Please contact the school administration.")
            else:
                st.session_state["student_user"] = me.iloc[0]["username"]
                st.session_state["student_page"] = "Dashboard"  # every login starts on the Dashboard
                st.session_state["student_version"] = me.iloc[0]["session_version"]
                st.session_state["student_vault_key"] = make_key(password, me.iloc[0]["_id"])  # only in this session
                st.session_state["student_page"] = "Dashboard"
                st.rerun()
        with st.expander(":material/key: Forgot your password?"):
            st.caption("Only the school Admin can give you a new password. Send a request: it goes to the Admin's "
                       "Notification Center.")
            user = st.text_input("Your username", key="forgot_student")
            if st.button("Send password request", key="forgot_btn_student", use_container_width=True):
                request_password("student", user)
                st.success("Your request was sent. If this username exists, the Admin will give you a new password.")
    return None


# ---------- The survey form (new answers and changing answers) ----------
def survey_form(survey, form_key, old=None, edit=False):
    """Shows the questions. Returns (answers, wants_help), "cancel", or None.
    edit=True: a BLANK form that replaces earlier answers (8 Dec: earlier answers are never shown again)."""
    q_keys = [k for k in str(survey["questions"]).split(",") if k in QUESTION_BANK] or DEFAULT_QUESTIONS
    answers = {}
    with st.form(form_key):
        for n, key in enumerate(q_keys, start=1):
            q = QUESTION_BANK[key]
            st.markdown(f"<div style='font-size:.75rem;color:{PURPLE};font-weight:800;margin-top:10px'>"
                        f"QUESTION {n} OF {len(q_keys)}</div>", unsafe_allow_html=True)
            label = q["text"]
            before = str(old.get(key, "")) if old is not None else ""
            if q["type"] in ("choice", "yesno"):
                options = q["options"] if q["type"] == "choice" else ["Yes", "No"]
                shown = q.get("labels", {})  # e.g. "Yes, completely" is shown as "Fully understood"
                answers[key] = st.radio(f"**{label}** *", options, index=options.index(before) if before in options
                                        else None, key=f"{form_key}_{key}", format_func=lambda o, s=shown: s.get(o, o))
            elif q["type"] == "multiple":  # checkboxes: more than one answer is allowed
                st.markdown(f"**{label}**  \n*You can choose more than one.*")
                picked = before.split("; ") if before else []
                answers[key] = "; ".join(o for o in q["options"]
                                         if st.checkbox(o, value=o in picked, key=f"{form_key}_{key}_{o}"))
            elif q["type"] == "scale":  # nothing is chosen for the student: they pick 1-5 themselves
                scale = ["1", "2", "3", "4", "5"]
                answers[key] = st.radio(f"**{label}** *" + ("" if "1 =" in label else "  (1 = low, 5 = high)"), scale,
                                        horizontal=True, index=scale.index(before) if before in scale else None,
                                        key=f"{form_key}_{key}")
            else:  # short answer, or paragraph (a bigger box)
                answers[key] = st.text_area(f"**{label}**", value=before, max_chars=MAX_ANSWER_CHARS,
                                            height=160 if q["type"] == "paragraph" else 90, key=f"{form_key}_{key}",
                                            placeholder="Optional")
                st.caption(f"⚠️ Do not write your name or personal information. Maximum {MAX_ANSWER_CHARS} characters.")
        wants_help = False
        if old is None and not edit:
            st.divider()
            wants_help = st.checkbox(":material/support: I would like extra help. The school may contact me.")
            st.caption("Only if you tick this, your name is shared with the school (never your answers).")
        c1, c2 = st.columns(2)
        cancel = c1.form_submit_button("Cancel", use_container_width=True)
        sent = c2.form_submit_button(":material/send: Submit survey" if old is None and not edit
                                     else ":material/save: Save new answers",
                                     type="primary", use_container_width=True)
    if cancel:
        return "cancel"
    if not sent:
        return None
    missing = [k for k in q_keys if QUESTION_BANK[k]["type"] in ("choice", "yesno", "scale") and answers[k] is None]
    if missing:
        st.warning(f"Please answer all questions marked with * ({plural(len(missing), 'question')} missing).")
        return None
    return answers, wants_help


# =====================================================================
#  PAGES
# =====================================================================
def _activity(items, limit=6):
    if not items:
        st.caption("Nothing new yet.")
        return
    st.markdown("".join(
        f"<div class='vm-act {'' if n['read'] else 'unread'}'><div class='ic'>{svg_icon(n['icon'], 18, PURPLE)}</div>"
        f"<div><b>{html.escape(n['title'])}</b><div class='t'>{html.escape(n['text'])}</div>"
        f"<div class='w'>{html.escape(n['category'])} · {n['when']}</div></div></div>" for n in items[:limit]),
        unsafe_allow_html=True)


def _ring(pct):
    r, c = 34, 2 * 3.1416 * 34
    return (f"<svg width='92' height='92' viewBox='0 0 92 92'><circle cx='46' cy='46' r='{r}' fill='none' "
            f"stroke='#E9ECF3' stroke-width='10'/><circle cx='46' cy='46' r='{r}' fill='none' stroke='{GREEN}' "
            f"stroke-width='10' stroke-linecap='round' stroke-dasharray='{c * pct / 100:.1f} {c:.1f}' "
            f"transform='rotate(-90 46 46)'/><text x='46' y='52' text-anchor='middle' font-size='18' font-weight='800' "
            f"fill='{NAVY}'>{pct}%</text></svg>")


def _layout(fig, height=260):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", legend=dict(orientation="h", y=-0.2, title=None))
    return fig


def _chart(fig, key, height=260):
    st.plotly_chart(_layout(fig, height), use_container_width=True, config={"displayModeBar": False}, key=key)


def dashboard_page(me, prof, surveys, notes, msgs):
    """The student's own dashboard. Every number comes only from this student's assignments and submissions."""
    school = school_info()
    now = datetime.now()
    total = len(surveys)
    done = [s for s in surveys if s["state"] == "done"]
    pending = [s for s in surveys if s["state"] in ("open", "due_soon")]
    overdue = [s for s in surveys if s["state"] == "overdue"]
    rate = round(len(done) / total * 100) if total else 0

    # 1) welcome and student information
    initials = html.escape((prof["first_name"][:1] + prof["last_name"][:1]).upper())
    st.markdown(f"<div class='vm-welcome'><div style='display:flex;gap:16px;align-items:center'>"
                f"<div class='vm-st-av' style='background:rgba(255,255,255,.18)'>{initials}</div><div>"
                f"<h2>Welcome, {html.escape(prof['first_name'])}!</h2>"
                f"<p>{html.escape(prof['first_name'] + ' ' + prof['last_name'])} · Class {html.escape(prof['class'])} · "
                f"{html.escape(school['school_name'])} · Student</p></div></div><div class='clock'><b>{now:%H:%M}</b>"
                f"<span>{now:%A, %d %B %Y}</span></div></div>", unsafe_allow_html=True)

    # 2) my progress
    st.markdown(_h("trend", "My Progress"), unsafe_allow_html=True)
    stat_cards([(total, "Total assigned surveys", "navy", "clipboard"), (len(done), "Completed surveys", "green", "check"),
                (len(pending), "Pending surveys", "orange", "clock"), (f"{rate}%", "Survey completion rate", "purple", "chart")])
    st.progress(rate / 100, text=f"Your survey completion: {rate}% ({len(done)} of {plural(total, 'survey')})")
    if pending and st.button(":material/edit_note: Answer my open surveys", type="primary", key="db_go"):
        _go("My Surveys", st_tab="Open Surveys")

    # 3) my activity + 6) recent notifications
    left, right = st.columns([1.2, 1], gap="large")
    with left, st.container(border=True):
        st.markdown(_h("clock", "My Activity"), unsafe_allow_html=True)
        acts = [{"when": s["created_at"][:16], "title": f"Survey assigned: {s['title']}", "text": s["subject"],
                 "category": "Survey assigned", "icon": "clipboard", "read": True} for s in surveys]
        acts += [{"when": str(s["submitted_at"])[:16], "title": f"You completed “{s['title']}”", "text": s["subject"],
                  "category": "Survey completed", "icon": "check", "read": True} for s in done]
        acts += [{"when": str(h["created_on"])[:16], "title": f"Help request sent: {h['title']}", "text": h["sent_to"],
                  "category": "Help request", "icon": "help", "read": True} for h in student_help_requests(me["_id"])]
        acts += [{"when": m["created_at"][:16], "title": f"Message received: {m['title']}",
                  "text": m.get("sender") or "School Admin", "category": "Message", "icon": "message",
                  "read": bool(m["is_read"])} for m in msgs]
        _activity(sorted(acts, key=lambda a: a["when"], reverse=True), 7)
    with right, st.container(border=True):
        st.markdown(_h("bell", "Recent Notifications"), unsafe_allow_html=True)
        _activity(notes, 5)
        if st.button("See all notifications", key="db_notes", use_container_width=True):
            _go("Notifications")

    # 4) my survey activity (charts)
    st.markdown(_h("chart", "My Survey Activity"), unsafe_allow_html=True)
    if not total:
        st.info("No surveys have been sent to your class yet. Your charts appear here after your first survey.")
        return
    c1, c2, c3 = st.columns(3, gap="medium")
    with c1, st.container(border=True):
        st.markdown("**Survey participation**")
        fig = go.Figure(go.Pie(labels=["Completed", "Pending", "Overdue"],
                               values=[len(done), len(pending), len(overdue)], hole=0.6, sort=False,
                               marker=dict(colors=[GREEN, ORANGE, RED]), textinfo="value"))
        fig.update_layout(annotations=[dict(text=f"<b>{rate}%</b>", x=0.5, y=0.5, showarrow=False, font_size=20)])
        _chart(fig, "db_c1")
    months = pd.DataFrame({"month": [str(s["submitted_at"])[:7] for s in done]})
    with c2, st.container(border=True):
        st.markdown("**Surveys completed per month**")
        if months.empty:
            st.caption("You have not completed a survey yet.")
        else:
            m = months.value_counts("month").sort_index().reset_index(name="surveys")
            m["label"] = pd.to_datetime(m["month"] + "-01").dt.strftime("%b %Y")
            fig = px.line(m, x="label", y="surveys", markers=True, color_discrete_sequence=[PURPLE])
            fig.update_layout(xaxis_title=None, yaxis_title="Completed", yaxis=dict(rangemode="tozero", dtick=1))
            _chart(fig, "db_c2")
    with c3, st.container(border=True):
        st.markdown("**My completion over time**")
        weeks = sorted({pd.Timestamp(s["created_at"][:10]).to_period("W").start_time for s in surveys})
        if len(weeks) < 2:
            st.caption("Not enough history yet (at least 2 weeks of surveys are needed).")
        else:
            pts = []
            for w in weeks:  # all surveys assigned up to that week, and how many of them you completed by then
                end = w + pd.Timedelta(days=7)
                given = [s for s in surveys if pd.Timestamp(s["created_at"][:10]) < end]
                ok = [s for s in given if s["submitted_at"] and pd.Timestamp(str(s["submitted_at"])[:10]) < end]
                pts.append({"week": w.strftime("%d %b"), "pct": round(len(ok) / len(given) * 100) if given else 0})
            fig = px.area(pd.DataFrame(pts), x="week", y="pct", markers=True, color_discrete_sequence=[GREEN])
            fig.update_layout(xaxis_title=None, yaxis_title="Completion %", yaxis=dict(range=[0, 105]))
            _chart(fig, "db_c3")

    # 5) my participation
    st.markdown(_h("users", "My Participation"), unsafe_allow_html=True)
    p1, p2 = st.columns([1, 1.6], gap="large")
    week_ago = (now - pd.Timedelta(days=7)).strftime("%Y-%m-%d")
    month_ago = (now - pd.Timedelta(days=30)).strftime("%Y-%m-%d")
    last7 = sum(1 for s in done if str(s["submitted_at"])[:10] >= week_ago)
    last30 = sum(1 for s in done if str(s["submitted_at"])[:10] >= month_ago)
    given30 = sum(1 for s in surveys if s["created_at"][:10] >= month_ago)
    with p1, st.container(border=True):
        st.markdown(_kv([("Surveys assigned to you", total), ("Surveys you submitted", len(done)),
                         ("Overall participation", f"{rate}%"), ("Completed in the last 7 days", last7),
                         ("Last 30 days", f"{last30} of {given30} new surveys"),
                         ("Missed (closed without answer)", len(overdue))]), unsafe_allow_html=True)
        if given30:
            trend = round(last30 / given30 * 100)
            st.caption(("📈 Recent participation is higher than your overall rate. Great!" if trend > rate else
                        "📉 Recent participation is lower than your overall rate. Check your open surveys."
                        if trend < rate else "➡️ Your recent participation is the same as your overall rate."))
    with p2, st.container(border=True):
        st.markdown("**Participation by subject**")
        subj = pd.DataFrame([{"subject": s["subject"], "done": s["state"] == "done"} for s in surveys])
        g = subj.groupby("subject").agg(assigned=("done", "size"), completed=("done", "sum")).reset_index()
        long = g.melt(id_vars="subject", value_vars=["assigned", "completed"], var_name="kind", value_name="surveys")
        long["kind"] = long["kind"].str.title()
        fig = px.bar(long, x="subject", y="surveys", color="kind", barmode="group", text="surveys",
                     color_discrete_map={"Assigned": "#C9BFF2", "Completed": GREEN})
        fig.update_layout(xaxis_title=None, yaxis_title=None, yaxis=dict(dtick=1))
        _chart(fig, "db_c4", 270)
    st.caption("🔒 Only your own information is shown here. Nobody is compared or ranked, and your answers stay "
               "anonymous.")


OPEN_STATE = {"open": ("PENDING", "orange"), "due_soon": ("✗ NOT DONE · CLOSES SOON", "purple"),
              "overdue": ("OVERDUE", "red")}
OPEN_COLS = ["Survey Name", "Subject", "Created By", "Class", "Date Assigned", "Deadline", "Status"]
DONE_COLS = ["Survey Name", "Subject", "Created By", "Submission Date", "Completion Status"]
SORTS = ["Newest", "Oldest", "Subject", "Deadline", "Survey Status"]


@st.dialog("Survey overview", width="large")
def survey_overview_dialog(s):
    text, colour = (STATE_BADGE["done"] if s["state"] == "done" else OPEN_STATE[s["state"]])
    st.markdown(f"**{html.escape(s['title'])}** &nbsp;{badge(text, colour)}", unsafe_allow_html=True)
    st.markdown(_kv([("Survey name", s["title"]), ("Survey title (lesson topic)", s["topic"] or "—"),
                     ("Subject", s["subject"]), ("Teacher", s["teacher"] or "School"),
                     ("Assigned", s["created_at"][:10]), ("Deadline", nice(s["deadline"])),
                     ("Description", f"Short feedback about the lesson “{s['topic'] or s['title']}”"),
                     ("Questions", plural(len([k for k in str(s['questions']).split(',') if k in QUESTION_BANK])
                                          or len(DEFAULT_QUESTIONS), 'question'))]), unsafe_allow_html=True)
    if s["state"] == "done":
        st.success(f"✓ Submitted successfully on {str(s['submitted_at'])[:16]}. Your answers were saved anonymously.")
    elif s["is_open"]:
        if st.button(":material/edit_note: Open survey", type="primary", use_container_width=True, key=f"ovo_{s['survey_id']}"):
            _go("My Surveys", student_survey=s["survey_id"])
    else:
        st.warning("🔒 This survey closed before you answered it.")


def _sort(rows, how):
    order = {"due_soon": 0, "open": 1, "overdue": 2, "done": 3}
    keys = {"Newest": lambda s: s["created_at"], "Oldest": lambda s: s["created_at"],
            "Subject": lambda s: (s["subject"], s["title"]), "Deadline": lambda s: s["deadline"] or "9999",
            "Survey Status": lambda s: (order[s["state"]], s["deadline"] or "9999")}
    return sorted(rows, key=keys[how], reverse=how == "Newest")


def _survey_cell(s, col):
    if col == "Survey Name":
        return f"<b>{html.escape(s['title'])}</b>"
    if col == "Survey Title":
        return f"<span style='font-size:.85rem'>{html.escape(s['topic'] or '—')}</span>"
    if col == "Subject":
        return badge(s["subject"].upper(), "blue")
    if col == "Created By":
        return f"<span style='font-size:.85rem'>{html.escape(s['teacher'] or 'School')}</span>"
    if col == "Class":
        return badge(s["class"], "purple")
    if col == "Date Assigned":
        return f"<span style='font-size:.85rem'>{s['created_at'][:10]}</span>"
    if col == "Deadline":
        return f"<span style='font-size:.85rem'>{nice(s['deadline'])}</span>"
    if col == "Submission Date":
        return f"<span style='font-size:.85rem'>{str(s['submitted_at'])[:16]}</span>"
    if col == "Completion Status":
        return badge("✓ COMPLETED", "grey")
    return badge(*OPEN_STATE[s["state"]])  # Status


WIDTH = {"Survey Name": 2.6, "Survey Title": 1.4, "Subject": 1.1, "Created By": 1.2, "Class": 0.6,
         "Date Assigned": 1.0, "Deadline": 1.3, "Status": 1.5, "Submission Date": 1.3, "Completion Status": 1.6}


def surveys_page(me, prof, surveys):
    if st.session_state.get("student_survey"):
        return survey_detail(me, prof, surveys)
    page_title("My Surveys", "clipboard")
    if st.session_state.get("last_code"):
        _code_card()
    st.caption(f"Surveys sent to class {prof['class']}. Only surveys of your own class are shown.")
    open_rows = [s for s in surveys if s["state"] != "done"]
    done_rows = [s for s in surveys if s["state"] == "done"]
    stat_cards([(len(open_rows), "Open surveys", "orange", "clipboard", "waiting for your answer"),  # Admin style
                (len(done_rows), "Completed surveys", "green", "check", "submitted")])
    tab = st.segmented_control("Surveys", ["Open Surveys", "Completed Surveys"], default="Open Surveys",
                               key="st_tab", label_visibility="collapsed",
                               format_func=lambda t: f"{t} ({len(open_rows) if t.startswith('Open') else len(done_rows)})")
    tab = tab or "Open Surveys"
    is_open = tab == "Open Surveys"
    cols = OPEN_COLS if is_open else DONE_COLS
    if is_open:  # the same coloured counters as All / Active / Inactive in the Admin panel
        n = {k: sum(1 for s in open_rows if s["state"] == k) for k in ("open", "due_soon", "overdue")}
        status_tabs([("All", len(open_rows), "navy"), ("Pending", n["open"], "orange"),
                     ("Not Done", n["due_soon"], "blue"), ("Overdue", n["overdue"], "red")])
    else:
        status_tabs([("Completed", len(done_rows), "green")])
    with st.container(border=True):
        f = st.columns([2.1, 1.3, 1.3, 1.2], vertical_alignment="bottom")
        q = f[0].text_input("Search", placeholder="Title, topic or subject…", key="st_q")
        subj = f[1].selectbox("Subject", ["All subjects"] + sorted({s["subject"] for s in surveys if s["subject"]}),
                              key="st_subj")
        kind = f[2].selectbox("Status", ["All", "Pending", "Not Done", "Overdue"], key="st_status", disabled=not is_open,
                              help="Pending: still open · Not Done: closes within 48 hours · Overdue: closed before "
                                   "you answered")
        how = f[3].selectbox("Sort by", SORTS, key="st_sort")
    rows = open_rows if is_open else done_rows
    if q:
        rows = [s for s in rows if q.lower() in f"{s['title']} {s['topic']} {s['subject']}".lower()]
    if subj != "All subjects":
        rows = [s for s in rows if s["subject"] == subj]
    if is_open and kind != "All":
        rows = [s for s in rows if s["state"] == {"Pending": "open", "Not Done": "due_soon", "Overdue": "overdue"}[kind]]
    rows = _sort(rows, how)
    st.caption(f"Showing {plural(len(rows), 'survey')}.")
    widths = [WIDTH[c] for c in cols] + [1.4 if is_open else 1.0]
    with st.container(key=f"vm_thead_stsv_{tab[:4]}"):
        for col, head in zip(st.columns(widths), cols + ["Actions"]):
            col.markdown(f"**{head.upper()}**")
    if not rows:
        st.info("No surveys here." if not surveys else "No surveys match these filters.")
    for s in rows:
        with st.container(key=f"vm_row_stsv_{s['survey_id']}"):
            c = st.columns(widths, vertical_alignment="center")
            for i, col in enumerate(cols):
                c[i].markdown(_survey_cell(s, col), unsafe_allow_html=True)
            a = c[-1].columns(2)
            if a[0].button(":material/visibility:", key=f"sov_{s['survey_id']}", help="Overview"):
                if is_open:
                    survey_overview_dialog(s)
                else:
                    completed_overview_dialog(s)
            if not is_open and a[1].button(":material/edit:", key=f"sed_{s['survey_id']}",
                                           help="Edit with your answer code" if s["is_open"]
                                           else "This survey is closed: answers can no longer be changed",
                                           disabled=not s["is_open"]):
                edit_answers_dialog(s)
            if is_open and s["is_open"] and a[1].button(":material/edit_note:", key=f"sop_{s['survey_id']}",
                                                         help="Open survey", type="primary"):
                _go("My Surveys", student_survey=s["survey_id"])


def survey_detail(me, prof, surveys):
    sid = st.session_state["student_survey"]
    s = next((x for x in surveys if x["survey_id"] == sid), None)
    if st.button(":material/arrow_back: Back to my surveys", key="sv_back"):
        st.session_state.pop("student_survey", None)
        st.rerun()
    if s is None:
        st.error("This survey is not available for your class.")
        return
    st.markdown(f"<div class='vm-sv' style='--c:{_colour(s['subject'])}'><div class='top'><h4 style='font-size:1.25rem'>"
                f"{html.escape(s['title'])}</h4>{badge(*STATE_BADGE[s['state']])}</div></div>", unsafe_allow_html=True)
    st.markdown(_kv([("Subject", s["subject"]), ("Created by", s["teacher"] or "School"), ("Class", s["class"]),
                     ("Created", s["created_at"][:10]), ("Deadline", nice(s["deadline"])),
                     ("About this survey", f"Feedback about the lesson: {s['topic'] or s['title']}")]),
                unsafe_allow_html=True)
    if s["state"] == "done":
        st.success("✓ You already answered this survey. Thank you!")
        return
    if not s["is_open"]:
        st.warning("🔒 This survey is closed. You can no longer submit a response.")
        return
    st.markdown(f"<div class='vm-hello'><b>Welcome, {html.escape(prof['first_name'])} {html.escape(prof['last_name'])}!"
                f"</b><div>Grade: {html.escape(prof['class'])} · Created by: {html.escape(s['teacher'] or 'School')}</div>"
                "<div>🔒 Your answers are anonymous: your name is not saved with them. Questions with * are required."
                "</div></div>", unsafe_allow_html=True)
    seen_key = f"sv_seen_{sid}"
    if st.session_state.get("sv_changed") == sid:  # shown once after a refused submit
        st.session_state.pop("sv_changed")
        st.warning(":material/sync_problem: The school changed this survey while you were answering. "
                   "Nothing was saved. Please check the questions below and send it again.")
    seen = st.session_state.get(seen_key, s["questions"])  # the questions the student had on screen
    result = survey_form(s, f"answers_{sid}")
    st.session_state[seen_key] = s["questions"]  # what is on screen now
    if result == "cancel":
        st.session_state.pop("student_survey", None)
        st.session_state.pop(seen_key, None)
        st.rerun()
    if result:
        answers, wants_help = result
        code = make_code()
        try:  # saved on the server: who answered, what was answered (no name) and the help request, all or nothing
            submit_survey(me["username"], sid, answers, wants_help, code_hash(code), seen_questions=seen)
        except AlreadySubmitted:
            st.error("You have already submitted this survey.")
            return
        except SurveyChanged:  # checked on the server: old answers never mix with new questions
            st.session_state["sv_changed"] = sid
            st.session_state[seen_key] = s["questions"]
            st.toast("The survey was changed. Please check the questions again.", icon=":material/sync_problem:")
            st.rerun()
        except SurveyNotAvailable as problem:
            st.error(str(problem))
            return
        st.session_state.pop(seen_key, None)
        save_code(me["_id"], sid, code, st.session_state.get("student_vault_key", ""))
        st.session_state["last_code"] = (code, s["title"])
        st.session_state["st_toast"] = "Your survey has been submitted successfully!"
        st.session_state.pop("student_survey", None)
        _go("My Surveys")


def _question_cards(s):
    """The survey's questions, read-only (the same card style as the Admin's question section). Never any answer."""
    q_keys = [k for k in str(s["questions"]).split(",") if k in QUESTION_BANK] or DEFAULT_QUESTIONS
    colours = [PURPLE, BLUE, GREEN, ORANGE]
    cards = []
    for n, key in enumerate(q_keys, start=1):
        q = QUESTION_BANK[key]
        opts = (" / ".join(q.get("labels", {}).get(o, o) for o in q["options"]) if q.get("options") else
                {"scale": "1 – 5", "yesno": "Yes / No"}.get(q["type"], "Written answer"))
        cards.append(f"<div class='vm-stq' style='--c:{colours[(n - 1) % 4]}'><span>{n}</span><div>"
                     f"<b>{html.escape(q['text'])}</b><div class='o'>{html.escape(opts)}</div></div></div>")
    st.markdown("<div class='vm-stq-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)


@st.dialog("Survey overview", width="large")
def completed_overview_dialog(s):
    st.markdown(f"**{html.escape(s['title'])}** &nbsp;{badge(*STATE_BADGE['done'])}", unsafe_allow_html=True)
    st.markdown(_kv([("Survey", s["title"]), ("Subject", s["subject"]), ("Teacher", s["teacher"] or "School"),
                     ("Submitted", str(s["submitted_at"])[:16]), ("Status", "Completed"),
                     ("Deadline", nice(s["deadline"]))]), unsafe_allow_html=True)
    st.markdown("**Questions** (read-only)")
    _question_cards(s)
    st.caption("🔒 Your answers are saved anonymously and are not shown here. While the survey is open you can "
               "replace them with ✏️ Edit and your answer code.")


@st.dialog("Edit my answers", width="large")
def edit_answers_dialog(s):
    """The existing answer-code flow, for one survey: the code is checked on the server before the form opens.
    The form is blank: the new answers REPLACE the old ones, which are never shown."""
    sid = s["survey_id"]
    st.markdown(f"**{html.escape(s['title'])}** · {html.escape(s['subject'])}")
    ok_key, tries_key = f"edit_ok_{sid}", "edit_code_tries"
    if not st.session_state.get(ok_key):
        st.caption("Enter the private answer code you received after submitting this survey. "
                   "🔒 Never share your code: whoever has it can change your answers.")
        if st.session_state.get(tries_key, 0) >= 5:
            st.error("Too many wrong codes. Please log out and log in again to try once more.")
            return
        with st.form(f"code_{sid}"):
            typed = st.text_input("Answer code", placeholder="e.g. 4F9-A1C")
            go = st.form_submit_button(":material/lock_open: Check code", type="primary")
        if go:
            try:
                check_answer_code(code_hash(typed.strip().upper()), sid)  # verified on the server
                st.session_state[ok_key] = code_hash(typed.strip().upper())
                st.session_state[tries_key] = 0
                st.rerun(scope="fragment")
            except SurveyNotAvailable as problem:
                st.session_state[tries_key] = st.session_state.get(tries_key, 0) + 1
                st.error(str(problem))
        return
    st.success("Code checked. Answer the questions again: your new answers replace the old ones.")
    st.caption(f"You can change your answers until {nice(s['deadline'])}. Your earlier answers are not shown.")
    result = survey_form(s, f"edit_{sid}", edit=True)
    if result == "cancel":
        st.session_state.pop(ok_key, None)
        st.rerun()
    if isinstance(result, tuple):
        try:
            update_answers(st.session_state[ok_key], result[0], survey_id=sid)  # checked again on the server
        except SurveyNotAvailable as problem:
            st.error(str(problem))
            return
        st.session_state.pop(ok_key, None)
        st.session_state["st_toast"] = "Your answers have been updated successfully. Thank you!"
        st.rerun()


def _code_card():
    code, title = st.session_state["last_code"]
    st.markdown(f"<div class='vm-code'><div>Your private answer code for “{html.escape(title)}”</div>"
                f"<div class='c'>{html.escape(code)}</div><div style='font-size:.85rem;opacity:.9'>Take a photo or write "
                "it down. With it you can replace your answers while the survey is open (✏️ Edit in Completed Surveys). "
                "<b>Do not share this code with anyone</b>: whoever has it can change your answers. Your "
                "answers are anonymous: the school does not know which answers are yours.</div>"
                "<div style='font-size:.85rem;font-weight:800;margin-top:6px'>🔒 Never share this code with anyone, "
                "not even friends: whoever has the code can change your answers.</div></div>",
                unsafe_allow_html=True)
    if st.button(":material/check_circle: I saved my code", type="primary", key="code_saved"):
        st.session_state.pop("last_code", None)
        st.rerun()


DIRECT_CATEGORIES = ("Help Request Response", "Password Request Response", "AI Report")


def is_announcement(m):
    """School announcements from the Admin go to Notifications; everything personal goes to Messages."""
    return (m.get("sender_role") or "admin") != "teacher" and not m.get("related_type") \
        and m.get("category") not in DIRECT_CATEGORIES


@st.dialog("School announcement", width="large")
def announcement_dialog(m, me_id):
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge('ANNOUNCEMENT', 'blue')}", unsafe_allow_html=True)
    st.markdown(overview_boxes(sender=m.get("sender") or "School Administration", sent_to=m.get("batch_label"),
                               received=m["created_at"], category=m.get("category"), priority=m.get("priority"),
                               status="Read", edited_by=(m.get("sender") or "School Administration")
                               if m.get("edited_at") and not m.get("deleted") else None,
                               edited_at=m.get("edited_at")), unsafe_allow_html=True)
    st.markdown("**Message**")
    st.markdown(f"<div class='vm-desc'>{html.escape(m['body'])}</div>", unsafe_allow_html=True)
    if not m["is_read"]:
        mark_message_read(m["id"], "student", me_id)
        st.caption("Marked as read.")


def notifications_page(me, notes):
    page_title("Notifications", "bell")
    unread = [m for m in notes if not m["is_read"]]
    c1, c2 = st.columns([3, 1.3], vertical_alignment="center")
    c1.caption(f"Important announcements from the school administration · {plural(len(unread), 'unread notification')}. "
               "Messages from teachers and answers to your help requests are in Messages.")
    if unread and c2.button(":material/done_all: Mark all as read", use_container_width=True, key="nt_all"):
        for m in unread:
            mark_message_read(m["id"], "student", me["_id"])
        st.session_state["st_toast"] = "All notifications are marked as read."
        st.rerun()
    status_tabs([("All", len(notes), "navy"), ("Unread", len(unread), "blue"),
                 ("Read", len(notes) - len(unread), "grey")])
    # 8 Dec: the same Inbox | History logic as the Admin panel
    inbox = [m for m in notes if not m["is_read"] or _today(m["created_at"])]
    mode = inbox_or_history("nt", len(inbox), len(notes))
    with st.container(border=True):
        f = st.columns([2.2, 1.2, 1.2] if mode == "history" else [1])
        q = f[0].text_input("Search", placeholder="Subject or text…", key="nt_q")
        if mode == "history":
            period, order = history_filters(f[1], f[2], "nt")
    rows = inbox if mode == "inbox" else [m for m in notes if in_period(m["created_at"], period)]
    if q:
        rows = [m for m in rows if q.lower() in f"{m['title']} {m['body']}".lower()]
    rows = sort_rows(rows, "created_at", order if mode == "history" else "Newest first")
    with st.container(border=True):  # framed panel, the same as Messages
        st.markdown(_h("bell" if mode == "inbox" else "clock",
                       "Notifications inbox" if mode == "inbox" else "History of notifications"),
                    unsafe_allow_html=True)
        _table("stnote", rows, ["Subject", "Category", "Sent by", "Received", "Status"],
               lambda m: [_subject_cell(m), _small(m.get("category") or "Announcement"),
                          _small("School Administration"), _small(m["created_at"][:16]), _status_badge(m["is_read"], m)],
               lambda m: announcement_dialog(m, me["_id"]),
               "No notifications yet." if not notes else "Nothing new today. Older notifications are in History."
               if mode == "inbox" and not q else "No notifications match these filters.")


def _status_badge(read, m=None):
    """Read state with text and icon, never colour alone (+ EDITED / DELETED when the Admin changed it)."""
    if m and m.get("deleted"):
        return badge("✕ DELETED", "grey")
    out = badge("✓ READ", "grey") if read else badge("● UNREAD", "blue")
    if m and m.get("edited_at"):
        out += f"<div class='vm-small'>✎ Edited</div>"
    return out


def _small(text):
    return f"<span style='font-size:.84rem'>{html.escape(str(text))}</span>"


def _subject_cell(m):
    """Only the subject (● when unread). The text itself opens with the eye icon."""
    return ("<b>● </b>" if not m["is_read"] else "") + f"<b>{html.escape(m['title'])}</b>"


TABLE_W = [2.6, 1.4, 1.6, 1.15, 1.2, 1.3]


def _table(key, rows, heads, cells, open_fn, empty, extra=None, icons=3, widths=None):
    """The same row table as Help Request: header + one row per item + the eye icon that opens the window.
    extra(m, cols): optional more icons (e.g. edit, delete) next to the eye."""
    w = widths or TABLE_W
    with st.container(key=f"vm_thead_{key}"):
        for col, head in zip(st.columns(w), heads + ["Actions"]):
            col.markdown(f"**{head.upper()}**")
    if not rows:
        st.info(empty)
    for m in rows[:60]:
        with st.container(key=f"vm_row_{key}_{m['id']}"):
            c = st.columns(w, vertical_alignment="center")
            for col, html_text in zip(c, cells(m)):
                col.markdown(html_text, unsafe_allow_html=True)
            a = c[-1].columns(icons)
            if a[0].button(":material/visibility:", key=f"{key}_v_{m['id']}", help="Open"):
                open_fn(m)
            if extra:
                extra(m, a[1:])


def _sender(m):
    role = "Teacher" if m.get("sender_role") == "teacher" else "School Administrator"
    return m.get("sender") or "School Admin", role


def _related_help(m, helps):
    """The student's own help request this message answers (linked, or an older answer matched by time)."""
    if m.get("related_type") == "help":
        return next((h for h in helps if h["id"] == m.get("related_id")), None)
    return next((h for h in helps if m["id"] in h.get("response_ids", [])), None)


def _msg_label(m, helps=()):
    """'Reply' when the message answers something the student asked, otherwise who wrote it."""
    if m.get("related_type") in ("help", "inbox") or (helps and _related_help(m, helps)):
        return "Reply · Teacher" if m.get("sender_role") == "teacher" else "Reply · Admin"
    return "Teacher message" if m.get("sender_role") == "teacher" else "Message · Admin"


def _is_status_note(m):
    """The short automatic 'Status update' messages: shown as a badge in the corner, never as an answer card."""
    return str(m.get("title", "")).startswith("Status update:")


def _question_box(text, corner=""):
    """The student's question, with the current status in the top-right corner of the box (like a chat app)."""
    st.markdown(f"<div class='vm-desc vm-qbox'><span class='vm-corner'>{corner}</span>{html.escape(text)}</div>",
                unsafe_allow_html=True)


def _answers_block(answers, side, heading="Answers"):
    """All answers to one question, oldest at the top and newest at the bottom (like WhatsApp).
    'Edited' is written at the bottom of the box, not inside the text."""
    answers = sorted([a for a in answers if not _is_status_note(a)], key=lambda a: a["created_at"])
    st.markdown(f"**{heading}**")
    if not answers:
        who = "your teacher" if side == "teacher" else "the School Administration"
        st.caption(f"No answer yet. You will get a message when {who} answers.")
    for r in answers:
        who = f"{r.get('sender') or 'School Admin'} ({'Teacher' if r.get('sender_role') == 'teacher' else 'School Administrator'})"
        gone = bool(r.get("deleted"))
        body = DELETED_NOTE if gone else r["body"]
        foot = ("✕ Deleted" if gone else f"✎ Edited {str(r['edited_at'])[11:16]}" if r.get("edited_at") else "")
        st.markdown(f"<div class='vm-msg unread'><div class='top'><span><b>{html.escape(who)}</b></span>"
                    f"<span>{r['created_at'][:16]}</span></div><div class='pv' style='white-space:pre-wrap'>"
                    f"{html.escape(body)}</div>" + (f"<div class='ft'>{foot}</div>" if foot else "") + "</div>",
                    unsafe_allow_html=True)


@st.dialog("Write to the School Administration", width="large")
def write_admin_dialog(me):
    st.caption("Only the School Administration reads this. For help with a lesson, use Help Request.")
    with st.form("st_to_admin"):
        title = st.text_input("Subject *", max_chars=120)
        body = st.text_area("Message *", max_chars=2000, height=150,
                            placeholder="Do not write passwords or your survey answers.")
        b1, b2 = st.columns(2)
        cancel = b1.form_submit_button("Cancel", use_container_width=True)
        send = b2.form_submit_button(":material/send: Send message", type="primary", use_container_width=True)
    if cancel:
        st.rerun()
    if send and fill_blanks({"Subject *": title, "Message *": body}) and not st.session_state.get("wa_sent"):
        try:
            st.session_state["wa_sent"] = True
            message_admin("student", me["_id"], title, body)
            st.session_state["st_admin_ok"] = "Message sent to the School Administration."
            st.rerun()
        except NotAllowed as problem:
            st.session_state["wa_sent"] = False
            st.error(str(problem))


def messages_page(me, msgs):
    page_title("Messages", "message")
    if st.session_state.get("st_admin_ok"):
        text = st.session_state.pop("st_admin_ok")
        st.toast(text, icon=":material/check_circle:")
        st.success(text)
    unread = sum(1 for m in msgs if not m["is_read"])
    a, b = st.columns([3, 1.4], vertical_alignment="center")
    a.caption(f"Answers to your questions and messages from your teachers · {plural(unread, 'unread message')}. "
              "School announcements are in Notifications.")
    with b, st.container(key="vm_green_btn"):  # the same green button as Create Help Request
        if st.button(":material/edit: Write to the School Administration", type="primary", use_container_width=True,
                     key="st_admin_new"):
            st.session_state["wa_sent"] = False
            write_admin_dialog(me)
    helps = student_help_requests(me["_id"])
    mine = my_admin_messages("student", me["_id"])
    threads = _threads(msgs, helps, mine)  # one row per question: all answers to it are in the same window
    t_unread = sum(1 for t in threads if not t["is_read"])  # counted per conversation, like the table
    status_tabs([("All", len(threads), "navy"), ("Unread", t_unread, "blue"), ("Read", len(threads) - t_unread, "grey")])
    # 8 Dec: the same three views as the Admin Messages: Inbox | History | Sent Messages
    inbox = [t for t in threads if not t["is_read"] or _today(t["created_at"])]
    mode = inbox_or_history("smv", len(inbox), len(threads),
                            extra=("sent", f":material/send: Sent Messages ({len(mine)})"))
    if mode == "sent":
        _sent_panel(me, mine, msgs)
        return
    with st.container(border=True):
        f = st.columns([2, 1.4, 1.2, 1.2] if mode == "history" else [2, 1.4])
        q = f[0].text_input("Search", placeholder="Sender or subject…", key="sm_q")
        show = f[1].selectbox("Type", ["All Messages", "Replies", "Teacher Messages"], key="sm_show")
        if mode == "history":
            period, order = history_filters(f[2], f[3], "smv")
    rows = inbox if mode == "inbox" else [t for t in threads if in_period(t["created_at"], period)]
    if q:
        rows = [t for t in rows if q.lower() in f"{t['title']} {t['sender']}".lower()]
    rows = [t for t in rows if show == "All Messages" or
            (show == "Teacher Messages" and t["label"] == "Teacher message") or
            (show == "Replies" and t["label"].startswith("Reply"))]
    rows = sort_rows(rows, "created_at", order if mode == "history" else "Newest first")
    with st.container(border=True):  # each table in its own framed panel (like the Admin Inbox)
        st.markdown(_h("bell" if mode == "inbox" else "clock",
                       "Messages inbox" if mode == "inbox" else "History of messages"), unsafe_allow_html=True)
        if mode == "inbox" and not rows and not q:
            st.info("No new messages today. Older messages are in History.")
        else:
            _msg_table(me, rows, msgs, helps)


def _sent_panel(me, mine, msgs):
    with st.container(border=True):
        f = st.columns([2.2, 1.2, 1.2])
        q = f[0].text_input("Search", placeholder="Subject…", key="ss_q")
        period, order = history_filters(f[1], f[2], "ss")
    mine = sort_rows([m for m in mine if in_period(m["created_at"], period) and
                      (not q or q.lower() in m["title"].lower())], "created_at", order)
    with st.container(border=True):
        st.markdown(_h("message", "Messages I sent to the School Administration"), unsafe_allow_html=True)
        st.caption("You can change or delete a message only until the School Administration has read it.")
        _table("stsent", mine, ["Subject", "Type", "Sent to", "Submitted", "Status"],
               lambda m: [f"<b>{html.escape(m['title'])}</b>", badge("MY QUESTION", "grey"),
                          _small("School Administration"), _small(m["created_at"][:16]), _sent_status(m)],
               lambda m: sent_overview_dialog(m, msgs),
               "You have not written to the School Administration yet.", extra=lambda m, a: _sent_actions(me, m, a))


def _sent_status(m):
    if m.get("deleted") == 2:
        return badge("✕ CLOSED BY ADMIN", "grey")
    out = badge("✓ READ BY ADMIN", "grey") if m["is_read"] else badge("● NOT READ YET", "blue")
    if m.get("edited_at"):
        out += f"<div class='vm-small'>✎ Edited</div>"
    return out


def _sent_actions(me, m, cols):
    locked = bool(m["is_read"] or m.get("deleted"))
    why = "Locked: the School Administration has read it" if locked else None
    if cols[0].button(":material/edit:", key=f"stsent_e_{m['id']}", help=why or "Edit", disabled=locked):
        edit_sent_dialog(me, m)
    if cols[1].button(":material/delete:", key=f"stsent_d_{m['id']}", help=why or "Delete", disabled=locked):
        delete_sent_dialog(me, m)


@st.dialog("Edit my message", width="large")
def edit_sent_dialog(me, m):
    st.caption("Possible until the School Administration reads it. The Admin sees that it was edited.")
    with st.form(f"es_{m['id']}"):
        title = st.text_input("Subject *", value=m["title"], max_chars=120)
        body = st.text_area("Message *", value=m["body"], max_chars=2000, height=150)
        b1, b2 = st.columns(2)
        cancel = b1.form_submit_button("Cancel", use_container_width=True)
        save = b2.form_submit_button(":material/save: Save changes", type="primary", use_container_width=True)
    if cancel:
        st.rerun()
    if save:
        try:
            edit_admin_message("student", me["_id"], m["id"], title, body)  # checked again on the server
            st.session_state["st_admin_ok"] = "Your message was updated."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Delete my message")
def delete_sent_dialog(me, m):
    st.markdown(f"**Are you sure you want to delete “{html.escape(m['title'])}”?**")
    st.caption("It disappears for you and for the School Administration. This cannot be undone.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"dsc_{m['id']}"):
        st.rerun()
    if b2.button(":material/delete: Delete", type="primary", use_container_width=True, key=f"dsd_{m['id']}"):
        try:
            delete_admin_message("student", me["_id"], m["id"])
            st.session_state["st_admin_ok"] = "Your message was deleted."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def _threads(msgs, helps, mine):
    """Groups the messages like a chat app: every answer to the same question (help request or message to the
    School Administration) is one row; other messages stay one row each. Newest conversation first."""
    groups = {}
    for m in msgs:
        h = _related_help(m, helps)
        if not h and _is_status_note(m):
            continue  # status note of a help request the student deleted: nothing to show any more
        if h:
            key, title, extra = f"h{h['id']}", h["title"], {"help": h}
        elif m.get("related_type") == "inbox":
            q = next((x for x in mine if x["id"] == m.get("related_id")), None)
            key, title, extra = f"i{m.get('related_id')}", (q["title"] if q else m["title"]), {"q": q}
        else:
            key, title, extra = f"m{m['id']}", m["title"], {}
        t = groups.setdefault(key, {"id": key, "title": title, "msgs": [], **extra})
        t["msgs"].append(m)
    out = []
    for t in groups.values():
        t["msgs"].sort(key=lambda m: m["created_at"])
        real = [m for m in t["msgs"] if not _is_status_note(m)] or t["msgs"]
        last = real[-1]
        name, role = _sender(last)
        t.update(created_at=max(m["created_at"] for m in t["msgs"]), is_read=all(m["is_read"] for m in t["msgs"]),
                 sender=name, role=role, body=last["body"], edited_at=next((m["edited_at"] for m in real
                                                                             if m.get("edited_at")), None),
                 deleted=all(m.get("deleted") for m in real),
                 label=_msg_label(last, helps) if not (t.get("help") or t.get("q")) else
                 ("Reply · Teacher" if last.get("sender_role") == "teacher" else "Reply · Admin"))
        out.append(t)
    return sorted(out, key=lambda t: t["created_at"], reverse=True)


def _msg_table(me, rows, msgs, helps):
    _table("stmsg", rows, ["Subject", "Type", "Sent by", "Received", "Status"],
           lambda t: [_subject_cell(t), badge(t["label"].upper(), "blue"), _small(t["sender"]),
                      _small(t["created_at"][:16]), _status_badge(t["is_read"], t)],
           lambda t: thread_dialog(t, me["_id"]),
           "No messages yet." if not msgs else "No messages match these filters.")


@st.dialog("Message", width="large")
def thread_dialog(t, me_id):
    """One conversation: the student's question (status in the corner) and every answer, oldest first."""
    h, q = t.get("help"), t.get("q")
    st.markdown(f"**{html.escape(t['title'])}** &nbsp;{badge(t['label'].upper(), 'blue')}", unsafe_allow_html=True)
    real = [m for m in t["msgs"] if not _is_status_note(m)]
    about = (f"Help request · {h['category']}" if h else "My message to the School Administration" if q else
             t["msgs"][-1].get("category") or "Message")
    st.markdown(overview_boxes(sender=f"{t['sender']} ({t['role']})", sent_to="You", received=t["created_at"],
                               category=about, status="Read",
                               edited_by=t["sender"] if t.get("edited_at") and not t.get("deleted") else None,
                               edited_at=t.get("edited_at")), unsafe_allow_html=True)
    if h:
        st.markdown("**Your question**")
        _question_box(h["description"], badge(*HELP_BADGE[h["status"]]))
        _answers_block(t["msgs"], h["to_role"])
    elif q:
        st.markdown("**Your question**")
        _question_box(q["body"], _sent_status(q).split("<div")[0])
        _answers_block(t["msgs"], "admin")
    else:
        _answers_block(t["msgs"], t["msgs"][-1].get("sender_role") or "admin", heading="Message")
    st.caption("To ask something, use Help Request or “Write to the School Administration”.")
    for m in t["msgs"]:
        if not m["is_read"]:
            mark_message_read(m["id"], "student", me_id)


@st.dialog("My message", width="large")
def sent_overview_dialog(q, msgs):
    """What the student wrote to the School Administration, and the Admin's answer if there is one."""
    st.markdown(f"**{html.escape(q['title'])}** &nbsp;{badge('MY QUESTION', 'grey')}", unsafe_allow_html=True)
    answers = [m for m in msgs if m.get("related_type") == "inbox" and m.get("related_id") == q["id"]]
    st.markdown(overview_boxes(sender="You", sent_to="School Administration", created_at=q["created_at"],
                               status="Closed by the School Administration" if q.get("deleted") == 2 else
                               "Answered" if answers else "Read by the Admin" if q["is_read"] else "Not read yet",
                               edited_by="You" if q.get("edited_at") else None, edited_at=q.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown("**Your question**")
    _question_box(q["body"], _sent_status(q).split("<div")[0])
    _answers_block(answers, "admin")


STUDENT_HELP_LABEL = {"new": "New", "in_progress": "In Progress", "resolved": "Resolved", "closed": "Closed"}
# 8 Dec: one question, one answer (like My Educare): no "Waiting for response" step any more
PRIO_COLOUR = {"High": "red", "Normal": "blue", "Low": "grey"}


def _help_fields(me, key, h=None):
    """The fields of a help request (new or edit). Returns the values."""
    c1, c2 = st.columns(2)
    category = c1.selectbox("Request category *", HELP_CATEGORIES,
                            index=HELP_CATEGORIES.index(h["category"]) if h else 0, key=f"{key}_cat")
    priority = c2.selectbox("Priority", PRIORITIES, index=PRIORITIES.index(h["priority"]) if h else 1, key=f"{key}_prio")
    title = st.text_input("Subject *", value=h["title"] if h else "", max_chars=100, key=f"{key}_title",
                          placeholder="e.g. Problems understanding Mathematics")
    text = st.text_area("Description", value=h["description"] if h else "", max_chars=800, height=130,
                        key=f"{key}_desc", placeholder="Explain your problem (optional). Do not write passwords. "
                                                       "If you leave it empty, “No description provided.” is saved.")
    return title, category, priority, text


@st.dialog("Create Help Request", width="large")
def create_help_dialog(me):
    title, category, priority, text = _help_fields(me, "nh")
    st.markdown("**Send to** \\*")
    to = st.radio("Send to", ["Teacher", "School Administrator"], horizontal=True, key="nh_to",
                  label_visibility="collapsed")
    teacher_id = None
    if to == "Teacher":
        teachers = student_teachers(me["_id"])
        if not teachers:
            st.warning("No teacher is assigned to your class yet. Please send it to the School Administrator.")
        else:
            labels = {t["id"]: f"{t['name']} · {t['subject']}" for t in teachers}
            teacher_id = st.selectbox("Teacher *", list(labels), format_func=labels.get, key="nh_teacher")
    else:
        st.caption("The request goes to the school administration (Notification Center).")
    st.caption("🔒 Only you and the person you choose (and the school Admin) can see this request.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="nh_cancel"):
        st.rerun()
    if b2.button(":material/send: Submit Request", type="primary", use_container_width=True, key="nh_send",
                 disabled=st.session_state.get("nh_sent", False)) and fill_blanks({"Subject *": title}):
        try:
            st.session_state["nh_sent"] = True  # a double click never creates two requests
            ask_for_help(me["_id"], category, text, "", priority, title,
                         "teacher" if to == "Teacher" else "admin", teacher_id)
            st.session_state["st_msg"] = "Your help request was sent. You will get a notification when it is answered."
            st.rerun()
        except NotAllowed as problem:
            st.session_state["nh_sent"] = False
            st.error(str(problem))


@st.dialog("Help request", width="large")
def help_overview_dialog(h):
    st.markdown(f"**{html.escape(h['title'])}** &nbsp;{badge(*HELP_BADGE[h['status']])}",
                unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="You", sent_to=h["sent_to"], created_at=h["created_on"],
                               updated_at=h.get("updated_at"), category=h["category"], priority=h["priority"],
                               status=STUDENT_HELP_LABEL[h["status"]],
                               edited_by="You" if h.get("edited_at") else None, edited_at=h.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown("**Your question**")
    _question_box(h["description"], badge(*HELP_BADGE[h["status"]]))
    _answers_block(h["responses"], h["to_role"])
    if h["status"] != "new":
        st.caption("🔒 The school has opened this request, so it can no longer be edited or deleted. "
                   "Need something else? Send a new help request.")


@st.dialog("Edit help request", width="large")
def edit_help_dialog(me, h):
    title, category, priority, text = _help_fields(me, f"eh{h['id']}", h)
    st.caption(f"Sent to: {h['sent_to']} (cannot be changed).")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"eh_c_{h['id']}"):
        st.rerun()
    if b2.button(":material/save: Save changes", type="primary", use_container_width=True, key=f"eh_s_{h['id']}"):
        try:
            student_edit_help(me["_id"], h["id"], title, category, priority, text)
            st.session_state["st_msg"] = "Your request was updated."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Delete help request")
def cancel_help_dialog(me, h):
    st.markdown(f"**Are you sure you want to delete the request “{html.escape(h['title'])}”?**")
    st.caption("It disappears for you and for the person you sent it to (School Administration or teacher). "
               "This cannot be undone.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"ch_c_{h['id']}"):
        st.rerun()
    if b2.button(":material/delete: Delete", type="primary", use_container_width=True, key=f"ch_d_{h['id']}"):
        try:
            student_cancel_help(me["_id"], h["id"])
            st.session_state["st_msg"] = "Your request was deleted (cancelled)."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def help_page(me, prof):
    page_title("Help Request", "help")
    if st.session_state.get("st_msg"):
        text = st.session_state.pop("st_msg")
        st.toast(text, icon=":material/check_circle:")
        st.success(text)
    a, b = st.columns([3, 1.4], vertical_alignment="center")
    a.caption("Ask your teacher or the school administration for help. Only you and the person you choose (and the "
              "school Admin) can see your requests. Your survey answers are never attached.")
    with b, st.container(key="vm_green_btn"):
        if st.button(":material/add: Create Help Request", type="primary", use_container_width=True, key="nh_open"):
            st.session_state["nh_sent"] = False
            create_help_dialog(me)
    reqs = student_help_requests(me["_id"])
    count = lambda k: sum(1 for h in reqs if h["status"] == k)
    status_tabs([("All", len(reqs), "navy"), ("New", count("new"), "blue"), ("In Progress", count("in_progress"), "orange"),
                 ("Resolved", count("resolved"), "green"),
                 ("Closed", count("closed"), "grey")])
    # 8 Dec: the same Inbox | History logic as the Admin panel. Inbox = open requests + today's
    inbox = [h for h in reqs if h["status"] in ("new", "in_progress") or _today(h["created_on"])]
    mode = inbox_or_history("hq", len(inbox), len(reqs))
    with st.container(border=True):
        f = st.columns([2.2, 1.4, 1.2, 1.2] if mode == "history" else [2.2, 1.4])
        q = f[0].text_input("Search", placeholder="Subject, category or text…", key="hq_q")
        cat = f[1].selectbox("Category", ["All"] + HELP_CATEGORIES, key="hq_cat")
        if mode == "history":
            period, order = history_filters(f[2], f[3], "hq")
    rows = inbox if mode == "inbox" else [h for h in reqs if in_period(h["created_on"], period)]
    if q:
        rows = [h for h in rows if q.lower() in f"{h['title']} {h['category']} {h['description']}".lower()]
    if cat != "All":
        rows = [h for h in rows if h["category"] == cat]
    rows = sort_rows(rows, "created_on", order if mode == "history" else "Newest first")
    st.markdown(_h("bell" if mode == "inbox" else "clock",
                   "Open help requests" if mode == "inbox" else "History of help requests"), unsafe_allow_html=True)
    w = [2.2, 1.3, 0.85, 1.5, 1.05, 1.05, 1.35, 1.4]
    with st.container(key="vm_thead_sthelp"):
        for col, head in zip(st.columns(w), ["Subject", "Category", "Priority", "Sent to", "Submitted",
                                             "Updated", "Status", "Actions"]):
            col.markdown(f"**{head.upper()}**")
    if not rows:
        st.info("You have not sent a help request yet." if not reqs else
                "No open requests. Older requests are in History." if mode == "inbox" and not q and cat == "All"
                else "No requests match these filters.")
    for h in rows:
        with st.container(key=f"vm_row_sthelp_{h['id']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(h['title'])}</b>" + (" <span style='color:#2F5BD3'>💬</span>"
                                                                 if h["responses"] else ""), unsafe_allow_html=True)
            c[1].markdown(f"<span style='font-size:.84rem'>{html.escape(h['category'])}</span>", unsafe_allow_html=True)
            c[2].markdown(badge(h["priority"].upper(), PRIO_COLOUR[h["priority"]]), unsafe_allow_html=True)
            c[3].markdown(f"<span style='font-size:.84rem'>{html.escape(h['sent_to'])}</span>", unsafe_allow_html=True)
            c[4].markdown(f"<span style='font-size:.82rem'>{str(h['created_on'])[:10]}</span>", unsafe_allow_html=True)
            c[5].markdown(f"<span style='font-size:.82rem'>{(h['updated_at'] or '—')[:10]}</span>", unsafe_allow_html=True)
            c[6].markdown(badge(*HELP_BADGE[h["status"]]), unsafe_allow_html=True)
            a = c[7].columns(3)
            if a[0].button(":material/visibility:", key=f"hov_{h['id']}", help="Overview"):
                help_overview_dialog(h)
            locked = h["status"] != "new"  # 8 Dec: only until the school opens it (the server checks too)
            why = "Locked: the school has already opened this request" if locked else None
            if a[1].button(":material/edit:", key=f"hed_{h['id']}", help=why or "Edit", disabled=locked):
                edit_help_dialog(me, h)
            if a[2].button(":material/delete:", key=f"hdl_{h['id']}", help=why or "Delete", disabled=locked):
                cancel_help_dialog(me, h)
    st.caption("💬 = the request has an answer. Open 👁 to read it; answers also arrive in Messages. "
               "You can edit or delete a request only while it is New (the school has not opened it yet). "
               "Each request gets one answer; for a new question, send a new request.")


@st.dialog("Request a new password")
def password_request_dialog(username):
    st.markdown("**Are you sure you want to send a password request to the Admin?**")
    st.caption("The Admin creates a new password for you and gives it to you at school. Your current password keeps "
               "working until then.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key="pwr_cancel"):
        st.rerun()
    if c2.button("Change", type="primary", use_container_width=True, key="pwr_ok"):
        request_password("student", username)
        st.session_state["st_msg"] = "Your password request was sent to the Admin."
        st.rerun()


def account_page(me, prof):
    page_title("My Account", "users")
    if st.session_state.get("st_msg"):
        st.success(st.session_state.pop("st_msg"))
    school = school_info()
    left, right = st.columns([1.3, 1], gap="large")
    with left, st.container(border=True):
        st.markdown(_h("users", "My information"), unsafe_allow_html=True)
        st.markdown(_kv([("First name", prof["first_name"]), ("Last name", prof["last_name"]),
                         ("Username", prof["username"]), ("Email", prof["email"]), ("Class", prof["class"]),
                         ("School", school["school_name"]), ("Gender", prof["gender"])]), unsafe_allow_html=True)
        st.caption("Your name, username and class are managed by the school administration. If something is wrong, "
                   "send a Help Request (category: Account Problem).")
    with right, st.container(border=True):
        st.markdown(_h("key", "Password"), unsafe_allow_html=True)
        st.caption("For your security, only the Admin can set a new password. Send a request and the Admin will give "
                   "you a new one.")
        reqs = student_password_requests(prof["username"])
        pending = any(r["status"] == "pending" for r in reqs)
        if reqs:
            r = reqs[0]
            st.markdown(f"Last request: {r['created_at'][:16]} &nbsp;"
                        f"{badge(r['status'].upper(), {'pending': 'orange', 'approved': 'blue', 'completed': 'green', 'rejected': 'red'}[r['status']])}",
                        unsafe_allow_html=True)
        if st.button(":material/key: Request a new password", type="primary", use_container_width=True,
                     disabled=pending, key="acc_pw"):
            password_request_dialog(prof["username"])
        if pending:
            st.caption("Your request is waiting for the Admin.")


# =====================================================================
#  STUDENT PAGE
# =====================================================================
def student_menu(unread_notes, unread_msgs):
    current = st.session_state.get("student_page", "Dashboard")
    if current not in PAGES:
        current = "Dashboard"
    menu_title("STUDENT")
    for page in PAGES:
        n = unread_notes if page == "Notifications" else unread_msgs if page == "Messages" else 0
        label = f"{ICONS[page]}  {page}" + (f"  ({n})" if n else "")
        if st.sidebar.button(label, key=f"smenu_{page}", use_container_width=True,
                             type="primary" if page == current else "secondary"):
            st.session_state["student_page"] = page
            st.session_state.pop("student_survey", None)
            st.rerun()
    return current


def student_page():
    me = student_login()
    if me is None:
        return
    from utils import auto_ai
    auto_ai.kick()  # the minute loop of the automatic AI analysis (starts once, runs in the background)
    prof = student_profile(me["_id"])
    if prof is None:
        st.error("Your account was not found. Please contact the school administration.")
        return
    st.markdown(CSS, unsafe_allow_html=True)
    if st.session_state.get("st_toast"):
        st.toast(st.session_state.pop("st_toast"), icon=":material/check_circle:")
    surveys = student_surveys(me["_id"])
    everything = messages_for("student", me["_id"])
    notes = [m for m in everything if is_announcement(m)]        # school announcements → Notifications
    msgs = [m for m in everything if not is_announcement(m)]     # teachers + help request answers → Messages
    page = student_menu(sum(1 for m in notes if not m["is_read"]), sum(1 for m in msgs if not m["is_read"]))
    dark = student_theme(me["_id"]) == "dark"  # each student's own choice, saved in the database
    if dark_mode_button(dark, "student_dark_btn"):  # the same button as in the Admin panel, styled like Log out
        set_student_theme(me["_id"], "light" if dark else "dark")
        st.rerun()
    if dark:
        apply_dark_mode()
    topbar(page, f"{prof['first_name']} {prof['last_name']}")
    if page == "Dashboard":
        cards = [{"when": m["created_at"][:16], "title": m["title"], "text": m["body"][:110],
                  "category": "School announcement", "icon": "bell", "read": bool(m["is_read"])} for m in notes]
        dashboard_page(me, prof, surveys, cards, msgs)
    elif page == "My Surveys":
        surveys_page(me, prof, surveys)
    elif page == "Notifications":
        notifications_page(me, notes)
    elif page == "Messages":
        messages_page(me, msgs)
    elif page == "Help Request":
        help_page(me, prof)
    else:
        account_page(me, prof)
