"""
VisionMap AI – Admin: About (7 Dec, updated 8 Dec: automatic AI, Messages, private teacher–student messages).

What the system is, how it works, who sees what, the privacy rules and the AI rules.
The numbers in "The system today" are read from the database (nothing invented).
"""
import html

import streamlit as st

from utils.database import get_conn
from utils.storage import school_info
from utils.styles import BLUE, GREEN, NAVY, ORANGE, PINK, PURPLE, RED, _html, page_title, svg_icon

CSS = _html(f"""
<style>
.vm-ab-hero {{ background:linear-gradient(135deg,{NAVY} 0%,#2B3F8F 55%,{PURPLE} 100%); border-radius:20px; color:#fff;
  padding:26px 30px; margin-bottom:16px; position:relative; overflow:hidden; }}
.vm-ab-hero h2 {{ color:#fff; margin:0; font-size:1.7rem; padding:0; }}
.vm-ab-hero .slogan {{ color:#C9F2D6; font-weight:700; margin-top:4px; }}
.vm-ab-hero p {{ color:#E3E8FF; margin:10px 0 0 0; max-width:760px; line-height:1.55; }}
.vm-ab-hero .tags span {{ display:inline-block; background:rgba(255,255,255,.14); border:1px solid rgba(255,255,255,.25);
  border-radius:20px; padding:3px 12px; font-size:.76rem; font-weight:700; margin:12px 6px 0 0; }}
.vm-ab-h {{ display:flex; align-items:center; gap:10px; font-weight:800; font-size:1.15rem; color:{NAVY};
  margin:22px 0 10px 0; }}
.vm-ab-h span {{ width:34px; height:34px; border-radius:10px; display:inline-flex; align-items:center;
  justify-content:center; background:linear-gradient(135deg,{PURPLE},{BLUE}); }}
.vm-ab-flow {{ display:grid; grid-template-columns:repeat(4,1fr); gap:12px; }}
@media (max-width:1000px) {{ .vm-ab-flow {{ grid-template-columns:repeat(2,1fr); }} }}
.vm-ab-step {{ background:#fff; border-radius:16px; padding:14px 16px; box-shadow:0 2px 12px rgba(15,37,87,.07);
  border-top:4px solid var(--c); }}
.vm-ab-step .n {{ width:28px; height:28px; border-radius:50%; background:var(--c); color:#fff; font-weight:800;
  display:inline-flex; align-items:center; justify-content:center; font-size:.85rem; }}
.vm-ab-step b {{ display:block; margin:8px 0 4px 0; color:{NAVY}; }}
.vm-ab-step div {{ font-size:.86rem; color:#4A5368; line-height:1.45; }}
.vm-ab-roles {{ display:grid; grid-template-columns:repeat(4,1fr); gap:12px; }}
@media (max-width:1000px) {{ .vm-ab-roles {{ grid-template-columns:repeat(2,1fr); }} }}
.vm-ab-role {{ background:#fff; border-radius:16px; padding:16px; box-shadow:0 2px 12px rgba(15,37,87,.07); }}
.vm-ab-role .top {{ display:flex; align-items:center; gap:10px; font-weight:800; color:{NAVY}; font-size:1.02rem; }}
.vm-ab-role .ic {{ width:36px; height:36px; border-radius:12px; background:var(--c); display:inline-flex;
  align-items:center; justify-content:center; }}
.vm-ab-role ul {{ margin:10px 0 0 0; padding-left:0; list-style:none; font-size:.85rem; line-height:1.5; }}
.vm-ab-role li {{ margin-bottom:4px; }}
.vm-ab-role li.y:before {{ content:"✓ "; color:{GREEN}; font-weight:800; }}
.vm-ab-role li.n:before {{ content:"✕ "; color:{RED}; font-weight:800; }}
.vm-ab-role li.p:before {{ content:"🔒 "; }}
.vm-ab-rules {{ display:grid; grid-template-columns:repeat(2,1fr); gap:12px; }}
@media (max-width:1000px) {{ .vm-ab-rules {{ grid-template-columns:1fr; }} }}
.vm-ab-rule {{ display:flex; gap:12px; background:#fff; border-radius:14px; padding:14px 16px;
  box-shadow:0 2px 12px rgba(15,37,87,.07); }}
.vm-ab-rule .ic {{ min-width:38px; height:38px; border-radius:12px; background:#F1ECFD; display:flex; align-items:center;
  justify-content:center; }}
.vm-ab-rule b {{ color:{NAVY}; }}
.vm-ab-rule div div {{ font-size:.86rem; color:#4A5368; line-height:1.45; margin-top:2px; }}
.vm-ab-facts {{ display:grid; grid-template-columns:repeat(6,1fr); gap:10px; }}
@media (max-width:1000px) {{ .vm-ab-facts {{ grid-template-columns:repeat(3,1fr); }} }}
.vm-ab-fact {{ background:#fff; border-radius:14px; padding:12px; text-align:center; box-shadow:0 2px 12px rgba(15,37,87,.07); }}
.vm-ab-fact b {{ display:block; font-size:1.5rem; color:{PURPLE}; }}
.vm-ab-fact span {{ font-size:.72rem; color:#6B7489; text-transform:uppercase; letter-spacing:.5px; font-weight:700; }}
.vm-ab-tech {{ display:flex; flex-wrap:wrap; gap:8px; }}
.vm-ab-tech span {{ background:#fff; border:1px solid #E3E7EF; border-radius:12px; padding:8px 12px; font-size:.85rem; }}
.vm-ab-tech span b {{ color:{NAVY}; }}
</style>
""")

