"""
VisionMap AI – Student panel (redesign 7 Dec).

Menu: Overview · My Surveys · Survey History · Notifications · Messages · Help Request · My Account
Privacy (unchanged): WHO answered (completions) and WHAT was answered (responses, no name) are saved
separately. A student sees their own answers only with their private answer code.
Every data function checks the logged-in student on the server (utils/student_data.py, utils/storage.py).
"""
import hashlib
import html
import secrets
from datetime import datetime

import pandas as pd
import streamlit as st

from utils.auth import check_password
from utils.config import (
    DEFAULT_QUESTIONS, MAX_ANSWER_CHARS, QUESTION_BANK, RESPONSE_COLS, RESPONSES_FILE, STUDENTS_FILE, STUDENT_COLS,
    SUBJECTS, SURVEYS_FILE, SURVEY_COLS,
)
from utils.notifications import HELP_CATEGORIES, PRIORITIES, ask_for_help, mark_all_read, mark_message_read, \
    messages_for, request_password
from utils.storage import AlreadySubmitted, NotAllowed, SurveyNotAvailable, load_data, school_info, session_ok, \
    submit_survey, update_answers
from utils.student_data import (
    mark_notifications_read, student_help_requests, student_notifications, student_password_requests,
    student_profile, student_surveys,
)
from utils.styles import BLUE, GREEN, NAVY, ORANGE, PURPLE, RED, _html, badge, menu_title, page_title, plural, \
    stat_cards, svg_icon, topbar

PAGES = ["Overview", "My Surveys", "Survey History", "Notifications", "Messages", "Help Request", "My Account"]
ICONS = {"Overview": ":material/dashboard:", "My Surveys": ":material/assignment:",
         "Survey History": ":material/history:", "Notifications": ":material/notifications:",
         "Messages": ":material/mail:", "Help Request": ":material/support:", "My Account": ":material/account_circle:"}
STATE_BADGE = {"done": ("✓ SUCCESSFULLY DONE", "green"), "open": ("PENDING", "orange"),
               "due_soon": ("⏰ DUE SOON", "purple"), "overdue": ("✗ NOT DONE · OVERDUE", "red")}