FLOW = [
    (PURPLE, "Create a survey", "The Admin builds a short survey (up to 10 questions) for one lesson, subject and its classes."),
    (BLUE, "Students log in", "Students open VisionMap AI on their phone and log in: the survey of their class is "
                              "waiting in My Surveys."),
    (GREEN, "Answer anonymously", "Students answer. Their answers are saved without their name."),
    (ORANGE, "The app calculates", "Percentages and charts are calculated by the app from the real answers."),
    (PINK, "The AI explains", "Automatically, about every minute while new answers arrive (and once more when the survey closes), "
                              "the AI explains the grouped results: what was understood, what was difficult, ideas."),
    (PURPLE, "The Admin reviews", "When the survey has closed, the Admin reads the final AI report and sends it once "
                                  "(Surveys or Notifications → Teacher Reports AI)."),
    (BLUE, "The teacher acts", "Only that survey's teacher reads the report inside the app and sends an action plan to "
                               "the School Administration."),
    (GREEN, "Progress is visible", "Next surveys show whether understanding improved, week by week (Analytics)."),
]

ROLES = [
    ("Admin", "settings", NAVY, [
        ("y", "Manages school, classes, accounts and passwords"), ("y", "Creates, publishes and closes surveys"),
        ("y", "Sees grouped results, analytics and AI reports"), ("y", "Sends AI reports and messages"),
        ("y", "Reads messages students and teachers write to the school"),
        ("n", "Never reads messages between teachers and students"),
        ("n", "Never sees single anonymous answers (only grouped results)")]),
    ("Teacher", "teacher", PURPLE, [
        ("y", "Sees grouped results of their own classes"), ("y", "Receives AI reports sent by the Admin"),
        ("y", "Writes action plans"), ("y", "Messages own classes and writes to the School Administration"),
        ("y", "Sees the student list of own classes (no email, no participation)"),
        ("n", "Never sees names with answers or single answers"),
        ("n", "Never sees other teachers' reports")]),
    ("Student", "cap", BLUE, [
        ("y", "Answers surveys of their own class"), ("y", "Gets a private answer code to change answers"),
        ("y", "Can ask the school or a teacher for help"),
        ("y", "Can write to the School Administration and receives school messages"),
        ("p", "Their name is never stored with their answers")]),
    ("Parent", "users", PINK, [
        ("y", "Follows their own child's participation"), ("y", "Sees support plans the Admin shares"),
        ("y", "Receives school messages; writes to the School Administration and to their child's teachers"),
        ("n", "Never sees any survey question or answer"),
        ("p", "Only children linked by the Admin")]),
]