HELP_BADGE = {"new": ("NEW", "purple"), "in_progress": ("IN PROGRESS", "orange"), "resolved": ("RESOLVED", "green"),
              "closed": ("CLOSED", "grey")}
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
        if ok:
            me = students[students["username"] == username.strip().lower()]
            if me.empty or not check_password(password, me.iloc[0]["password"]):
                st.error("Wrong username or password.")
            elif me.iloc[0]["active"] == "no":
                st.error("This account has been disabled. Please contact the school administration.")
            else:
                st.session_state["student_user"] = me.iloc[0]["username"]
                st.session_state["student_version"] = me.iloc[0]["session_version"]
                st.session_state["student_page"] = "Overview"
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
def survey_form(survey, form_key, old=None):
    """Shows the questions. Returns (answers, wants_help), "cancel", or None."""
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
        if old is None:
            st.divider()
            wants_help = st.checkbox(":material/support: I would like extra help. The school may contact me.")
            st.caption("Only if you tick this, your name is shared with the school (never your answers).")
        c1, c2 = st.columns(2)
        cancel = c1.form_submit_button("Cancel", use_container_width=True)
        sent = c2.form_submit_button(":material/send: Submit survey" if old is None else ":material/save: Save changes",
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


def overview_page(me, prof, surveys, notes):
    school = school_info()
    now = datetime.now()
    st.markdown(f"<div class='vm-welcome'><div><h2>Welcome, {html.escape(prof['first_name'])}!</h2>"
                f"<p>{html.escape(prof['first_name'] + ' ' + prof['last_name'])} · Class {html.escape(prof['class'])} · "
                f"{html.escape(school['school_name'])}</p></div><div class='clock'><b>{now:%H:%M}</b>"
                f"<span>{now:%A, %d %B %Y}</span></div></div>", unsafe_allow_html=True)
    total = len(surveys)
    done = sum(1 for s in surveys if s["state"] == "done")
    pending = sum(1 for s in surveys if s["state"] in ("open", "due_soon"))
    rate = round(done / total * 100) if total else 0
    stat_cards([(total, "Assigned surveys", "navy", "clipboard"), (done, "Completed", "green", "check"),
                (pending, "Pending", "orange", "clock"), (f"{rate}%", "Completion rate", "purple", "chart")])
    left, right = st.columns([1, 1.25], gap="large")
    with left:
        with st.container(border=True):
            st.markdown(_h("users", "My profile"), unsafe_allow_html=True)
            initials = html.escape((prof["first_name"][:1] + prof["last_name"][:1]).upper())
            st.markdown(f"<div class='vm-st-prof'><div class='vm-st-av'>{initials}</div><div><b style='font-size:1.1rem;"
                        f"color:{NAVY}'>{html.escape(prof['first_name'] + ' ' + prof['last_name'])}</b><br>"
                        f"{badge('STUDENT', 'blue')} {badge('CLASS ' + prof['class'], 'purple')}</div></div>"
                        + _kv([("Class / grade", prof["class"]), ("School", school["school_name"])]),
                        unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown(_h("trend", "My survey progress"), unsafe_allow_html=True)
            st.markdown(f"<div class='vm-ring'>{_ring(rate)}<div class='txt'><b>Your survey completion: {rate}%</b>"
                        f"<span>{done} of {plural(total, 'survey')} done"
                        + (f" · {pending} still open" if pending else " · great job!") + "</span></div></div>",
                        unsafe_allow_html=True)
            if pending and st.button(":material/edit_note: Answer my open surveys", type="primary",
                                     use_container_width=True, key="ov_go"):
                _go("My Surveys", st_filter="Pending")
    with right:
        with st.container(border=True):
            st.markdown(_h("bell", "Recent activity"), unsafe_allow_html=True)
            recent = notes + [{"key": f"done_{s['survey_id']}", "when": str(s["submitted_at"])[:16],
                               "category": "Completed", "title": f"You completed “{s['title']}”",
                               "text": f"{s['subject']} · thank you for your feedback!", "icon": "check", "read": True}
                              for s in surveys if s["state"] == "done"]
            _activity(sorted(recent, key=lambda n: n["when"], reverse=True), 7)
            if st.button("See all notifications", key="ov_notes", use_container_width=True):
                _go("Notifications")
    st.caption("🔒 Your answers are anonymous. Teachers and the school only see grouped results, never your name "
               "next to your answers.")


def surveys_page(me, prof, surveys):
    if st.session_state.get("student_survey"):
        return survey_detail(me, prof, surveys)
    page_title("My Surveys", "clipboard")
    st.caption(f"Surveys sent to class {prof['class']}. Only surveys of your own class are shown.")
    if not surveys:
        st.info("No surveys have been sent to your class yet.")
        return
    with st.container(border=True):
        f = st.columns([2, 1.3, 1.3])
        q = f[0].text_input("Search", placeholder="Title or subject…", key="st_q")
        subjects = sorted({s["subject"] for s in surveys} | set(SUBJECTS))
        subj = f[1].selectbox("Subject", ["All subjects"] + subjects, key="st_subj")
        kind = f[2].selectbox("Show", ["All surveys", "Pending", "Completed", "Overdue"], key="st_filter")
    view = surveys
    if q:
        view = [s for s in view if q.lower() in f"{s['title']} {s['subject']} {s['topic']}".lower()]
    if subj != "All subjects":
        view = [s for s in view if s["subject"] == subj]
    view = [s for s in view if kind == "All surveys" or
            (kind == "Pending" and s["state"] in ("open", "due_soon")) or
            (kind == "Completed" and s["state"] == "done") or (kind == "Overdue" and s["state"] == "overdue")]
    order = {"due_soon": 0, "open": 1, "done": 2, "overdue": 3}
    view = sorted(view, key=lambda s: (order[s["state"]], s["deadline"] or "9999"))
    st.caption(f"Showing {plural(len(view), 'survey')}.")
    if not view:
        st.info("No surveys match these filters.")
    for s in view:
        text, colour = STATE_BADGE[s["state"]]
        when = ("Submitted " + str(s["submitted_at"])[:16]) if s["state"] == "done" else (
            f"Deadline: {nice(s['deadline'])}" if s["deadline"] else "No deadline")
        st.markdown(f"<div class='vm-sv' style='--c:{_colour(s['subject'])}'><div class='top'><h4>"
                    f"{html.escape(s['title'])}</h4>{badge(text, colour)}</div><div class='meta'>"
                    f"{badge(s['subject'].upper(), 'blue')} &nbsp;Topic: {html.escape(s['topic'] or '—')} · "
                    f"Created by <b>{html.escape(s['teacher'] or 'School')}</b> · Class {html.escape(s['class'])}<br>"
                    f"Created {s['created_at'][:10]} · {when}</div></div>", unsafe_allow_html=True)
        if s["is_open"] and s["state"] != "done":
            if st.button(":material/edit_note: Open survey", key=f"open_{s['survey_id']}", type="primary"):
                _go("My Surveys", student_survey=s["survey_id"])
        elif s["state"] == "done":
            if st.button(":material/task_alt: View confirmation", key=f"conf_{s['survey_id']}"):
                confirmation_dialog(s)
        st.write("")


@st.dialog("Submission confirmation")
def confirmation_dialog(s):
    st.success(f"✓ “{s['title']}” was submitted successfully.")
    st.markdown(_kv([("Subject", s["subject"]), ("Created by", s["teacher"] or "School"),
                     ("Submitted", str(s["submitted_at"])[:16]), ("Status", "Successfully done")]),
                unsafe_allow_html=True)
    st.caption("Your answers were saved anonymously: they are not stored with your name. To see or change them "
               "while the survey is open, use your private answer code in Survey History → My answers.")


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
    result = survey_form(s, f"answers_{sid}")
    if result == "cancel":
        st.session_state.pop("student_survey", None)
        st.rerun()
    if result:
        answers, wants_help = result
        code = make_code()
        try:  # saved on the server: who answered, what was answered (no name) and the help request, all or nothing
            submit_survey(me["username"], sid, answers, wants_help, code_hash(code))
        except AlreadySubmitted:
            st.error("You have already submitted this survey.")
            return
        except SurveyNotAvailable as problem:
            st.error(str(problem))
            return
        st.session_state["last_code"] = (code, s["title"])
        st.session_state.pop("student_survey", None)
        _go("Survey History")


def history_page(me, surveys):
    page_title("Survey History", "clock")
    if st.session_state.get("last_code"):
        code, title = st.session_state["last_code"]
        st.balloons()
        st.success(f"Your survey has been submitted successfully! (“{title}”)")
        st.markdown(f"<div class='vm-code'><div>Your private answer code</div><div class='c'>{html.escape(code)}</div>"
                    "<div style='font-size:.85rem;opacity:.9'>Take a photo or write it down. Only with this code you can "
                    "see or change your answers while the survey is open. It cannot be shown again, because the "
                    "school does not know which answers are yours.</div></div>", unsafe_allow_html=True)
        if st.button(":material/check_circle: I saved my code", type="primary", key="code_saved"):
            st.session_state.pop("last_code", None)
            st.rerun()
    done = [s for s in surveys if s["state"] == "done"]
    if not done:
        st.info("You have not completed a survey yet.")
    else:
        st.caption(f"You completed {plural(len(done), 'survey')}.")
        w = [2.4, 1.2, 1.4, 1.5, 1.2]
        with st.container(key="vm_thead_sthist"):
            for col, head in zip(st.columns(w), ["Survey", "Subject", "Submitted", "Status", ""]):
                col.markdown(f"**{head.upper()}**")
        for s in sorted(done, key=lambda x: x["submitted_at"], reverse=True):
            with st.container(key=f"vm_row_sthist_{s['survey_id']}"):
                c = st.columns(w, vertical_alignment="center")
                c[0].markdown(f"<b>{html.escape(s['title'])}</b>", unsafe_allow_html=True)
                c[1].markdown(badge(s["subject"].upper(), "blue"), unsafe_allow_html=True)
                c[2].markdown(f"<span style='font-size:.85rem'>{str(s['submitted_at'])[:16]}</span>",
                              unsafe_allow_html=True)
                c[3].markdown(badge("✓ SUCCESSFULLY DONE", "green"), unsafe_allow_html=True)
                if c[4].button(":material/task_alt:", key=f"hist_{s['survey_id']}", help="View submission confirmation"):
                    confirmation_dialog(s)

    st.markdown(_h("key", "My answers (private answer code)"), unsafe_allow_html=True)
    st.caption("Enter the code you received after submitting. You can see your answers, and change them while the "
               "survey is open.")
    typed = st.text_input("Answer code", placeholder="e.g. 4F9-A1C", key="answer_code")
    if not typed:
        return
    responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
    found = responses[responses["code"] == code_hash(typed)]
    if found.empty:
        st.error("No answers found for this code. Please check it and try again.")
        return
    old = found.iloc[0]
    all_surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    srow = all_surveys[all_surveys["survey_id"] == old["survey_id"]]
    if srow.empty:
        st.error("The survey for this code no longer exists.")
        return
    s = srow.iloc[0]
    st.info(f"**{s['title']}** · {s['subject']} · answered on {old['timestamp']}")
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    if s["status"] == "published" and (not s["deadline"] or now_s <= s["deadline"]):
        st.caption(f"You can change your answers until {nice(s['deadline'])}.")
        result = survey_form(s, "edit_answers", old)
        if isinstance(result, tuple):
            try:
                update_answers(code_hash(typed), result[0])
                st.success("✅ Your answers were updated. They are still anonymous.")
            except SurveyNotAvailable as problem:
                st.error(str(problem))
        elif result == "cancel":
            st.session_state.pop("answer_code", None)
            st.rerun()
    else:
        st.warning("🔒 This survey is closed, so your answers can no longer be changed.")
        q_keys = [k for k in str(s["questions"]).split(",") if k in QUESTION_BANK] or DEFAULT_QUESTIONS
        for key in q_keys:
            st.markdown(f"**{QUESTION_BANK[key]['text']}**  \n{old.get(key, '') or '–'}")


@st.dialog("Notification")
def notification_dialog(n, me_id):
    st.markdown(f"**{html.escape(n['title'])}**")
    st.caption(f"{n['category']} · {n['when']}")
    st.write(n["text"])
    if n["key"].startswith("msg_"):
        st.caption("Open Messages to read the full message.")
    if not n["read"]:
        _mark(n, me_id)


def _mark(n, me_id):
    if n["key"].startswith("msg_"):
        mark_message_read(int(n["key"][4:]), "student", me_id)
    else:
        mark_notifications_read(me_id, [n["key"]])


def notifications_page(me, notes):
    page_title("Notifications", "bell")
    unread = [n for n in notes if not n["read"]]
    c1, c2 = st.columns([3, 1.2])
    c1.caption(f"{plural(len(unread), 'unread notification')} · only your own notifications are shown.")
    if unread and c2.button(":material/done_all: Mark all as read", use_container_width=True, key="nt_all"):
        mark_all_read("student", me["_id"])
        mark_notifications_read(me["_id"], [n["key"] for n in notes if not n["key"].startswith("msg_")])
        st.rerun()
    cat = st.segmented_control("Show", ["All", "Unread"], default="All", key="nt_show")
    shown = unread if cat == "Unread" else notes
    if not shown:
        st.info("No notifications.")
    for n in shown[:40]:
        with st.container(border=True):
            a, b = st.columns([5, 1.6], vertical_alignment="center")
            a.markdown(f"<div class='vm-act {'' if n['read'] else 'unread'}' style='border:none;padding:0'>"
                       f"<div class='ic'>{svg_icon(n['icon'], 18, PURPLE)}</div><div><b>{html.escape(n['title'])}</b>"
                       f"<div class='t'>{html.escape(n['text'][:110])}</div><div class='w'>"
                       f"{badge(n['category'].upper(), 'purple')} {n['when']} · {'Read' if n['read'] else 'Unread'}"
                       "</div></div></div>", unsafe_allow_html=True)
            x, y = b.columns(2)
            if x.button(":material/visibility:", key=f"ntv_{n['key']}", help="View details"):
                notification_dialog(n, me["_id"])
            if not n["read"] and y.button(":material/check:", key=f"ntr_{n['key']}", help="Mark as read"):
                _mark(n, me["_id"])
                st.rerun()


@st.dialog("Message", width="large")
def message_dialog(m, me_id):
    st.markdown(f"### {html.escape(m['title'])}")
    st.caption(f"From {m.get('sender') or 'School Admin'} (Administrator) · {m['created_at'][:16]} · "
               f"{m.get('category') or 'Message'} · {m.get('priority') or 'Normal'} priority")
    if m.get("category") == "AI Report":
        st.markdown(m["body"])
    else:
        st.markdown(f"<div style='white-space:pre-wrap;background:#F7F8FB;border:1px solid #E3E7EF;border-radius:12px;"
                    f"padding:12px 14px'>{html.escape(m['body'])}</div>", unsafe_allow_html=True)
    st.caption("Replies are not enabled for this message. For questions, use Help Request.")
    if not m["is_read"]:
        mark_message_read(m["id"], "student", me_id)


def messages_page(me, msgs):
    page_title("Messages", "message")
    unread = sum(1 for m in msgs if not m["is_read"])
    st.caption(f"Messages from the school. {plural(unread, 'unread message')}.")
    if not msgs:
        st.info("No messages yet.")
        return
    for m in msgs[:50]:
        new = not m["is_read"]
        a, b = st.columns([6, 1], vertical_alignment="center")
        a.markdown(f"<div class='vm-msg {'unread' if new else ''}'><div class='top'><span><b>"
                   f"{html.escape(m.get('sender') or 'School Admin')}</b> · Administrator</span>"
                   f"<span>{m['created_at'][:16]} · {'● Unread' if new else 'Read'}</span></div>"
                   f"<b>{html.escape(m['title'])}</b><div class='pv'>{html.escape(m['body'][:120])}"
                   f"{'…' if len(m['body']) > 120 else ''}</div></div>", unsafe_allow_html=True)
        if b.button(":material/open_in_full: Open", key=f"msg_{m['id']}", use_container_width=True):
            message_dialog(m, me["_id"])


def help_page(me, prof):
    page_title("Help Request", "help")
    st.caption("Contact the school administration if you have a problem or need help. Only you and the Admin can "
               "see your requests. Your survey answers are never attached.")
    with st.container(border=True):
        st.markdown(_h("help", "New help request"), unsafe_allow_html=True)
        with st.form(f"help_form_{me['_id']}", clear_on_submit=True):
            c1, c2, c3 = st.columns([1.4, 1.4, 1])
            category = c1.selectbox("Request category *", HELP_CATEGORIES)
            subject = c2.selectbox("Subject", ["—"] + list(SUBJECTS))
            priority = c3.selectbox("Priority", PRIORITIES, index=1)
            text = st.text_area("Description *", max_chars=800, height=110,
                                placeholder="e.g. I do not understand fractions and would like extra exercises.")
            sent = st.form_submit_button(":material/send: Submit request", type="primary")
        if sent:
            try:
                ask_for_help(me["_id"], category, text, "" if subject == "—" else subject, priority)
                st.success("Your request was sent. You will get a notification when the school answers.")
            except NotAllowed as problem:
                st.error(str(problem))
    st.markdown(_h("clock", "My requests"), unsafe_allow_html=True)
    reqs = student_help_requests(me["_id"])
    if not reqs:
        st.info("You have not sent a help request yet.")
    for h in reqs:
        with st.container(border=True):
            st.markdown(f"**{html.escape(h['category'])}** · {html.escape(h['subject'] or 'General')} &nbsp;"
                        f"{badge(*HELP_BADGE[h['status']])}", unsafe_allow_html=True)
            st.caption(f"Sent {h['created_on']}" + (f" · updated {h['updated_at'][:16]}" if h["updated_at"] else ""))
            st.write(h["description"] or "—")
            if h["response"]:
                st.markdown(f"<div class='vm-msg unread'><div class='top'><span><b>Answer from the school</b></span>"
                            f"<span>{h['response']['created_at'][:16]}</span></div><div class='pv' style='white-space:"
                            f"pre-wrap'>{html.escape(h['response']['body'])}</div></div>", unsafe_allow_html=True)
            else:
                st.caption("No answer yet.")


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
def student_menu(unread):
    current = st.session_state.get("student_page", "Overview")
    menu_title("STUDENT")
    for page in PAGES:
        label = f"{ICONS[page]}  {page}" + (f"  ({unread})" if page == "Notifications" and unread else "")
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
    prof = student_profile(me["_id"])
    if prof is None:
        st.error("Your account was not found. Please contact the school administration.")
        return
    st.markdown(CSS, unsafe_allow_html=True)
    surveys = student_surveys(me["_id"])
    msgs = messages_for("student", me["_id"])
    notes = student_notifications(me["_id"], prof["username"], surveys, msgs)
    page = student_menu(sum(1 for n in notes if not n["read"]))
    topbar(page, f"{prof['first_name']} {prof['last_name']}")
    if page == "Overview":
        overview_page(me, prof, surveys, notes)
    elif page == "My Surveys":
        surveys_page(me, prof, surveys)
    elif page == "Survey History":
        history_page(me, surveys)
    elif page == "Notifications":
        notifications_page(me, notes)
    elif page == "Messages":
        messages_page(me, msgs)
    elif page == "Help Request":
        help_page(me, prof)
    else:
        account_page(me, prof)