PRIVACY = [
    ("lock", "Anonymous answers", "WHO answered and WHAT was answered are kept in two separate tables. The answers table "
                                 "has no student column and only stores the day, not the time."),
    ("shield", "Minimum of 5 responses", "Results, charts, AI analyses and reports are hidden when a group has fewer "
                                         "than 5 responses, so no single student can be recognised."),
    ("eye", "No single answers for teachers and parents", "Teachers see only grouped charts. Written answers are "
                                                          "summarised by the AI, never shown one by one."),
    ("alert", "Every sensitive look is logged", "Opening the password safe, sending AI reports and account changes "
                                                "are written to the Access Logs, which cannot be edited. Nobody, not even "
                                                "the Admin, can open single anonymous answers in the app."),
    ("key", "Secure passwords", "Passwords are stored as PBKDF2 hashes. Only the Admin can reset them, a new password "
                                "is shown once and is never written into a message."),
    ("help", "Help only when asked", "A student's name reaches the school only if the student asks for help "
                                     "themselves. Their survey answers are never attached."),
    ("message", "Private teacher–student messages", "Messages between a teacher and their students stay between them. "
                                                    "The Admin sees only its own messages and the ones written to the "
                                                    "School Administration. A help request deleted by a student "
                                                    "disappears for the Admin and the teacher too."),
    ("check", "One question, one answer", "Each help request and each message to the School Administration gets "
                                          "one answer, then it is Resolved. A student can edit or delete a request "
                                          "only until the school opens it; a message only until it is read."),
    ("chart", "No teacher ranking", "Classes, subjects and surveys are compared. Teachers are never ranked against "
                                    "each other: the goal is to help, not to judge."),
    ("check", "Clearly marked demo data", "The competition prototype uses sample names (Student 1 Demo …) and "
                                          "example.com emails. No real student data is shown."),
]

AI_RULES = [
    ("Numbers come from the app", "Every percentage and count is calculated from the database. The AI only explains them."),
    ("Grouped data only", "The AI receives statistics and anonymous written comments of at least 5 responses, never names."),
    ("Automatic, but never twice", "Analyses run by themselves about every minute while answers arrive. The same answers are "
                                    "never analysed twice, and each analysis shows when it was last updated."),
    ("A human decides", "AI reports reach a teacher only after the Admin has read and sent them. Teachers read them "
                        "in the app (no PDF, no email)."),
    ("It can be switched off", "The Admin can turn the AI off. All numbers, charts and reports keep working without it."),
]

TECH = [("Python", "programming language"), ("Streamlit", "web interface"), ("SQLite", "database"),
        ("Plotly", "interactive charts"), ("ReportLab", "PDF exports of tables"), ("Groq API", "AI (open models)"),
        ("PBKDF2 + Fernet", "password security"), ("GitHub", "version control")]


def _facts():
    conn = get_conn()
    try:
        q = lambda sql: conn.execute(sql).fetchone()[0]
        return [(q("SELECT COUNT(*) FROM students WHERE active = 1"), "Students"),
                (q("SELECT COUNT(*) FROM teachers WHERE active = 1"), "Teachers"),
                (q("SELECT COUNT(*) FROM classes"), "Classes"),
                (q("SELECT COUNT(*) FROM surveys WHERE status != 'draft'"), "Surveys"),
                (q("SELECT COUNT(*) FROM responses"), "Anonymous answers"),
                (q("SELECT COUNT(*) FROM ai_insights WHERE shared_at IS NOT NULL"), "AI reports sent")]
    finally:
        conn.close()


def _h(icon, text):
    return f"<div class='vm-ab-h'><span>{svg_icon(icon, 18, '#fff')}</span>{html.escape(text)}</div>"


def about_section():
    if not st.session_state.get("host_ok"):
        st.error("Only the Admin can open this page.")
        st.stop()
    st.markdown(CSS, unsafe_allow_html=True)
    page_title("About VisionMap AI", "help")
    school = school_info()
    st.markdown(
        "<div class='vm-ab-hero'><h2>VisionMap AI</h2>"
        "<div class='slogan'>Understand Better. Teach Smarter. Improve Together.</div>"
        "<p>VisionMap AI collects short, anonymous student feedback after lessons and turns it into clear percentages, "
        "charts and AI explanations. Teachers learn which topics were understood and which need another explanation; "
        "the school follows progress week by week, without ever exposing a single student.</p>"
        f"<div class='tags'><span>{html.escape(school['school_name'])}</span>"
        f"<span>Academic year {html.escape(school['academic_year'].replace('/', '–'))}</span>"
        "<span>firSTep competition prototype</span><span>Interface in English</span></div></div>",
        unsafe_allow_html=True)

    st.markdown(_h("chart", "The system today"), unsafe_allow_html=True)
    st.markdown("<div class='vm-ab-facts'>" + "".join(
        f"<div class='vm-ab-fact'><b>{n}</b><span>{html.escape(label)}</span></div>" for n, label in _facts())
        + "</div>", unsafe_allow_html=True)
    st.caption("Live numbers from the database.")

    st.markdown(_h("trend", "How it works"), unsafe_allow_html=True)
    st.markdown("<div class='vm-ab-flow'>" + "".join(
        f"<div class='vm-ab-step' style='--c:{c}'><span class='n'>{i}</span><b>{html.escape(t)}</b>"
        f"<div>{html.escape(d)}</div></div>" for i, (c, t, d) in enumerate(FLOW, start=1)) + "</div>",
        unsafe_allow_html=True)

    st.markdown(_h("users", "Who sees what"), unsafe_allow_html=True)
    st.markdown("<div class='vm-ab-roles'>" + "".join(
        f"<div class='vm-ab-role' style='--c:{c}'><div class='top'><span class='ic'>{svg_icon(i, 20, '#fff')}</span>"
        f"{html.escape(name)}</div><ul>" + "".join(f"<li class='{k}'>{html.escape(t)}</li>" for k, t in items)
        + "</ul></div>" for name, i, c, items in ROLES) + "</div>", unsafe_allow_html=True)

    st.markdown(_h("shield", "Privacy rules"), unsafe_allow_html=True)
    st.markdown("<div class='vm-ab-rules'>" + "".join(
        f"<div class='vm-ab-rule'><div class='ic'>{svg_icon(i, 20, PURPLE)}</div><div><b>{html.escape(t)}</b>"
        f"<div>{html.escape(d)}</div></div></div>" for i, t, d in PRIVACY) + "</div>", unsafe_allow_html=True)

    st.markdown(_h("sparkles", "How the AI is used"), unsafe_allow_html=True)
    st.markdown("<div class='vm-ab-rules'>" + "".join(
        f"<div class='vm-ab-rule'><div class='ic'>{svg_icon('bulb', 20, PURPLE)}</div><div><b>{html.escape(t)}</b>"
        f"<div>{html.escape(d)}</div></div></div>" for t, d in AI_RULES) + "</div>", unsafe_allow_html=True)

    st.markdown(_h("settings", "Technology"), unsafe_allow_html=True)
    st.markdown("<div class='vm-ab-tech'>" + "".join(
        f"<span><b>{html.escape(n)}</b> · {html.escape(d)}</span>" for n, d in TECH) + "</div>", unsafe_allow_html=True)

    st.markdown(_h("school", "Contact"), unsafe_allow_html=True)
    st.markdown(f"**{html.escape(school['school_name'])}** · {html.escape(school['school_email'])}"
                + (f" · {html.escape(school['school_website'])}" if school["school_website"] else ""))
    st.caption("VisionMap AI · built for the firSTep competition · all data shown in demo mode is sample data.")
