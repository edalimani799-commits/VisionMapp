"""
VisionMap AI – Admin: Surveys.

Screens (all inside the Admin panel, only for a logged-in Admin):
  list      the survey table with filters, status tabs and a ⋮ menu per survey
  builder   3 steps: Details -> Questions -> Review (saves itself while you type)
  detail    tabs: Overview, Results, AI Insights, Responses, Report
Plus the AI Insights page and the Question bank window.

Rules:
  - Question 1 is always the understanding question; it counts inside the 10-question limit.
  - Bank questions are COPIED into a survey, so a later bank change never changes a survey.
  - After the first response a survey's questions and settings are locked.
  - A survey closes by itself when its deadline passes (worked out on the server on every load).
  - Individual answers are anonymous, hidden below 5 answers, and every opening is logged.
  - All numbers are calculated by the app. The AI only explains them and can be switched off.
"""
import html
import json
import secrets
from datetime import date, datetime, timedelta
from io import BytesIO

import pandas as pd
import plotly.express as px
import streamlit as st

from utils import auto_ai
from utils.ai import AIUnavailable, ai_ready, ai_switched_on, ask_assistant_stream, confidence, generate_insight, \
    generate_research
from utils.config import CLASSES, COMPLETION_COLS, COMPLETIONS_FILE, QUESTION_BANK, SUBJECTS, SURVEYS_FILE, \
    SURVEY_COLS, TEACHERS_FILE, TEACHER_COLS, answer_label
from utils.exports import export_buttons, paginate
from utils.storage import (
    NotAllowed, add_custom_question, archive_survey, autosave_survey_form, autosaved_survey_forms, bank_questions,
    bank_question_used, class_sizes, class_subject_teachers, close_survey, completions_by_survey_class,
    delete_autosave, delete_survey, duplicate_survey, latest_insights, load_data, log_answers_view, publish_survey,
    reopen_survey, restore_survey, save_bank_question, save_data, save_insight, set_bank_question_active,
    set_setting, set_survey_owner, survey_delete_summary, survey_is_active, survey_response_counts, survey_responses,
    survey_state, update_survey,
)
from utils.styles import plural, BLUE, GREEN, NAVY, ORANGE, PINK, PURPLE, RED, _html, badge, page_title, stat_cards, svg_icon, \
    status_tabs

try:  # drag and drop for the question order (pip install streamlit-sortables)
    from streamlit_sortables import sort_items
except ImportError:
    sort_items = None

MAX_QUESTIONS = 10
MIN_GROUP = 5
STANDARD = "understood"
TYPES = {"Multiple choice": "choice", "Checkboxes": "multiple", "Short answer": "text", "Paragraph": "paragraph",
         "Rating 1–5": "scale", "Yes / No": "yesno"}
WRITTEN = ("text", "paragraph")
TYPE_NAMES = {v: k for k, v in TYPES.items()}
STATE_NAME = {"draft": "Draft", "open": "Active", "closed": "Closed", "archived": "Archived"}
STATE_PILL = {"draft": ("DRAFT", "grey"), "open": ("ACTIVE", "green"), "closed": ("CLOSED", "orange"),
              "archived": ("ARCHIVED", "dark")}
TEMPLATES = {
    "Lesson check": ["Which part of the lesson was the hardest for you?",
                     "Which topic would you like to review again?",
                     "How confident are you solving a similar problem on your own?",
                     "Were there enough examples?", "Would you like extra practice on this topic?"],
    "Teaching style": ["How clear were the explanations? (1 = not clear, 5 = very clear)",
                       "Were there enough examples?", "How was the pace of the lesson?",
                       "Which methods helped you most?", "Does the teacher check whether you understood?"],
    "Homework and materials": ["How helpful were the lesson materials? (1 = not helpful, 5 = very helpful)",
                               "How was the amount of homework?", "Was the homework related to the lesson?",
                               "Which materials helped you most?"],
    "Revision and exam readiness": ["How ready do you feel for a test on this topic? (1 = not ready, 5 = fully ready)",
                                    "Which topic should be revised before the exam?",
                                    "How do you usually revise for a test?",
                                    "Do you have a plan for revising this topic before the exam?",
                                    "Would a short review before the next lesson help you?"],
    "Classroom engagement and support": ["How engaged did you feel in this lesson? (1 = not at all, 5 = very)",
                                         "Do you feel comfortable asking questions in class?",
                                         "Was there enough time to practise?", "What made it hard to focus?",
                                         "Which kind of support would help you?"],
}
DRAG_STYLE = """
.sortable-component { background: transparent; border: none; padding: 0; }
.sortable-item, .sortable-item:hover { background: #F7F4FE; color: #2B3447; border: 1px solid #E5DCFB;
  border-radius: 12px; font-family: "Source Sans Pro", "Source Sans 3", sans-serif; text-align: left; font-size: 14px; font-weight: 600; padding: 8px 12px; }
"""
TEMPLATE_ICONS = {"Lesson check": "fact_check", "Teaching style": "co_present", "Homework and materials": "menu_book",
                  "Revision and exam readiness": "event_note", "Classroom engagement and support": "diversity_3"}

CSS = _html(f"""
<style>
.vm-pill.dark {{ background:#3A4256; color:#fff; }}
[class*="st-key-vm_row_sv"] .vm-pill {{ white-space:nowrap; }}
/* action icons: six equal, compact buttons that always stay inside the row */
[class*="st-key-vm_row_sv"] [data-testid="stColumn"]:last-child [data-testid="stHorizontalBlock"] {{ gap:4px !important;
  flex-wrap:nowrap !important; }}
[class*="st-key-vm_row_sv"] [data-testid="stColumn"]:last-child [data-testid="stColumn"] {{ min-width:0 !important;
  flex:0 0 auto !important; width:auto !important; }}
[class*="st-key-vm_row_sv"] [data-testid="stColumn"]:last-child button {{ width:34px !important; min-width:34px !important;
  height:34px; min-height:34px; padding:0 !important; }}
.vm-bar {{ height:7px; background:#E6E9F0; border-radius:6px; overflow:hidden; margin-top:3px; }}
.vm-bar span {{ display:block; height:100%; background:{GREEN}; border-radius:6px; }}
.vm-small {{ font-size:.8rem; color:#6B7489; }}
.vm-ins-grid {{ display:grid; grid-template-columns:repeat(2,1fr); gap:12px; margin:8px 0; }}
@media (max-width: 900px) {{ .vm-ins-grid {{ grid-template-columns:1fr; }} }}
.vm-ins {{ background:#fff; border-radius:16px; padding:14px 16px; border-top:5px solid var(--c);
  box-shadow:0 2px 12px rgba(15,37,87,.07); }}
.vm-ins-h {{ display:flex; align-items:center; gap:10px; font-weight:800; color:var(--c); font-size:1rem; }}
.vm-ins-i {{ width:32px; height:32px; border-radius:10px; background:var(--c); display:inline-flex; align-items:center;
  justify-content:center; }}
.vm-ins ul {{ margin:10px 0 0 0; padding-left:18px; color:#2B3447; font-size:.88rem; line-height:1.45; }}
.vm-ins li {{ margin-bottom:4px; }}
.vm-hero-ai {{ background:linear-gradient(120deg,{NAVY} 0%,{PURPLE} 60%,{BLUE} 100%); color:#fff; border-radius:18px;
  padding:18px 22px; margin-bottom:14px; display:flex; justify-content:space-between; align-items:center; gap:14px; }}
.vm-hero-ai h3 {{ color:#fff !important; margin:0; font-size:1.25rem; }}
.vm-hero-ai p {{ margin:4px 0 0 0; opacity:.9; font-size:.9rem; }}
.vm-hero-ai .slogan {{ font-weight:800; font-size:1.05rem; letter-spacing:-.2px; text-align:right; }}
[class*="st-key-vm_research"] {{ background:#fff; border-radius:18px; padding:16px 18px 10px 18px;
  box-shadow:0 2px 14px rgba(15,37,87,.08); border-top:5px solid {BLUE}; margin-bottom:12px; }}
[class*="st-key-vm_live_"] {{ background:#F3F0FD; border:1px solid #E5DCFB; border-radius:14px; padding:9px 12px;
  margin-right:6%; font-size:.88rem; color:#2B3447; }}
[class*="st-key-vm_live_"] p {{ margin:0 0 6px 0; font-size:.88rem; }}
[class*="st-key-aq_"] button {{ height:auto !important; min-height:58px; padding:8px 12px !important;
  background:#F7F4FE !important; border:1px solid #E5DCFB !important; border-radius:14px !important;
  justify-content:flex-start !important; text-align:left; color:#3B2A7A !important; }}
[class*="st-key-aq_"] button:hover {{ background:#EFE7FD !important; border-color:{PURPLE} !important; }}
[class*="st-key-aq_"] button p {{ white-space:normal !important; text-align:left; font-size:.78rem; line-height:1.3;
  color:#6B5BA8; }}
[class*="st-key-aq_"] button p strong {{ color:#3B2A7A; font-size:.86rem; }}
[class*="st-key-aq_"] button div {{ justify-content:flex-start !important; }}
[class*="st-key-vm_assistant"] {{ background:#fff; border-radius:18px; padding:16px 16px 6px 16px;
  box-shadow:0 2px 14px rgba(15,37,87,.10); border-top:5px solid {PURPLE}; }}
.vm-as-h {{ display:flex; align-items:center; gap:10px; font-weight:800; font-size:1.05rem; color:{NAVY}; }}
.vm-as-h span {{ width:36px; height:36px; border-radius:11px; display:inline-flex; align-items:center; justify-content:center;
  background:linear-gradient(135deg,{PURPLE},{BLUE}); }}
.vm-bubble {{ border-radius:14px; padding:9px 12px; margin:6px 0; font-size:.88rem; line-height:1.45; }}
.vm-bubble.me {{ background:{NAVY}; color:#fff; margin-left:18%; }}
.vm-bubble.ai {{ background:#F3F0FD; color:#2B3447; margin-right:6%; border:1px solid #E5DCFB; }}
.vm-bubble.ai p {{ margin:0 0 8px 0; }} .vm-bubble.ai p:last-child {{ margin-bottom:0; }}
.vm-bubble.ai ul {{ margin:4px 0 8px 0; padding-left:18px; }} .vm-bubble.ai li {{ margin-bottom:5px; }}
.vm-bubble.me {{ width:fit-content; max-width:82%; margin-left:auto; }}
.vm-review-head {{ display:flex; justify-content:space-between; align-items:center; background:#fff; border-radius:16px;
  padding:14px 20px; box-shadow:0 2px 12px rgba(15,37,87,.08); margin-bottom:14px; border-left:6px solid {PURPLE}; }}
.vm-review-head h3 {{ margin:2px 0 0 0; padding:0; font-size:1.3rem; }}
.vm-review-grid {{ display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-bottom:14px; }}
.vm-review-grid div {{ background:#fff; border:1px solid #E3E7EF; border-radius:12px; padding:10px 12px; }}
.vm-review-grid span {{ display:block; font-size:.72rem; color:#6B7489; text-transform:uppercase; letter-spacing:.5px;
  font-weight:700; }}
.vm-review-grid b {{ font-size:.9rem; color:#172033; }}
.vm-qtable {{ width:100%; border-collapse:separate; border-spacing:0; background:#fff; border-radius:12px; overflow:hidden;
  box-shadow:0 2px 10px rgba(15,37,87,.06); font-size:.86rem; }}
.vm-qtable th {{ background:{NAVY}; color:#fff; text-align:left; padding:9px 10px; font-size:.72rem; letter-spacing:.5px;
  text-transform:uppercase; }}
.vm-qtable td {{ padding:9px 10px; border-top:1px solid #EEF1F7; vertical-align:top; }}
.vm-qtable tr:hover td {{ background:#F7F8FC; }}
[class*="st-key-vm_wiz_footer"] {{ position:sticky; bottom:0; z-index:60; background:rgba(255,255,255,.96);
  backdrop-filter:blur(6px); border:1px solid #E3E7EF; border-radius:16px; padding:10px 14px;
  box-shadow:0 -6px 24px rgba(15,37,87,.10); margin-top:16px; }}
.vm-sv-cell {{ display:flex; align-items:center; gap:11px; }}
.vm-sv-av {{ min-width:38px; height:38px; border-radius:11px; color:#fff; font-weight:800; font-size:.8rem;
  display:flex; align-items:center; justify-content:center; box-shadow:0 2px 6px rgba(15,37,87,.18); }}
.vm-sv-t {{ font-weight:700; color:#172033; font-size:.93rem; line-height:1.25; }}
.vm-sv-txt {{ font-size:.86rem; color:#2B3447; }}
.vm-cls {{ display:flex; flex-wrap:wrap; gap:3px; }}
.vm-head-card {{ background:#fff; border-radius:16px; padding:16px 20px; display:flex; align-items:center; gap:16px;
  box-shadow:0 2px 12px rgba(15,37,87,.08); margin-bottom:10px; }}
.vm-head-card .vm-sv-av {{ min-width:54px; height:54px; font-size:1.05rem; border-radius:14px; }}
.vm-head-card h2 {{ margin:0; padding:0; font-size:1.4rem; color:{NAVY}; }}
.vm-err {{ color:{RED}; font-size:.82rem; font-weight:600; margin:-8px 0 8px 0; }}
.vm-steps2 {{ display:flex; gap:8px; margin:4px 0 14px 0; }}
.vm-steps2 div {{ flex:1; text-align:center; padding:8px; border-radius:10px; background:#E6E9F0; color:#5C6577;
  font-weight:700; font-size:.85rem; }}
.vm-steps2 div.on {{ background:{PURPLE}; color:#fff; }} .vm-steps2 div.done {{ background:#E3F6E8; color:#1C8A3B; }}
[class*="st-key-vm_form_head"] {{ background:#fff; border-radius:14px; border-top:10px solid {PURPLE};
  padding:18px 20px 8px 20px; box-shadow:0 2px 10px rgba(15,37,87,.08); }}
[class*="st-key-vm_q_"] {{ background:#fff; border-radius:14px; border-left:6px solid {BLUE};
  padding:14px 18px 6px 18px; box-shadow:0 2px 10px rgba(15,37,87,.06); margin-bottom:6px; }}
[class*="st-key-vm_q_std"] {{ border-left-color:{GREEN}; }}
.st-key-w_tpls {{ display:flex; flex-direction:row; flex-wrap:wrap; gap:8px; margin-bottom:10px; }}
.st-key-w_tpls > div {{ width:auto !important; }}
.st-key-w_tpls button {{ border-radius:999px !important; background:#F7F4FE !important; border:1px solid #E5DCFB !important;
  color:{PURPLE} !important; font-weight:700; padding:4px 14px !important; }}
.st-key-w_drag {{ background:#fff; border:1px dashed #C9BCF5; border-left:5px solid {PURPLE}; border-radius:16px;
  padding:14px 16px; margin-top:14px; }}
.st-key-sv_tabs [data-testid="stButtonGroup"] {{ display:flex; flex-wrap:nowrap; overflow-x:auto; gap:0;
  border-bottom:2px solid #E3E7EF; width:100%; }}
.st-key-sv_tabs [data-testid="stButtonGroup"] button {{ border:none !important; background:transparent !important;
  border-radius:0 !important; padding:10px 18px !important; white-space:nowrap; color:#5B6478 !important; font-weight:700;
  box-shadow:none !important; border-bottom:3px solid transparent !important; margin-bottom:-2px; }}
.st-key-sv_tabs [data-testid="stButtonGroup"] button[aria-checked="true"] {{ color:{PURPLE} !important;
  border-bottom:3px solid {PURPLE} !important; }}
[class*="st-key-vm_preview"] {{ background:#fff; border-radius:16px; padding:18px 22px; max-width:640px;
  margin:auto; box-shadow:0 2px 14px rgba(15,37,87,.10); }}
@media (max-width: 700px) {{ [class*="st-key-vm_thead_sv"] {{ display:none; }}
  [class*="st-key-vm_row_sv"] {{ border-radius:14px; margin-bottom:10px; }}
  [class*="st-key-vm_row_sv"] [data-testid="stHorizontalBlock"] {{ gap:10px !important; }}
  [class*="st-key-vm_row_sv"] [data-testid="stColumn"] [data-testid="stHorizontalBlock"] {{
    flex-direction:row !important; flex-wrap:nowrap !important; }}
  [class*="st-key-vm_row_sv"] [data-testid="stColumn"] [data-testid="stHorizontalBlock"] > [data-testid="stColumn"] {{
    min-width:0 !important; width:auto !important; flex:0 0 auto !important; }} }}
</style>
""")


# =====================================================================
#  small helpers
# =====================================================================
def _guard():
    """Every Surveys action is for the Admin only (checked on the server on every run)."""
    if not st.session_state.get("host_ok"):
        st.error("Only the Admin can open this page.")
        st.stop()


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _msg(kind, text):
    st.session_state["survey_msg"] = (kind, text)


def _show_msg():
    if st.session_state.get("survey_msg"):
        kind, text = st.session_state.pop("survey_msg")
        (st.success if kind == "ok" else st.error)(text)


def _do(action, ok_text):
    _guard()
    try:
        action()
        _msg("ok", ok_text)
    except NotAllowed as problem:
        _msg("error", str(problem))
    st.rerun()


def _go(view, sid=None):
    st.session_state["sv_view"] = view
    st.session_state["sv_id"] = sid


def _e(text):
    return html.escape(str(text))


def _parse(text):
    try:
        return datetime.strptime(str(text)[:16], "%Y-%m-%d %H:%M")
    except ValueError:
        try:
            return datetime.strptime(str(text)[:10], "%Y-%m-%d")
        except ValueError:
            return None


def _short(text):
    d = _parse(text)
    return d.strftime("%d %b %Y") if d else "—"


def _time_left(deadline, state):
    d = _parse(deadline)
    if d is None:
        return "No deadline"
    if state in ("draft", "archived"):
        return f"Due {d:%d %b}"
    seconds = (d - datetime.now()).total_seconds()
    if seconds > 0:
        days = int(seconds // 86400)
        if days >= 1:
            return f"Closes in {days} day{'s' if days > 1 else ''}"
        hours = int(seconds // 3600)
        return f"Closes in {hours} h" if hours else "Closes in < 1 h"
    ago = int(-seconds // 86400)
    return "Closed today" if ago == 0 else f"Closed {ago} day{'s' if ago > 1 else ''} ago"


def _progress(n, total):
    pct = min(100, round(n / total * 100)) if total else 0
    return (f"<span style='font-size:.85rem'><b>{n}</b>/{total}</span>"
            f"<div class='vm-bar'><span style='width:{pct}%'></span></div>")


AVATAR_COLOURS = [PURPLE, BLUE, GREEN, ORANGE, PINK, NAVY, "#16A3A3", "#C2410C"]


def _avatar(subject):
    words = [w for w in str(subject).split() if w]
    letters = ("".join(w[0] for w in words[:2]) if len(words) > 1 else str(subject)[:2]).upper() or "?"
    colour = AVATAR_COLOURS[sum(map(ord, str(subject))) % len(AVATAR_COLOURS)]
    return f"<span class='vm-sv-av' style='background:{colour}'>{_e(letters)}</span>"


def _class_pills(classes):
    names = [c for c in str(classes).split(",") if c]
    return "<div class='vm-cls'>" + "".join(badge(c, "purple") for c in names) + "</div>" if names else "—"


def _keys(row):
    return [k for k in str(row["questions"]).split(",") if k in QUESTION_BANK]


def _label(q, value):
    return q.get("labels", {}).get(value, value)


def load_surveys():
    """All surveys with their live state (a passed deadline = Closed), answers and expected answers."""
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    if surveys.empty:
        for col in ("state", "answered", "expected", "grade"):
            surveys[col] = []
        return surveys
    now_s = _now()
    counts = survey_response_counts()
    sizes = class_sizes()
    surveys["state"] = [survey_state(r, now_s) for _, r in surveys.iterrows()]
    surveys["answered"] = [counts.get(i, 0) for i in surveys["survey_id"]]
    surveys["expected"] = [sum(sizes.get(c, 0) for c in str(cl).split(",") if c) for cl in surveys["classes"]]
    surveys["grade"] = surveys["classes"].apply(lambda cl: ",".join(sorted({c[0] for c in str(cl).split(",") if c})))
    return surveys


# =====================================================================
#  LIFECYCLE WINDOWS
# =====================================================================
@st.dialog("Publish survey")
def publish_dialog(r):
    _guard()
    st.markdown(f"Publish **{_e(r['title'])}** to {_e(r['classes'].replace(',', ', '))}?")
    need = not r["deadline"] or r["deadline"] <= _now()
    day = None
    if need:
        st.warning("This survey needs a new deadline in the future.")
        day = st.date_input("Deadline (closes at 23:59)", value=date.today() + timedelta(days=3),
                            min_value=date.today(), key=f"pubd_{r['survey_id']}")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key=f"pubno_{r['survey_id']}"):
        st.rerun()
    if c2.button("Publish", type="primary", use_container_width=True, key=f"pubyes_{r['survey_id']}"):
        _do(lambda: publish_survey(r["survey_id"], f"{day} 23:59" if day else None),
            f"“{r['title']}” is published. Students can answer it now.")


@st.dialog("Close survey")
def close_dialog(r):
    _guard()
    st.markdown(f"Close **{_e(r['title'])}** now?")
    st.info(f"Students can no longer answer. Answers already sent are kept ({plural(r['answered'], 'answer')}).")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key=f"clno_{r['survey_id']}"):
        st.rerun()
    if c2.button("Close survey", type="primary", use_container_width=True, key=f"clyes_{r['survey_id']}"):
        _guard()
        try:
            close_survey(r["survey_id"])
            note = f"“{r['title']}” is closed. Answers already sent are kept."
            if r["answered"] >= MIN_GROUP and ai_ready():  # the last analysis is made automatically (if data changed)
                auto_ai.kick()
                note += " The final AI analysis is being prepared automatically."
            _msg("ok", note)
        except NotAllowed as problem:
            _msg("error", str(problem))
        st.rerun()


@st.dialog("Reopen survey")
def reopen_dialog(r):
    _guard()
    st.markdown(f"Reopen **{_e(r['title'])}**?")
    st.info(f"Answers already sent are kept ({plural(r['answered'], 'answer')}). Students who answered cannot answer twice.")
    day = st.date_input("New deadline (required, closes at 23:59)", value=date.today() + timedelta(days=3),
                        min_value=date.today() + timedelta(days=0), key=f"rod_{r['survey_id']}")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key=f"rono_{r['survey_id']}"):
        st.rerun()
    if c2.button("Reopen", type="primary", use_container_width=True, key=f"royes_{r['survey_id']}"):
        _do(lambda: reopen_survey(r["survey_id"], f"{day} 23:59"), f"“{r['title']}” is active again until {day:%d %b}.")


@st.dialog("Delete permanently")
def delete_dialog(r):
    _guard()
    sid = r["survey_id"]
    summary = survey_delete_summary(sid)
    lines = "".join(f"<li><b>{n}</b> {_e(what)}</li>" for what, n in summary.items())
    st.markdown(f"<div style='color:{RED};font-weight:800;font-size:1.05rem'>This cannot be undone.</div>"
                f"These will be deleted together with <b>{_e(r['title'])}</b>:<ul>{lines}</ul>"
                "All other surveys, students and teachers are kept.", unsafe_allow_html=True)
    typed = st.text_input("Type the survey name to confirm", key=f"deltype_{sid}", placeholder=r["title"])
    ok = typed.strip() == r["title"].strip()
    if typed and not ok:
        st.markdown("<div class='vm-err'>The name does not match.</div>", unsafe_allow_html=True)
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key=f"delno_{sid}"):
        st.rerun()
    if c2.button("Delete permanently", type="primary", use_container_width=True, disabled=not ok, key=f"delyes_{sid}"):
        def both():
            if survey_is_active(sid):  # checked on the server again
                raise NotAllowed("This survey is active and students may be answering it. Close it first.")
            if r["state"] != "archived":
                archive_survey(sid)
            delete_survey(sid)
        if st.session_state.get("sv_id") == sid:
            _go("list")
        _do(both, f"“{r['title']}” was deleted permanently.")


def _student_preview(keys):
    """What a student sees (nothing can be sent from here)."""
    with st.container(key=f"vm_preview_{secrets.token_hex(2)}"):
        st.markdown("##### :material/edit_note: Student view")
        for n, key in enumerate(keys, start=1):
            q = QUESTION_BANK[key] if isinstance(key, str) else key
            label = f"{n}. {q['text']}"
            uid = f"pv_{n}_{secrets.token_hex(2)}"
            if q["type"] in ("choice", "yesno"):
                options = q.get("options", []) if q["type"] == "choice" else ["Yes", "No"]
                st.radio(label, options, index=None, disabled=True, key=uid,
                         format_func=lambda o, q=q: _label(q, o))
            elif q["type"] == "multiple":
                st.markdown(f"**{label}**  \n*You can choose more than one.*")
                for i, o in enumerate(q.get("options", [])):
                    st.checkbox(o, disabled=True, key=f"{uid}_{i}")
            elif q["type"] == "scale":
                st.radio(label if "1 =" in label else label + "  (1 = low, 5 = high)", ["1", "2", "3", "4", "5"], index=None, horizontal=True,
                         disabled=True, key=uid)
            else:
                st.text_area(label, disabled=True, key=uid, height=130 if q["type"] == "paragraph" else 70)
                st.caption(":material/warning: Do not write your name or personal information.")
        st.checkbox(":material/support: I would like extra help. The school may contact me.", disabled=True, key=f"pvh_{secrets.token_hex(2)}")
        st.button("Submit", disabled=True, key=f"pvs_{secrets.token_hex(2)}")


@st.dialog("Preview", width="large")
def preview_dialog(r):
    _guard()
    st.caption(f"{r['title']} · {r['subject']} · {r['classes'].replace(',', ', ')}")
    _student_preview(_keys(r))


def _menu(r, prefix):
    """The ⋮ actions, depending on the survey's state."""
    sid, state, n = r["survey_id"], r["state"], r["answered"]

    def item(label, key, **kw):
        return st.button(label, key=f"{prefix}_{key}_{sid}", use_container_width=True, **kw)

    locked = n > 0
    if state in ("draft", "open"):
        if item(":material/edit: Edit", "edit", disabled=locked, help="Locked after first response" if locked else None):
            _open_builder(r)
            st.rerun()
    if state == "draft":
        if item(":material/preview: Preview", "prev"):
            preview_dialog(r)
        if item(":material/rocket_launch: Publish", "pub"):
            publish_dialog(r)
    if state in ("open", "closed") and prefix != "dt":
        if item(":material/bar_chart: View results", "res"):
            _go("detail", sid)
            st.rerun()
    if state == "open" and item(":material/lock: Close", "close"):
        close_dialog(r)
    if state == "closed" and item(":material/lock_open: Reopen", "reopen"):
        reopen_dialog(r)
    if state != "archived" and item(":material/content_copy: Duplicate", "dup"):
        _do(lambda: duplicate_survey(sid), f"A copy of “{r['title']}” was created as a Draft.")
    if state in ("open", "closed") and item(":material/inventory_2: Archive", "arch"):
        _do(lambda: archive_survey(sid), f"“{r['title']}” was archived. Its answers are kept.")
    if state == "archived" and item(":material/restore: Restore as Draft", "restore"):
        _do(lambda: restore_survey(sid), f"“{r['title']}” is a Draft again. Set a new deadline before publishing.")
    if state in ("draft", "archived") and item(":material/delete: Delete permanently" if state == "archived" else ":material/delete: Delete", "del"):
        delete_dialog(r)


# =====================================================================
#  LIST
# =====================================================================
def _row_actions(r, cell):
    """The icon buttons of a survey row (same style as Students / Teachers / Parents), with tooltips.
    A button that does not fit the survey's state is greyed out and says why."""
    sid, state, n = r["survey_id"], r["state"], int(r["answered"])
    a = cell.columns(6, gap="small")
    if a[0].button(":material/visibility:", key=f"sv_ov_{sid}", help="Overview" if state != "draft" else "Preview"):
        if state == "draft":
            preview_dialog(r)
        else:
            _go("detail", sid)
            st.session_state["sv_tab"] = "Overview"
            st.rerun()
    if a[1].button(":material/bar_chart:", key=f"sv_res_{sid}", help="Results" if n else "Results (no responses yet)",
                   disabled=state == "draft"):
        _go("detail", sid)
        st.session_state["sv_tab"] = "Results"
        st.rerun()
    if state == "closed":
        if a[2].button(":material/lock_open:", key=f"sv_cl_{sid}", help="Reopen"):
            reopen_dialog(r)
    elif state == "draft":
        if a[2].button(":material/rocket_launch:", key=f"sv_cl_{sid}", help="Publish"):
            publish_dialog(r)
    elif a[2].button(":material/lock:", key=f"sv_cl_{sid}", help="Close" if state == "open" else "Only Active surveys can be closed",
                     disabled=state != "open"):
        close_dialog(r)
    if state == "archived":
        if a[3].button(":material/restore:", key=f"sv_ar_{sid}", help="Restore as Draft"):
            _do(lambda: restore_survey(sid), f"“{r['title']}” is a Draft again. Set a new deadline before publishing.")
    elif a[3].button(":material/inventory_2:", key=f"sv_ar_{sid}",
                     help="Archive" if state in ("open", "closed") else "Only Active or Closed surveys can be archived",
                     disabled=state not in ("open", "closed")):
        _do(lambda: archive_survey(sid), f"“{r['title']}” was archived. Its answers are kept.")
    can_edit = state == "draft"  # 8 Dec: only drafts can be edited; once sent, students may already be answering
    why = "Edit" if can_edit else ("Locked: only Draft surveys can be edited. This survey was already sent to "
                                   "students." if state != "archived" else "Restore it first: it becomes a Draft again")
    if a[4].button(":material/edit:", key=f"sv_ed_{sid}", help=why, disabled=not can_edit):
        _open_builder(r)
        st.rerun()
    live = state == "open"  # 8 Dec: students may be answering right now
    if a[5].button(":material/delete:", key=f"sv_de_{sid}", disabled=live,
                   help="Locked: this survey is active and students may be answering it. Close it first, then you "
                        "can delete it." if live else "Delete permanently"):
        delete_dialog(r)


def _clear_filters():
    for k in ("svf_search", "svf_status", "svf_grade", "svf_class", "svf_course", "svf_teacher", "svf_dates",
              "svf_sort"):
        st.session_state.pop(k, None)


def list_view():
    t1, t2, t3 = st.columns([3, 1.2, 1.3], vertical_alignment="center")
    with t1:
        page_title("Surveys", "📝")
    if t2.button(":material/menu_book: Question bank", use_container_width=True, key="sv_bank"):
        bank_dialog()
    if t3.button(":material/add: Create survey", type="primary", use_container_width=True, key="sv_new"):
        _open_builder(None)
        st.rerun()
    _show_msg()

    try:
        with st.spinner("Loading surveys…"):
            surveys = load_surveys()
    except Exception as problem:  # never a blank page
        st.error(f"The surveys could not be loaded ({problem}).")
        st.button(":material/refresh: Try again", key="sv_retry")
        return

    for saved in autosaved_survey_forms():
        name = saved["data"].get("title") or "Untitled survey"
        b1, b2, b3 = st.columns([5, 1.2, 1])
        b1.info(f":material/save: You have an unfinished survey: **{name}** (saved automatically {saved['updated_at'][:16]}).")
        if b2.button("Continue", key=f"as_go_{saved['id']}", use_container_width=True):
            for k in [k for k in st.session_state if str(k).startswith(("w_", "wq_"))]:
                del st.session_state[k]
            st.session_state["wiz"] = dict(saved["data"], errors={})
            _go("builder")
            st.rerun()
        if b3.button("Discard", key=f"as_del_{saved['id']}", use_container_width=True):
            delete_autosave(saved["id"])
            st.rerun()

    n = surveys["state"].value_counts().to_dict()
    stat_cards([(n.get("open", 0), "ACTIVE", "green", "✅", "students can answer"),
                (n.get("draft", 0), "DRAFT", "grey", "📝", "not sent yet"),
                (n.get("closed", 0), "CLOSED", "orange", "🔒", "results are final"),
                (n.get("archived", 0), "ARCHIVED", "#3A4256", "🗄️", "kept with all answers")])

    status_tabs([("All", len(surveys), "navy"), ("Draft", n.get("draft", 0), "grey"),
                 ("Active", n.get("open", 0), "green"), ("Closed", n.get("closed", 0), "orange"),
                 ("Archived", n.get("archived", 0), "#3A4256")])

    with st.container(border=True):
        st.markdown("**▽ Filters**")
        f = st.columns([2.2, 1.2, 0.9, 1, 1.5, 1.6])
        search = f[0].text_input("Search", placeholder="Survey title…", key="svf_search")
        tab = f[1].selectbox("Status", ["All", "Draft", "Active", "Closed", "Archived"], key="svf_status")
        grade = f[2].selectbox("Grade", ["All"] + sorted({c[0] for c in CLASSES}), key="svf_grade")
        cls = f[3].selectbox("Class", ["All"] + CLASSES, key="svf_class")
        course = f[4].selectbox("Subject", ["All"] + sorted(s for s in surveys["subject"].unique() if s),
                                key="svf_course")
        teacher = f[5].selectbox("Teacher", ["All"] + sorted(t for t in surveys["teacher"].unique() if t),
                                 key="svf_teacher")
        g = st.columns([2.4, 1.8, 0.9])
        first = (_parse(surveys["created"].min()) or datetime.now()).date() if len(surveys) else date.today()
        dates = g[0].date_input("Created between", value=(first, date.today()), key="svf_dates")
        sort = g[1].selectbox("Sort by", ["Newest", "Closing soon", "Most responses"], key="svf_sort")
        g[2].markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        g[2].button(":material/close: Clear", on_click=_clear_filters, use_container_width=True, key="svf_clear")

    view = surveys.copy()
    if tab != "All":
        view = view[view["state"] == {"Draft": "draft", "Active": "open", "Closed": "closed",
                                      "Archived": "archived"}[tab]]
    if search:
        view = view[view["title"].str.contains(search, case=False, regex=False)]
    if grade != "All":
        view = view[view["grade"].str.contains(grade, regex=False)]
    if cls != "All":
        view = view[view["classes"].apply(lambda c: cls in str(c).split(","))]
    if course != "All":
        view = view[view["subject"] == course]
    if teacher != "All":
        view = view[view["teacher"] == teacher]
    if isinstance(dates, (tuple, list)) and len(dates) == 2:
        day = view["created"].str[:10]
        view = view[(day >= str(dates[0])) & (day <= str(dates[1]))]
    if len(view):
        if sort == "Newest":
            view = view.sort_values("created", ascending=False)
        elif sort == "Most responses":
            view = view.sort_values("answered", ascending=False)
        else:  # closing soon: active surveys with the nearest deadline first
            view = view.assign(_k=view.apply(lambda r: (0 if r["state"] == "open" else 1, r["deadline"] or "9999"),
                                             axis=1)).sort_values("_k").drop(columns="_k")

    export = pd.DataFrame({
        "Survey": view["title"], "Subject": view["subject"], "Classes": view["classes"].str.replace(",", ", "),
        "Teacher": view["teacher"], "Status": view["state"].map(STATE_NAME), "Created": view["created"].str[:10],
        "Deadline": view["deadline"].str[:10], "Responses": view["answered"], "Expected": view["expected"]})
    export_buttons(export, "Surveys", "surveys")
    page = paginate(view, "surveys")

    widths = [2.1, 1.05, 0.85, 1.2, 0.9, 1.1, 1.0, 3.6]
    with st.container(key="vm_thead_sv"):
        for col, head in zip(st.columns(widths), ["Survey", "Subject", "Classes", "Teacher", "Status",
                                                   "Deadline", "Responses", "Actions"]):
            col.markdown(f"**{head.upper()}**")
    if page.empty:
        if surveys.empty:
            st.info("No surveys yet. Click **:material/add: Create survey** to write the first one.")
        else:
            st.info("No surveys match these filters.")
    for _, r in page.iterrows():
        sid = r["survey_id"]
        with st.container(key=f"vm_row_sv{sid}"):
            c = st.columns(widths, vertical_alignment="center")
            c[0].markdown(f"<div class='vm-sv-cell'>{_avatar(r['subject'])}<div>"
                          f"<div class='vm-sv-t'>{_e(r['title'])}</div>"
                          f"<div class='vm-small'>{_e(r['topic'])} · {_short(r['created'])[:6]}</div></div></div>",
                          unsafe_allow_html=True)
            c[1].markdown(badge(r["subject"].upper() or "—", "blue"), unsafe_allow_html=True)
            c[2].markdown(_class_pills(r["classes"]), unsafe_allow_html=True)
            c[3].markdown(f"<span class='vm-sv-txt'>{_e(r['teacher'] or '—')}</span>", unsafe_allow_html=True)
            text, colour = STATE_PILL[r["state"]]
            c[4].markdown(badge(text, colour), unsafe_allow_html=True)
            if r["deadline"]:
                c[5].markdown(f"<span class='vm-sv-txt'>{_short(r['deadline'])}</span>"
                              f"<span class='vm-small'>{_time_left(r['deadline'], r['state'])}</span>",
                              unsafe_allow_html=True)
            else:
                c[5].markdown("<span class='vm-small'>No deadline</span>", unsafe_allow_html=True)
            c[6].markdown(_progress(r["answered"], r["expected"]), unsafe_allow_html=True)
            _row_actions(r, c[7])


# =====================================================================
#  BUILDER (Details -> Questions -> Review), saves itself
# =====================================================================
def _q_from_bank(b):
    return {"uid": secrets.token_hex(4), "key": None, "bank_id": b["id"], "text": b["text"], "type": b["type"],
            "options": list(b["options"])}


def _open_builder(r):
    """Starts the form: empty (r=None) or filled with an existing survey."""
    if r is None:
        wiz = {"form_id": "new_" + secrets.token_hex(3), "sid": None, "step": 1, "title": "", "topic": "",
               "classes": [], "subject": None, "teacher": None, "day": str(date.today() + timedelta(days=3)),
               "qs": [], "errors": {}, "status": "draft"}
    else:
        qs = []
        for k in _keys(r):
            if k == STANDARD:
                continue
            q = QUESTION_BANK[k]
            qs.append({"uid": secrets.token_hex(4), "key": k, "bank_id": None, "text": q["text"], "type": q["type"],
                       "options": list(q.get("options", []))})
        d = _parse(r["deadline"])
        wiz = {"form_id": r["survey_id"], "sid": r["survey_id"], "step": 1, "title": r["title"], "topic": r["topic"],
               "classes": [c for c in r["classes"].split(",") if c], "subject": r["subject"],
               "teacher": r["teacher"], "day": str(d.date() if d and d > datetime.now() else
                                                   date.today() + timedelta(days=3)),
               "qs": qs, "errors": {}, "status": r["status"]}
    for k in [k for k in st.session_state if str(k).startswith(("w_", "wq_", "wiz_saved"))]:
        del st.session_state[k]
    st.session_state["wiz"] = wiz
    _go("builder")


def _bind(key, value, options=None):
    """Gives a form box its starting value once. Streamlit then keeps what the Admin types."""
    if key not in st.session_state:
        st.session_state[key] = value
    if options is not None and st.session_state[key] not in options:
        st.session_state[key] = None
    return key


def _err(w, field, check=None):
    """Red message under a field. After the first Next click it updates while the Admin types."""
    if not w["errors"]:
        return
    text = (check(w) if check else w["errors"]).get(field)
    if text:
        st.markdown(f"<div class='vm-err'>{_e(text)}</div>", unsafe_allow_html=True)


def _check_details(w):
    e = {}
    if not w["title"].strip():
        e["title"] = "Please write a survey title."
    if not w["topic"].strip():
        e["topic"] = "Please write the lesson topic."
    if not w["classes"]:
        e["classes"] = "Please choose at least one class."
    if not w["subject"]:
        e["subject"] = "Please choose a subject that is taught in the chosen classes."
    if not w["teacher"]:
        e["teacher"] = "Please choose a teacher."
    if not w["day"] or w["day"] < str(date.today()):
        e["day"] = "The deadline is required and cannot be in the past."
    return e


def _check_questions(w):
    e = {}
    for n, q in enumerate(w["qs"], start=2):
        if not q["text"].strip():
            e[q["uid"]] = f"Question {n} has no text."
        elif q["type"] in ("choice", "multiple") and len(q["options"]) < 2:
            e[q["uid"]] = f"Question {n} needs at least 2 answer options."
        elif q["type"] in ("choice", "multiple") and len(set(q["options"])) != len(q["options"]):
            e[q["uid"]] = f"Question {n} has the same option twice."
    if len(w["qs"]) + 1 > MAX_QUESTIONS:
        e["count"] = f"A survey can have at most {MAX_QUESTIONS} questions."
    return e


def _next(w):
    e = _check_details(w) if w["step"] == 1 else _check_questions(w)
    w["errors"] = e
    if not e:
        w["step"] += 1


def _back(w):
    w["errors"] = {}
    w["step"] -= 1


def _capital(text):
    text = (text or "").strip()
    return text[:1].upper() + text[1:]


def _capital_title():
    """The survey title always starts with a capital letter."""
    st.session_state["w_title"] = _capital(st.session_state.get("w_title", ""))


def _step_details(w):
    pairs = class_subject_teachers()
    with st.container(key="vm_form_head_w"):
        w["title"] = st.text_input("Survey title *", max_chars=120, key=_bind("w_title", w["title"]),
                                   placeholder="e.g. Equations – week 3", on_change=_capital_title)
        _err(w, "title", _check_details)
        w["topic"] = st.text_input("Lesson topic *", max_chars=120, key=_bind("w_topic", w["topic"]),
                                   placeholder="What was the lesson about?")
        _err(w, "topic", _check_details)
        _bind("w_classes", [c for c in w["classes"] if c in CLASSES])
        w["classes"] = st.multiselect("Class(es) *", CLASSES, key="w_classes", placeholder="Choose the class(es)")
        _err(w, "classes", _check_details)
        # every school subject is listed; the ones taught in ALL chosen classes come first
        chosen = pairs[pairs["class"].isin(w["classes"])]
        taught = sorted(s for s, g in chosen.groupby("subject") if set(w["classes"]) <= set(g["class"])) \
            if w["classes"] else []
        courses = taught + [s for s in SUBJECTS if s not in taught]
        c1, c2 = st.columns(2)
        w["subject"] = c1.selectbox("Subject *", courses, key=_bind("w_subject", w["subject"], courses),
                                    placeholder="Choose a subject",
                                    format_func=lambda s: s if s in taught or not w["classes"] else f"{s}  ·  no teacher in these classes yet")
        # teachers: assigned to this course in these classes, otherwise teachers of this subject, otherwise all
        staff = load_data(TEACHERS_FILE, TEACHER_COLS)
        staff = staff[staff["active"] != "no"]
        staff_names = staff["first_name"] + " " + staff["last_name"]
        assigned = sorted(chosen[chosen["subject"] == w["subject"]]["teacher"].unique()) if w["subject"] else []
        same_subject = sorted(staff_names[staff["subject"] == w["subject"]]) if w["subject"] else []
        teachers = assigned or same_subject or sorted(staff_names) if w["subject"] else []
        if len(teachers) == 1 and st.session_state.get("w_teacher") not in teachers:
            st.session_state["w_teacher"] = teachers[0]  # only one teacher: choose it automatically
        w["teacher"] = c2.selectbox("Teacher *", teachers, key=_bind("w_teacher", w["teacher"], teachers),
                                    placeholder="Choose a teacher")
        e1, e2 = st.columns(2)
        with e1:
            _err(w, "subject", _check_details)
        with e2:
            _err(w, "teacher", _check_details)
        if w["classes"] and w["subject"] and w["teacher"] and w["teacher"] not in assigned:
            st.info(f"{w['teacher']} is not assigned to {w['subject']} in these classes yet. The survey works, but to "
                    "see its results the teacher should be assigned in Teachers → Manage.", icon=":material/info:")
        start_day = datetime.strptime(w["day"], "%Y-%m-%d").date() if w["day"] >= str(date.today()) \
            else date.today() + timedelta(days=3)
        day = st.date_input("Deadline * (closes at 23:59)", min_value=date.today(), key=_bind("w_day", start_day))
        w["day"] = str(day)
        _err(w, "day", _check_details)


def _move(w, i, step):
    j = i + step
    if 0 <= j < len(w["qs"]):
        w["qs"][i], w["qs"][j] = w["qs"][j], w["qs"][i]


def _remove(w, i):
    w["qs"].pop(i)


def _add_blank(w):
    w["qs"].append({"uid": secrets.token_hex(4), "key": None, "bank_id": None, "text": "", "type": "choice",
                    "options": ["Option 1", "Option 2"]})


def _apply_template(w, name):
    bank = {b["text"]: b for b in bank_questions()}
    w["qs"] = [_q_from_bank(bank[t]) for t in TEMPLATES[name] if t in bank]


def _toggle_bank(w, b):
    hit = [q for q in w["qs"] if q.get("bank_id") == b["id"]]
    if hit:
        w["qs"].remove(hit[0])
    elif len(w["qs"]) + 1 < MAX_QUESTIONS:
        w["qs"].append(_q_from_bank(b))


def _step_questions(w):
    total = len(w["qs"]) + 1
    st.markdown(f"#### Questions &nbsp; {badge(f'{total}/{MAX_QUESTIONS}', 'red' if total > MAX_QUESTIONS else 'purple')}",
                unsafe_allow_html=True)
    _err(w, "count", _check_questions)
    st.markdown("<div class='vm-small' style='margin-bottom:4px'>Ready-made templates (replace the questions below; "
                "the understanding question always stays first):</div>", unsafe_allow_html=True)
    with st.container(key="w_tpls"):
        for i, name in enumerate(TEMPLATES, start=1):
            st.button(f":material/{TEMPLATE_ICONS[name]}: {name}", key=f"w_tpl_{i}", on_click=_apply_template,
                      args=(w, name), help=f"{len(TEMPLATES[name])} questions from the bank + the understanding question")
    left = st.container()
    with left:
        std = QUESTION_BANK[STANDARD]
        with st.container(key="vm_q_std"):
            st.markdown(f"**1. {std['text']}** &nbsp; {badge('ALWAYS FIRST', 'green')}", unsafe_allow_html=True)
            st.markdown(f"<div class='vm-small'>Multiple choice · {' / '.join(std['labels'].values())} · "
                        "every report uses this question, so it cannot be removed.</div>", unsafe_allow_html=True)

        for i, q in enumerate(w["qs"]):
            with st.container(key=f"vm_q_{q['uid']}"):
                top = st.columns([6, 2.6], vertical_alignment="bottom")
                q["text"] = top[0].text_input(f"Question {i + 2}", max_chars=300, placeholder="Untitled question",
                                              key=_bind(f"wq_t_{q['uid']}", q["text"]))
                q["type"] = TYPES[top[1].selectbox("Type", list(TYPES),
                                                   key=_bind(f"wq_y_{q['uid']}", TYPE_NAMES[q["type"]]))]
                if q["type"] in ("choice", "multiple"):
                    txt = st.text_area("Answer options (one per line)", height=96,
                                       key=_bind(f"wq_o_{q['uid']}", "\n".join(q["options"]) or "Option 1\nOption 2"))
                    q["options"] = [o.strip()[:80] for o in txt.splitlines() if o.strip()]
                hint = {"text": "Short answer · students see: “Do not write your name or personal information”.",
                        "paragraph": "Longer written answer · students see: “Do not write your name or personal "
                                     "information”.",
                        "scale": "Students choose 1 (low) to 5 (high).", "yesno": "Students choose Yes or No.",
                        "multiple": "Students can tick more than one option.",
                        "choice": "Students choose one option."}[q["type"]]
                st.markdown(f"<div class='vm-small'>{hint}"
                            + (" · copied from the question bank" if q.get("bank_id") else "") + "</div>",
                            unsafe_allow_html=True)
                _err(w, q["uid"], _check_questions)
                b = st.columns([1, 1, 1, 6])
                if True:  # the arrows always work, also when drag and drop is not available
                    b[0].button(":material/arrow_upward:", key=f"wq_u_{q['uid']}", disabled=i == 0, on_click=_move, args=(w, i, -1),
                                help="Move up")
                    b[1].button(":material/arrow_downward:", key=f"wq_d_{q['uid']}", disabled=i == len(w["qs"]) - 1, on_click=_move,
                                args=(w, i, 1), help="Move down")
                b[2].button(":material/delete:", key=f"wq_x_{q['uid']}", on_click=_remove, args=(w, i), help="Remove question")
        a1, a2, _ = st.columns([1.3, 1.5, 2])
        a1.button(":material/add: Add your own question", key="w_add", on_click=_add_blank, args=(w,),
                  disabled=total >= MAX_QUESTIONS, use_container_width=True)
        if a2.button(":material/menu_book: Add from question bank", key="w_bank_open", use_container_width=True,
                     disabled=total >= MAX_QUESTIONS, help="Opens the question bank. A bank question is copied, "
                                                           "so later bank changes never change this survey."):
            bank_dialog(w)

        if sort_items and len(w["qs"]) > 1:  # drag and drop at the end (the arrows above always work too)
            with st.container(key="w_drag"):
                st.markdown("**:material/drag_indicator: Drag to arrange the order**")
                st.markdown("<div class='vm-small'>Question 1 (understanding) always stays first.</div>",
                            unsafe_allow_html=True)
                labels = [f"{n + 2}. {q['text'][:70] or 'Untitled question'}" for n, q in enumerate(w["qs"])]
                by_label = dict(zip(labels, w["qs"]))
                order_key = "w_sort_" + "_".join(q["uid"][:4] for q in w["qs"])
                new = sort_items(labels, direction="vertical", custom_style=DRAG_STYLE, key=order_key)
                if new and new != labels and set(new) == set(labels):
                    w["qs"] = [by_label[x] for x in new]
                    st.rerun()


def _step_review(w):
    sizes = class_sizes()
    reach = sum(sizes.get(c, 0) for c in w["classes"])
    editing_live = w.get("status", "draft") != "draft"
    label, colour = ("ACTIVE · CHANGES GO LIVE", "green") if editing_live else ("DRAFT · NOT VISIBLE TO STUDENTS YET", "grey")
    st.markdown(f"<div class='vm-review-head'><div><div class='vm-small'>Review before saving</div>"
                f"<h3>{_e(w['title'])}</h3></div>{badge(label, colour)}</div>", unsafe_allow_html=True)
    a, b = st.columns([1.15, 1], gap="large")
    with a:
        st.markdown("<div class='vm-review-grid'>"
                    + "".join(f"<div><span>{k}</span><b>{_e(v)}</b></div>" for k, v in [
                        ("Subject", w["subject"]), ("Teacher", w["teacher"]), ("Classes", ", ".join(w["classes"])),
                        ("Deadline", f"{_short(w['day'])}, 23:59"), ("Topic", w["topic"]),
                        ("Reach", plural(reach, "student"))])
                    + "</div>", unsafe_allow_html=True)
        count = f"{len(w['qs']) + 1}/{MAX_QUESTIONS}"
        st.markdown(f"**Questions** &nbsp;{badge(count, 'purple')}", unsafe_allow_html=True)
        std = QUESTION_BANK[STANDARD]
        rows = [(std["text"], "Multiple choice", " / ".join(std["labels"].values()), True)] + [
            (q["text"], TYPE_NAMES[q["type"]], " / ".join(q["options"]) if q["type"] in ("choice", "multiple") else
             {"scale": "1 – 5", "yesno": "Yes / No"}.get(q["type"], "Written answer"), False) for q in w["qs"]]
        st.markdown("<table class='vm-qtable'><thead><tr><th>#</th><th>Question</th><th>Type</th><th>Answers</th></tr>"
                    "</thead><tbody>" + "".join(
                        f"<tr><td>{n}</td><td>{_e(t)}{' ' + badge('FIXED', 'green') if fixed else ''}</td>"
                        f"<td>{badge(kind.upper(), 'blue')}</td><td class='vm-small'>{_e(ans)}</td></tr>"
                        for n, (t, kind, ans, fixed) in enumerate(rows, start=1)) + "</tbody></table>",
                    unsafe_allow_html=True)
    with b:
        _student_preview([STANDARD] + [q for q in w["qs"]])


def _autosave(w):
    data = {k: v for k, v in w.items() if k != "errors"}
    text = json.dumps(data, sort_keys=True)
    if text != st.session_state.get("wiz_saved") and (w["title"].strip() or w["qs"]):
        autosave_survey_form(w["form_id"], data)
        st.session_state["wiz_saved"] = text
        st.session_state["wiz_saved_at"] = datetime.now().strftime("%H:%M:%S")


def _finish(w, publish):
    _guard()
    e = _check_details(w) or _check_questions(w)
    if e:
        w["errors"] = e
        w["step"] = 1 if _check_details(w) else 2
        st.rerun()
    try:
        keys = [STANDARD]
        for q in w["qs"]:
            same = (q["key"] in QUESTION_BANK and QUESTION_BANK[q["key"]]["text"] == q["text"].strip()
                    and QUESTION_BANK[q["key"]]["type"] == q["type"]
                    and list(QUESTION_BANK[q["key"]].get("options", [])) ==
                    (q["options"] if q["type"] in ("choice", "multiple") else []))
            keys.append(q["key"] if same else add_custom_question(q["text"], q["type"], q["options"], q.get("bank_id")))
        deadline = f"{w['day']} 23:59"
        w["title"] = _capital(w["title"])
        if w["sid"]:
            sid = w["sid"]
            update_survey(sid, w["title"], w["topic"], w["classes"], keys, deadline)
            set_survey_owner(sid, w["subject"], w["teacher"])
        else:
            sid = datetime.now().strftime("%Y%m%d%H%M%S")
            save_data(pd.DataFrame([{
                "survey_id": sid, "title": w["title"].strip(), "subject": w["subject"], "teacher": w["teacher"],
                "topic": w["topic"].strip(), "classes": ",".join(w["classes"]), "questions": ",".join(keys),
                "status": "draft", "created": _now(), "deadline": deadline}]), SURVEYS_FILE)
        if publish and w.get("status", "draft") == "draft":
            publish_survey(sid)
            _msg("ok", f"“{w['title']}” is published. Students of {', '.join(w['classes'])} can answer it now.")
        else:
            _msg("ok", f"“{w['title']}” was saved" + (" as a Draft." if not w["sid"] else "."))
        delete_autosave(w["form_id"])
        st.session_state.pop("wiz", None)
        st.session_state.pop("wiz_saved", None)
        _go("list")
    except NotAllowed as problem:
        _msg("error", str(problem))
    st.rerun()


def builder_view():
    w = st.session_state.get("wiz")
    if not w:
        _go("list")
        st.rerun()
    page_title("Edit survey" if w["sid"] else "Create survey", "📝")
    _show_msg()
    names = ["1 · Details", "2 · Questions", "3 · Review"]
    st.markdown("<div class='vm-steps2'>" + "".join(
        f"<div class='{'on' if i + 1 == w['step'] else 'done' if i + 1 < w['step'] else ''}'>{n}</div>"
        for i, n in enumerate(names)) + "</div>", unsafe_allow_html=True)

    {1: _step_details, 2: _step_questions, 3: _step_review}[w["step"]](w)
    _autosave(w)

    footer = st.container(key="vm_wiz_footer")
    c = footer.columns([1, 1, 2.2, 1.3, 1.3], vertical_alignment="center")
    if c[0].button(":material/close: Cancel", key="w_cancel", use_container_width=True,
                   help="Leave the form. Your work stays saved and can be continued from the Surveys list."):
        st.session_state.pop("wiz", None)
        _go("list")
        st.rerun()
    if w["step"] > 1:
        c[1].button(":material/arrow_back: Back", key="w_back", on_click=_back, args=(w,), use_container_width=True)
    c[2].markdown(f"<div class='vm-small' style='padding-top:8px'>Saved automatically "
                  f"{st.session_state.get('wiz_saved_at', '')}</div>" if st.session_state.get("wiz_saved_at")
                  else "", unsafe_allow_html=True)
    if w["step"] < 3:
        c[4].button("Next :material/arrow_forward:", key="w_next", type="primary", on_click=_next, args=(w,), use_container_width=True)
    else:
        if c[3].button(":material/save: Save as draft" if w.get("status", "draft") == "draft" else ":material/save: Save changes",
                       key="w_save", use_container_width=True):
            _finish(w, publish=False)
        if w.get("status", "draft") == "draft" and c[4].button(":material/rocket_launch: Publish", key="w_pub", type="primary",
                                                                 use_container_width=True):
            _finish(w, publish=True)


# =====================================================================
#  DETAIL (Overview · Results · AI Insights · Responses · Report)
# =====================================================================
def _results(r, data):
    if len(data) < MIN_GROUP:
        st.info(f":material/lock: Results appear after at least {MIN_GROUP} responses (this protects student privacy). "
                f"Now: {len(data)}.")
        return
    st.caption(f"Based on **{plural(len(data), 'response')}**. Every number is calculated by the app. "
               "Each question is shown on its own; no combined teacher score is made.")
    for n, key in enumerate(_keys(r), start=1):
        q = QUESTION_BANK[key]
        col = data[key] if key in data else pd.Series(dtype=str)
        answers = col[col.astype(str).str.strip() != ""].astype(str)
        with st.container(border=True):
            st.markdown(f"**{n}. {_e(q['text'])}** &nbsp; {badge(plural(len(answers), 'answer'), 'blue')}",
                        unsafe_allow_html=True)
            if q["type"] in WRITTEN:
                st.caption("Written answers are not charted. They are summarised (anonymously) in the AI analysis.")
                continue
            if len(answers) == 0:
                st.caption("No answers to this question.")
                continue
            if q["type"] == "multiple":
                answers = answers.str.split("; ").explode()
                st.caption("Students could tick more than one option, so the bars can add up to more than the answers.")
            if q["type"] == "scale":
                answers = pd.to_numeric(answers, errors="coerce").dropna().astype(int).astype(str)
                order = ["1", "2", "3", "4", "5"]
            else:
                order = q.get("options", []) if q["type"] in ("choice", "multiple") else ["Yes", "No"]
            counts = answers.value_counts().reindex(order, fill_value=0).rename_axis("answer").reset_index(name="n")
            counts["answer"] = counts["answer"].map(lambda a: _label(q, a))
            counts["pct"] = (counts["n"] / max(1, len(col[col.astype(str).str.strip() != ""])) * 100).round(0)
            counts["text"] = counts["n"].astype(str) + "  (" + counts["pct"].astype(int).astype(str) + "%)"
            fig = px.bar(counts, x="n", y="answer", orientation="h", text="text",
                         color_discrete_sequence=[PURPLE if key != STANDARD else GREEN])
            fig.update_layout(height=70 + 34 * len(counts), margin=dict(l=10, r=40, t=6, b=6), xaxis_title=None,
                              yaxis_title=None, paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)")
            fig.update_yaxes(categoryorder="array", categoryarray=list(counts["answer"])[::-1])
            st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False}, key=f"res_{r['survey_id']}_{key}")
            if q["type"] == "scale":
                nums = pd.to_numeric(answers, errors="coerce").dropna()
                st.caption(f"Average for this question: {nums.mean():.1f} / 5 (n = {len(nums)})")


def _responses(r, data):
    sid = r["survey_id"]
    st.warning(":material/visibility: **This access is logged.** Every opening is saved with the Admin, survey, class, number of "
               "answers and time. Answers are anonymous: no names, no dates, random order.")
    show = st.toggle("Show individual responses", key=f"resp_on_{sid}")
    if not show:
        st.session_state.pop(f"resp_logged_{sid}", None)  # the next opening is logged again
        return
    counts = data["class"].value_counts()
    ok = sorted(c for c, k in counts.items() if k >= MIN_GROUP)
    hidden = sorted(c for c, k in counts.items() if k < MIN_GROUP)
    pick = st.selectbox("Class", ["All classes"] + ok, key=f"resp_cls_{sid}")
    view = data[data["class"].isin(ok)] if pick == "All classes" else data[data["class"] == pick]
    if len(view) < MIN_GROUP:
        st.info(f":material/lock: Fewer than {MIN_GROUP} answers. They are hidden to protect student privacy.")
        return
    if st.session_state.get(f"resp_logged_{sid}") != pick:
        log_answers_view(sid, pick, len(view))
        st.session_state[f"resp_logged_{sid}"] = pick
    keys = [k for k in _keys(r) if k in view.columns]
    table = view[keys].sample(frac=1, random_state=7).fillna("").astype(str)
    for k in keys:
        table[k] = table[k].map(lambda v, k=k: answer_label(k, v))
    table.columns = [f"{n}. {QUESTION_BANK[k]['text']}" for n, k in enumerate(keys, start=1)]
    st.dataframe(table.replace({"": "–", "None": "–", "nan": "–"}), hide_index=True, use_container_width=True)
    st.caption(f"{len(view)} anonymous answers." + (f" Not shown (fewer than {MIN_GROUP}): {', '.join(hidden)}."
                                                   if hidden else ""))


def survey_pdf(r, data, expected):
    """A PDF of the anonymous results of one survey (no student names, no single answers)."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from reports import clean

    styles = getSampleStyleSheet()
    story = [Paragraph(f'<font color="{PURPLE}">VisionMap AI - Survey Report</font>', styles["Title"]),
             Paragraph(clean(f"{r['title']}  |  {r['subject']}  |  Teacher: {r['teacher']}"), styles["Normal"]),
             Paragraph(clean(f"Topic: {r['topic']}  |  Classes: {r['classes'].replace(',', ', ')}  |  "
                             f"Status: {STATE_NAME[r['state']]}  |  Deadline: {_short(r['deadline'])}"), styles["Normal"]),
             Paragraph(clean(f"Responses: {r['answered']} of {plural(expected, 'student')}  |  Created {datetime.now():%d %B %Y}"),
                       styles["Normal"]), Spacer(1, 12)]
    if len(data) < MIN_GROUP:
        story.append(Paragraph(f"Fewer than {MIN_GROUP} responses: results are hidden to protect student privacy.",
                               styles["Normal"]))
    else:
        for n, key in enumerate(_keys(r), start=1):
            q = QUESTION_BANK[key]
            col = data[key].astype(str) if key in data else pd.Series(dtype=str)
            answers = col[col.str.strip() != ""]
            story.append(Paragraph(clean(f"{n}. {q['text']}  ({plural(len(answers), 'answer')})"), styles["Heading4"]))
            if q["type"] in WRITTEN:
                story.append(Paragraph("Written answers are not included in this report.", styles["Italic"]))
                continue
            if q["type"] == "multiple":
                answers = answers.str.split("; ").explode()
            if q["type"] == "scale":
                answers = pd.to_numeric(answers, errors="coerce").dropna().astype(int).astype(str)
                order = ["1", "2", "3", "4", "5"]
            else:
                order = q.get("options", []) if q["type"] in ("choice", "multiple") else ["Yes", "No"]
            counts = answers.value_counts().reindex(order, fill_value=0)
            people = max(1, int((col.str.strip() != "").sum()))
            rows = [["Answer", "Students", "%"]] + [[clean(_label(q, a)), int(k), f"{round(k / people * 100)}%"]
                                                    for a, k in counts.items()]
            table = Table(rows, colWidths=[260, 80, 60])
            table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2557")),
                                       ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                                       ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D5DAE5")),
                                       ("FONTSIZE", (0, 0), (-1, -1), 9)]))
            story += [table, Spacer(1, 8)]
    story += [Spacer(1, 10), Paragraph("All numbers are calculated by VisionMap AI from anonymous answers. "
                                       "This report contains no student names.", styles["Italic"])]
    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, title=clean(r["title"])).build(story)
    return buf.getvalue()


def detail_view(sid):
    surveys = load_surveys()
    match = surveys[surveys["survey_id"] == sid]
    if st.button(":material/arrow_back: Back to surveys", key="dt_back", type="tertiary"):
        _go("list")
        st.rerun()
    if match.empty:
        st.error("This survey does not exist (any more).")
        return
    r = match.iloc[0]
    _show_msg()
    text, colour = STATE_PILL[r["state"]]
    st.markdown(f"<div class='vm-head-card'>{_avatar(r['subject'])}<div><h2>{_e(r['title'])} &nbsp;"
                f"{badge(text, colour)}</h2><div class='vm-small' style='margin-top:4px'>{badge(r['subject'].upper(), 'blue')}"
                f" &nbsp;{svg_icon('teacher', 14)} {_e(r['teacher'])} &nbsp;·&nbsp; {svg_icon('school', 14)} {_e(r['classes'].replace(',', ', '))} &nbsp;·&nbsp; "
                f"{svg_icon('clock', 14)} {_time_left(r['deadline'], r['state'])}</div></div></div>", unsafe_allow_html=True)
    data = survey_responses(sid)
    expected, answered = int(r["expected"]), int(r["answered"])
    # Responses and Report tabs removed (8 Dec). Opening anonymous single answers stays possible only through
    # AI Insights → Survey research, and every opening is still logged (log_answers_view).
    if st.session_state.get("sv_tab") not in ("Overview", "Results", "AI Insights"):
        st.session_state["sv_tab"] = "Overview"
    with st.container(key="sv_tabs"):
        tab = st.segmented_control("View", ["Overview", "Results", "AI Insights"], key="sv_tab",
                                   label_visibility="collapsed") or "Overview"
    if tab == "Overview":
        rate = round(answered / expected * 100) if expected else 0
        stat_cards([(f"{answered}/{expected}", "RESPONSES", "navy", "💬", "students who answered"),
                    (f"{rate}%", "PARTICIPATION", "green" if rate >= 70 else "orange" if rate >= 50 else "red", "👥",
                     "of the students in these classes"),
                    (max(0, expected - answered), "NOT ANSWERED YET", "purple", "⏳", "number only, no names"),
                    (_short(r["deadline"]), "DEADLINE", "blue", "📅", _time_left(r["deadline"], r["state"]))])
        a, b = st.columns(2)
        with a.container(border=True):
            st.markdown(f"**:material/flag: Status:** {STATE_NAME[r['state']]}  \n**:material/menu_book: Subject:** {_e(r['subject'])}  \n"
                        f"**:material/person: Teacher:** {_e(r['teacher'])}  \n**:material/lightbulb: Topic:** {_e(r['topic'])}")
        with b.container(border=True):
            st.markdown(f"**:material/apartment: Classes:** {_e(r['classes'].replace(',', ', '))}  \n"
                        f"**:material/calendar_today: Created:** {_e(r['created'])} by Admin  \n"
                        f"**:material/schedule: Deadline:** {_e(r['deadline'] or 'not set')}  \n**:material/help: Questions:** {len(_keys(r))}")
        per = completions_by_survey_class()
        sizes = class_sizes()
        rows = [{"Class": c, "Students": sizes.get(c, 0), "Answered": per.get((sid, c), 0),
                 "Not answered": max(0, sizes.get(c, 0) - per.get((sid, c), 0))}
                for c in r["classes"].split(",") if c]
        if rows:  # same table style as Students / Teachers / Parents
            st.markdown("**:material/group: Participation per class** (numbers only, no names)")
            w = [1.0, 1.0, 1.0, 1.1, 2.6]
            with st.container(key=f"vm_thead_svpart_{sid}"):
                for col, head in zip(st.columns(w), ["Class", "Students", "Answered", "Not answered", "Participation"]):
                    col.markdown(f"**{head.upper()}**")
            for row in rows:
                pct = round(row["Answered"] / row["Students"] * 100) if row["Students"] else 0
                with st.container(key=f"vm_row_svpart_{sid}_{row['Class']}"):
                    c = st.columns(w, vertical_alignment="center")
                    c[0].markdown(badge(row["Class"], "purple"), unsafe_allow_html=True)
                    c[1].markdown(f"**{row['Students']}**")
                    c[2].markdown(f"<b style='color:{GREEN}'>{row['Answered']}</b>", unsafe_allow_html=True)
                    c[3].markdown(f"<b style='color:{ORANGE if row['Not answered'] else '#6B7489'}'>{row['Not answered']}</b>",
                                  unsafe_allow_html=True)
                    c[4].markdown(_progress(row["Answered"], row["Students"]), unsafe_allow_html=True)
        if r["state"] == "open":
            st.warning(":material/lock: This survey is active: students may be answering it right now, so it cannot "
                       "be edited or deleted. Close it first if it must be removed.")
        elif r["state"] != "draft":
            st.caption(":material/lock: This survey was sent to students, so its questions and settings can no longer "
                       "be edited. Only Draft surveys can be edited.")
        st.markdown("**:material/help: Questions**")
        cards = []
        for n, key in enumerate(_keys(r), start=1):  # same card frame as the AI analysis
            q = QUESTION_BANK[key]
            colour = [PURPLE, BLUE, GREEN, ORANGE][(n - 1) % 4]
            opts = (" / ".join(_label(q, o) for o in q["options"]) if q.get("options") else
                    {"scale": "1 – 5", "yesno": "Yes / No"}.get(q["type"], "Written answer"))
            cards.append(f"<div class='vm-ins' style='--c:{colour}'><div class='vm-ins-h'><span class='vm-ins-i' "
                         f"style='font-size:.9rem;color:#fff'>{n}</span>{_e(TYPE_NAMES.get(q['type'], q['type']))}"
                         + (" " + badge("ALWAYS FIRST", "green") if key == STANDARD else "")
                         + f"</div><div style='font-weight:700;margin:6px 0 4px 0'>{_e(q['text'])}</div>"
                         f"<div class='vm-small'>{_e(opts)}</div></div>")
        st.markdown("<div class='vm-ins-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)
    elif tab == "Results":
        _results(r, data)
    else:
        _ai_panel(r, answered, latest_insights().get(sid))


# =====================================================================
#  QUESTION BANK window
# =====================================================================
BANK_TYPE = {"choice": "Multiple choice", "multiple": "Checkboxes", "text": "Short answer", "paragraph": "Paragraph",
             "scale": "Rating", "yesno": "Yes / No"}  # the rating range is shown under Options


@st.dialog("Question bank", width="large")
def bank_dialog(wizard=None):
    """The question bank. With wizard (Create survey → Add from question bank) the last column adds/removes."""
    _guard()
    all_q = bank_questions(include_inactive=True)
    if wizard is not None:
        total = len(wizard["qs"]) + 1
        st.markdown(f"Click :material/add: to add a question to this survey, :material/check: to take it out. "
                    f"&nbsp;{badge(f'{total}/{MAX_QUESTIONS}', 'purple')}", unsafe_allow_html=True)
    else:
        st.caption("Ready-made questions for your surveys. A question that already has answers is never changed: "
                   "saving it creates a new version, so old results never mix with new ones.")
    cats = sorted({b["category"] for b in all_q})
    f1, f2 = st.columns([2, 1])
    find = f1.text_input("Search", key="bk_find", placeholder="Search questions…")
    cat = f2.selectbox("Category", ["All"] + cats, key="bk_cat")
    rows = [b for b in all_q if b["active"] and (cat == "All" or b["category"] == cat)
            and find.lower() in b["text"].lower()]
    w = [1.3, 3.2, 1.2, 2.2, 0.6]
    with st.container(key="vm_thead_bank"):  # same table style as Students / Teachers / Parents
        for col, head in zip(st.columns(w), ["Category", "Question", "Type", "Options", ""]):
            col.markdown(f"**{head.upper()}**")
    with st.container(height=300, border=False):
        if not rows:
            st.info("No questions match these filters.")
        for b in rows:
            with st.container(key=f"vm_row_bank_{b['id']}"):
                c = st.columns(w, vertical_alignment="center")
                c[0].markdown(badge(b["category"].upper(), "purple"), unsafe_allow_html=True)
                c[1].markdown(f"<span style='font-size:.88rem'>{_e(b['text'])}</span>", unsafe_allow_html=True)
                c[2].markdown(badge(BANK_TYPE.get(b["type"], b["type"]).upper(), "blue"), unsafe_allow_html=True)
                opts = (" / ".join(b["options"]) if b["options"] else
                        {"scale": "1 – 5", "yesno": "Yes / No"}.get(b["type"], "Written answer"))
                c[3].markdown(f"<span class='vm-small'>{_e(opts)}</span>", unsafe_allow_html=True)
                if wizard is not None:
                    on = any(q.get("bank_id") == b["id"] for q in wizard["qs"])
                    if c[4].button(":material/check:" if on else ":material/add:", key=f"bk_add_{b['id']}",
                                   type="primary" if on else "secondary",
                                   disabled=not on and total >= MAX_QUESTIONS,
                                   help="Remove from this survey" if on else
                                   ("Maximum 10 questions" if total >= MAX_QUESTIONS else "Add to this survey")):
                        _toggle_bank(wizard, b)
                        st.rerun(scope="fragment")
                elif c[4].button(":material/edit:", key=f"bk_edit_{b['id']}", help="Edit this question"):
                    st.session_state["bk_pick"] = b["id"]
                    st.rerun(scope="fragment")

    if wizard is not None:
        if st.button(":material/done: Done", type="primary", key="bk_done"):
            st.rerun()
        return
    st.markdown("**:material/edit: Add or change a question**")
    choices = {None: "+ New question"} | {b["id"]: f"{b['category']} · {b['text']}" for b in all_q if b["active"]}
    pick = st.selectbox("Question", list(choices), format_func=choices.get, key="bk_pick")
    cur = next((b for b in all_q if b["id"] == pick), None)
    with st.form(f"bk_form_{pick}"):
        c1, c2 = st.columns([1, 1])
        category = c1.selectbox("Category", cats + ["Other"], index=(cats + ["Other"]).index(cur["category"])
                                if cur and cur["category"] in cats else 0)
        kind = c2.selectbox("Type", list(TYPES), index=list(TYPES).index(TYPE_NAMES[cur["type"]]) if cur else 0)
        text = st.text_input("Question text", value=cur["text"] if cur else "", max_chars=300)
        opts = st.text_area("Answer options (one per line, for Multiple choice / Checkboxes)",
                            value="\n".join(cur["options"]) if cur else "", height=90)
        s1, s2 = st.columns(2)
        save = s1.form_submit_button(":material/save: Save", type="primary", use_container_width=True)
        hide = cur is not None and s2.form_submit_button(":material/block: Hide from the bank", use_container_width=True)
    if cur is not None and bank_question_used(cur["id"]):
        st.caption("ℹ️ This question already has answers in a survey. Saving keeps the old question with the old "
                   "surveys and adds the new text for new surveys.")
    if save:
        try:
            result = save_bank_question(category, text, TYPES[kind], opts.splitlines(), pick)
            st.success("A new version was created." if result == "new_version" else "Saved.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))
    if hide:
        set_bank_question_active(cur["id"], False)
        st.rerun()


# =====================================================================
#  AI
# =====================================================================
def run_ai(row):
    """Asks the AI for an analysis of one survey and saves it. Never breaks the page."""
    try:
        with st.spinner(":material/auto_awesome: The AI is reading the anonymous results..."):
            text, used_model = generate_insight(survey_responses(row["survey_id"]), row["title"],
                                                row["subject"], row["topic"])
        save_insight(row["survey_id"], used_model, text)
        return True, ":material/auto_awesome: AI insight created."
    except AIUnavailable as problem:
        return False, f":material/auto_awesome: {problem}"


SLOGAN = "Hear every student. Improve every lesson."
# the four parts of an AI insight: (title, colour, icon, other headings that mean the same)
INSIGHT_PARTS = [
    ("Strengths", PURPLE, "trophy", ("strengths", "what went well")),
    ("Difficulties", BLUE, "alert", ("difficulties", "where students struggled")),
    ("Likely causes", GREEN, "search", ("likely causes", "summary")),
    ("Suggestions", ORANGE, "bulb", ("suggestions", "suggestions for next lesson")),
]


def _split_insight(text, layout=None):
    """Cuts the AI text into its four parts (works for old and new insights)."""
    parts, current = {}, None
    for line in str(text).splitlines():
        clean = line.strip().strip("#").strip().strip("*").strip().rstrip(":").strip().lower()
        hit = next((name for name, _, _, aliases in (layout or INSIGHT_PARTS) if clean in aliases), None)
        if hit:
            current = hit
            parts.setdefault(current, [])
        elif current and line.strip():
            parts[current].append(line.strip())
    return parts


RESEARCH_PARTS = [
    ("AI Analysis", PURPLE, "sparkles", ("ai analysis", "analysis")),
    ("Main Problems Identified", BLUE, "alert", ("main problems identified", "main problems")),
    ("Recommendations", GREEN, "bulb", ("recommendations",)),
    ("Conclusion", ORANGE, "check", ("conclusion",)),
]


def _insight_cards(text, layout=None):
    layout = layout or INSIGHT_PARTS
    parts = _split_insight(text, layout)
    if not parts:  # unknown format: show it as it is
        st.markdown(text)
        return
    cards = []
    for name, colour, icon, _ in layout:
        items = [l.lstrip("-•* ").strip() for l in parts.get(name, []) if l.lstrip("-•* ").strip()]
        body = "".join(f"<li>{_e(i).replace('**', '')}</li>" for i in items) or "<li>No points for this part.</li>"
        cards.append(f"<div class='vm-ins' style='--c:{colour}'><div class='vm-ins-h'><span class='vm-ins-i'>"
                     f"{svg_icon(icon, 18, '#fff')}</span>{name}</div><ul>{body}</ul></div>")
    st.markdown("<div class='vm-ins-grid'>" + "".join(cards) + "</div>", unsafe_allow_html=True)


def _ai_panel(r, answered, insight, button=True):
    sid = r["survey_id"]
    if not ai_switched_on():
        st.info(":material/pause_circle: **AI is turned off.** All other tabs keep working. The Admin can switch it on in AI Insights.")
        return
    if answered < MIN_GROUP:
        st.info(f":material/lock: An AI analysis needs at least {MIN_GROUP} responses (this protects student privacy).")
        return
    # automatic analysis (utils/auto_ai.py): no button needed; show when it was made and what happens next
    state, text = auto_ai.status(sid)
    icon = {"up_to_date": ":material/check_circle:", "analysing": ":material/autorenew:", "waiting": ":material/schedule:",
            "error": ":material/error:", "not_analysed": ":material/schedule:"}[state]
    last = f"Last updated: {insight['created_at'][:16]} · " if insight else "Last updated: — · "
    (st.error if state == "error" else st.success if state == "up_to_date" else st.info)(
        f"{icon} **{last}Status:** {text}")
    if state == "error":
        st.caption("All numbers, charts and reports keep working without the AI. The analysis is tried again "
                   "automatically.")
    if insight:
        level, note = confidence(answered)
        (st.warning if level == "low" else st.caption)(note)
        _insight_cards(insight["text"])
        st.caption(f"{insight['model']} · The numbers come from the app; the AI only explains them and can make "
                   "mistakes. Teachers only see an analysis after you send it: Notifications → Teacher Reports.")
    elif button:
        st.caption("The first analysis is made automatically within about a minute.")


def _school_facts():
    """Everything the AI assistant may use: numbers the app calculated, no names, groups below 5 hidden."""
    surveys = load_surveys()
    insights = latest_insights()
    today = datetime.now().strftime("%Y-%m-%d")
    facts = {"today": today, "school": None, "surveys": [], "classes": {}}
    try:
        from utils.styles import school_name
        facts["school"] = school_name()
    except Exception:
        pass
    per_class = completions_by_survey_class()
    sizes = class_sizes()
    for _, r in surveys.iterrows():
        item = {"title": r["title"], "subject": r["subject"], "status": STATE_NAME[r["state"]],
                "classes": r["classes"], "created": r["created"][:10], "deadline": r["deadline"][:10] or None,
                "responses": int(r["answered"]), "students_in_classes": int(r["expected"])}
        if r["answered"] >= MIN_GROUP:
            data = survey_responses(r["survey_id"])
            ok = data[data["understood"].astype(str) != ""] if "understood" in data else data.iloc[0:0]
            if len(ok) >= MIN_GROUP:
                item["understood_completely_pct"] = round((ok["understood"] == "Yes, completely").mean() * 100)
                item["did_not_understand_pct"] = round((ok["understood"] == "No").mean() * 100)
            if "difficult_part" in data:
                hard = data["difficult_part"].astype(str).str.strip()
                top = hard[hard != ""].value_counts().head(3)
                item["most_named_difficult_topics"] = {k: int(v) for k, v in top.items() if v >= 2}
            item["has_ai_insight"] = r["survey_id"] in insights
        facts["surveys"].append(item)
    for c, n in sizes.items():
        answered = sum(v for (sid, cls), v in per_class.items() if cls == c)
        facts["classes"][c] = {"students": n, "survey_answers_total": answered}
    done = load_data(COMPLETIONS_FILE, COMPLETION_COLS)
    days = done["timestamp"].str[:10] if len(done) else pd.Series(dtype=str)
    week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    facts["answers_today"] = int((days == today).sum())
    facts["answers_last_7_days"] = int((days >= week_ago).sum())
    facts["last_day_with_answers"] = days.max() if len(days) else None
    return facts


def _answer_html(text):
    """Shows the AI answer neatly: paragraphs, bullet lists and bold text, each on its own line."""
    import re
    out, items = [], []

    def flush():
        if items:
            out.append("<ul>" + "".join(f"<li>{i}</li>" for i in items) + "</ul>")
            items.clear()
    for raw in str(text).splitlines():
        line = _e(raw.strip())
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        line = re.sub(r"(?<![*\w])_(.+?)_(?!\w)", r"<i>\1</i>", line)
        if not line:
            flush()
            continue
        bullet = re.match(r"^(?:[-•*]|\d+[.)])\s+(.*)", line)
        if bullet:
            items.append(bullet.group(1))
        else:
            flush()
            out.append(f"<p>{line}</p>")
    flush()
    return "".join(out)


QUICK_QUESTIONS = [
    (":material/today:", "How did today go?", "Answers and activity today and this week"),
    (":material/priority_high:", "Which survey needs attention?", "Low understanding or low participation"),
    (":material/compare_arrows:", "Compare the classes", "Participation and answers per class"),
    (":material/psychology_alt:", "Which topics are the hardest?", "Topics students named most often"),
    (":material/trending_up:", "Which subject is doing best?", "Understanding per subject"),
    (":material/event_upcoming:", "Which surveys close soon?", "Active surveys and their deadlines"),
]


def _assistant():
    with st.container(key="vm_assistant"):
        st.markdown(f"<div class='vm-as-h'><span>{svg_icon('sparkles', 20, '#fff')}</span>AI Assistant</div>"
                    "<div class='vm-small' style='margin:4px 0 8px 0'>Ask about your surveys, progress and results. "
                    "It answers only from VisionMap AI's own numbers.</div>", unsafe_allow_html=True)
        if not ai_switched_on():
            st.info("AI is turned off. Switch it on above to ask questions.", icon=":material/pause_circle:")
            return
        chat = st.session_state.setdefault("ai_chat", [])
        box = st.container(height=340)
        if not chat:
            box.markdown("<div class='vm-bubble ai'>Hi! I can explain today's progress, compare classes and surveys, "
                         "and point out what needs attention. What would you like to know?</div>",
                         unsafe_allow_html=True)
        for role, text in chat:
            if role == "user":
                box.markdown(f"<div class='vm-bubble me'>{_e(text)}</div>", unsafe_allow_html=True)
            else:
                box.markdown(f"<div class='vm-bubble ai'>{_answer_html(text)}</div>", unsafe_allow_html=True)
        st.markdown("<div class='vm-small' style='margin:8px 0 4px 0;font-weight:700'>TRY ASKING</div>",
                    unsafe_allow_html=True)
        q = st.columns(2)
        picked = None
        for i, (icon, text, hint) in enumerate(QUICK_QUESTIONS):
            if q[i % 2].button(f"{icon} **{text}**  \n{hint}", key=f"aq_{i}", use_container_width=True):
                picked = text
        with st.form("ask_ai", clear_on_submit=True, border=False):
            question = st.text_input("Your question", placeholder="Ask anything about your surveys…",
                                     label_visibility="collapsed", max_chars=500)
            f1, f2 = st.columns([1.3, 1])
            asked = f1.form_submit_button(":material/send: Ask AI", type="primary", use_container_width=True)
            cleared = f2.form_submit_button(":material/delete_sweep: Clear chat", use_container_width=True)
        if cleared:
            st.session_state["ai_chat"] = []
            st.rerun()
        question = (picked or (question if asked else "")).strip()
        if question:
            _guard()
            box.markdown(f"<div class='vm-bubble me'>{_e(question)}</div>", unsafe_allow_html=True)
            with box.container(key=f"vm_live_{len(chat)}"):
                try:  # the answer appears word by word, like in a chat app
                    answer = st.write_stream(ask_assistant_stream(question, _school_facts(), chat))
                    answer = answer if isinstance(answer, str) else "".join(map(str, answer))
                except AIUnavailable as problem:
                    answer = f"_{problem}_"
                    st.markdown(answer)
            chat += [("user", question), ("assistant", answer or "_No answer. Please try again._")]
        st.caption("Answers can contain mistakes. Numbers come from the app; no student names are shared.")


CHART_COLOURS = [PURPLE, BLUE, GREEN, ORANGE, PINK, "#16A3A3", NAVY]
UNDERSTOOD_COLOURS = {"Fully understood": GREEN, "Partially understood": ORANGE, "Did not understand": RED}


def _chart_layout(fig, height):
    fig.update_layout(height=height, margin=dict(l=10, r=20, t=10, b=10), paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", legend=dict(orientation="h", y=-0.25, title=None),
                      font=dict(family="Inter, sans-serif", size=12), bargap=0.35)
    fig.update_xaxes(showgrid=True, gridcolor="#EEF1F7", zeroline=False)
    fig.update_yaxes(showgrid=False)
    return fig


def _research_charts(r, data, picked):
    """The charts of a research, in the same style as the Analytics page."""
    st.markdown(f"#### :material/bar_chart: Charts for this selection")
    st.caption(f"Calculated by the app from {plural(len(data), 'response')} ({picked}). Every chart shows how many "
               "answers it is based on. No combined teacher score is made.")

    # 1) understanding: one 100% bar per class (or one bar for the selected class)
    ok = data[data["understood"].astype(str) != ""] if "understood" in data else data.iloc[0:0]
    if len(ok) >= MIN_GROUP:
        with st.container(border=True):
            st.markdown("**:material/school: How well did students understand the lesson?**")
            counts = ok["class"].value_counts()
            shown = sorted(c for c, n in counts.items() if n >= MIN_GROUP)
            part = ok[ok["class"].isin(shown)]
            if shown:
                table = (part.groupby(["class", "understood"]).size() / part.groupby("class").size() * 100).round(0)
                table = table.reset_index(name="percent")
                table["answer"] = table["understood"].map(lambda v: answer_label(STANDARD, v))
                table["label"] = table["class"] + "  (n=" + table["class"].map(counts).astype(str) + ")"
                fig = px.bar(table, x="percent", y="label", color="answer", orientation="h", text="percent",
                             color_discrete_map=UNDERSTOOD_COLOURS, category_orders={"answer": list(UNDERSTOOD_COLOURS)},
                             labels={"percent": "% of answers", "label": "", "answer": ""})
                fig.update_traces(texttemplate="%{text:.0f}%", textposition="inside", insidetextanchor="middle")
                fig.update_xaxes(range=[0, 100])
                fig.update_yaxes(categoryorder="category descending")
                st.plotly_chart(_chart_layout(fig, 110 + 46 * len(shown)), use_container_width=True,
                                config={"displayModeBar": False}, key=f"rc_u_{r['survey_id']}")
            hidden = sorted(c for c, n in counts.items() if n < MIN_GROUP)
            if hidden:
                st.caption(f":material/lock: Not shown (fewer than {MIN_GROUP} answers): {', '.join(hidden)}.")

    # 2) every other question: its own coloured chart, two per row
    keys = [k for k in _keys(r) if k != STANDARD and QUESTION_BANK[k]["type"] not in WRITTEN]
    cols = st.columns(2)
    for i, key in enumerate(keys):
        q = QUESTION_BANK[key]
        col = data[key].astype(str) if key in data else pd.Series(dtype=str)
        answers = col[col.str.strip() != ""]
        people = len(answers)
        if q["type"] == "multiple":
            answers = answers.str.split("; ").explode()
        if q["type"] == "scale":
            answers = pd.to_numeric(answers, errors="coerce").dropna().astype(int).astype(str)
            order = ["1", "2", "3", "4", "5"]
        else:
            order = q.get("options", []) if q["type"] in ("choice", "multiple") else ["Yes", "No"]
        with cols[i % 2].container(border=True):
            st.markdown(f"**{_e(q['text'])}** &nbsp;{badge(plural(people, 'answer'), 'blue')}", unsafe_allow_html=True)
            if people < MIN_GROUP:
                st.caption(f":material/lock: Fewer than {MIN_GROUP} answers: hidden for privacy.")
                continue
            counts = answers.value_counts().reindex(order, fill_value=0).rename_axis("answer").reset_index(name="n")
            counts["pct"] = (counts["n"] / people * 100).round(0)
            counts["text"] = counts["pct"].astype(int).astype(str) + "%  (" + counts["n"].astype(str) + ")"
            colour = CHART_COLOURS[i % len(CHART_COLOURS)]
            fig = px.bar(counts, x="pct", y="answer", orientation="h", text="text",
                         color_discrete_sequence=[colour], labels={"pct": "% of answers", "answer": ""})
            fig.update_traces(textposition="outside", cliponaxis=False, marker_line_width=0)
            fig.update_xaxes(range=[0, 115], showticklabels=False)
            fig.update_yaxes(categoryorder="array", categoryarray=list(counts["answer"])[::-1])
            st.plotly_chart(_chart_layout(fig, 70 + 38 * len(counts)), use_container_width=True,
                            config={"displayModeBar": False}, key=f"rc_{r['survey_id']}_{key}")
            if q["type"] == "scale":
                nums = pd.to_numeric(answers, errors="coerce").dropna()
                st.caption(f"Average for this question: {nums.mean():.1f} / 5")
            if q["type"] == "multiple":
                st.caption("Students could tick more than one option.")
    written = [k for k in _keys(r) if QUESTION_BANK[k]["type"] in WRITTEN]
    if written:
        st.caption(f":material/edit_note: {plural(len(written), 'written question')} "
                   f"{'is' if len(written) == 1 else 'are'} summarised in the AI analysis above "
                   "(single answers are never shown here).")


def _clear_research_filters():
    for k in ("rs_topic", "rs_class", "rs_gen"):
        st.session_state.pop(k, None)
    st.session_state["ai_pick"] = None


GENERATIONS = {"1st Generation": "1", "2nd Generation": "2", "3rd Generation": "3", "4th Generation": "4"}
CAUTION = 10  # fewer responses than this: "interpret with caution"


def _generation_compare(r):
    """Compares the classes of ONE generation (1A, 1B …) in the chosen survey: same questions, same options.
    Numbers come from the app, grouped per class. Classes under 5 responses stay hidden. No teacher score."""
    with st.container(border=True):
        st.markdown(f"#### :material/compare_arrows: Compare classes of one generation")
        gen = st.segmented_control("Generation", list(GENERATIONS), key="rs_gen", label_visibility="collapsed")
        if not gen:
            st.caption("Choose a generation to compare its classes in this survey (only the same questions and the "
                       "same answer options are compared).")
            return
        level = GENERATIONS[gen]
        sent = [c for c in str(r["classes"]).split(",") if c and c.startswith(level)]
        data = survey_responses(r["survey_id"])
        counts = {c: int((data["class"] == c).sum()) for c in sent}
        shown = [c for c in sent if counts[c] >= MIN_GROUP]
        hidden = [c for c in sent if counts[c] < MIN_GROUP]
        st.markdown(" ".join(badge(f"{c}: n = {counts[c]}", "green" if counts[c] >= CAUTION else
                                   "orange" if counts[c] >= MIN_GROUP else "grey") for c in sent) or
                    "<span class='vm-small'>—</span>", unsafe_allow_html=True)
        if hidden:
            st.caption(f"🔒 Not shown (fewer than {MIN_GROUP} responses): {', '.join(hidden)}.")
        if len(shown) < 2:
            st.info(f"Not enough classes to compare: this survey was answered by "
                    f"{plural(len(shown), 'class')} of the {gen.lower()} with at least {MIN_GROUP} responses.")
            return
        if any(counts[c] < CAUTION for c in shown):
            st.warning(f"⚠️ Interpret with caution: some classes have fewer than {CAUTION} responses.")
        part = data[data["class"].isin(shown)]
        for key in _keys(r):
            q = QUESTION_BANK[key]
            if q["type"] in WRITTEN or key not in part:
                continue
            if q["type"] == "scale":
                ans = pd.to_numeric(part[key], errors="coerce").dropna().astype(int).astype(str)
                order = ["1", "2", "3", "4", "5"]
            elif q["type"] == "multiple":
                ans = part[key].fillna("").astype(str).str.split("; ").explode()
                order = q.get("options", [])
            else:
                ans = part[key].fillna("").astype(str)
                order = q.get("options", ["Yes", "No"] if q["type"] == "yesno" else [])
            frame = pd.DataFrame({"class": part.loc[ans.index, "class"].values, "answer": ans.values})
            frame = frame[frame["answer"].isin(order)]
            if frame.empty:
                continue
            n = part.groupby("class").size()  # % of the class's responses (checkboxes can add up to more than 100)
            pct = frame.groupby(["class", "answer"]).size().div(n, level="class").mul(100).round().reset_index(name="pct")
            pct["answer"] = pct["answer"].map(lambda a: q.get("labels", {}).get(a, a))
            labels = [q.get("labels", {}).get(o, o) for o in order]
            fig = px.bar(pct, x="answer", y="pct", color="class", barmode="group", text=pct["pct"].astype(int).astype(str) + "%",
                         category_orders={"answer": labels, "class": shown},
                         color_discrete_sequence=[PURPLE, BLUE, GREEN, ORANGE])
            fig.update_layout(xaxis_title=None, yaxis_title="% of the class", yaxis=dict(range=[0, 110]))
            st.markdown(f"**{_e(q['text'])}**")
            st.plotly_chart(_chart_layout(fig, 260), use_container_width=True, config={"displayModeBar": False},
                            key=f"gen_{r['survey_id']}_{level}_{key}")
        st.caption("Each bar is the share of that class's responses. Written answers are not compared. Classes are "
                   "compared, never teachers.")


def _research(usable, insights):
    """Survey selection with filters (lesson topic, class), the Research button and the class comparison."""
    with st.container(key="vm_research"):
        st.markdown(f"<div class='vm-as-h'><span>{svg_icon('search', 20, '#fff')}</span>Survey research</div>"
                    "<div class='vm-small' style='margin:4px 0 10px 0'>Choose a survey (the lesson topic and class "
                    "make the list shorter), then press <b>Research</b>. The analysis uses only the answers of that "
                    "selection.</div>", unsafe_allow_html=True)
        f2, f3 = st.columns([1.3, 1])
        pool = usable
        topics = sorted(t for t in pool["topic"].unique() if t)
        topic = f2.selectbox("Lesson topic", ["All topics"] + topics, key="rs_topic")
        pool = pool if topic == "All topics" else pool[pool["topic"] == topic]
        classes = sorted({c for cl in pool["classes"] for c in str(cl).split(",") if c})
        cls = f3.selectbox("Class", ["All classes"] + classes, key="rs_class")
        if cls != "All classes":
            pool = pool[pool["classes"].apply(lambda c: cls in str(c).split(","))]
        if pool.empty:
            st.info("No survey matches this selection.")
            return

        # the existing "Choose a survey" list, now narrowed by the filters above
        per_class = completions_by_survey_class()
        def answers_for(r):
            return per_class.get((r["survey_id"], cls), 0) if cls != "All classes" else int(r["answered"])
        labels = {r["survey_id"]: f"{r['title']} · {r['subject']} · {r['topic']} · "
                                  f"{plural(answers_for(r), 'response')}"
                                  + (f" in {cls}" if cls != "All classes" else "")
                                  + (" · AI insight ready" if r["survey_id"] in insights else "")
                  for _, r in pool.iterrows()}
        labels = dict(sorted(labels.items(), key=lambda kv: kv[1].lower()))  # A-Z, always the same order
        if st.session_state.get("ai_pick") not in labels:  # the filters changed: nothing is chosen
            st.session_state["ai_pick"] = None
        c1, c2, c3 = st.columns([3.2, 1, 0.8], vertical_alignment="bottom")
        sid = c1.selectbox("Choose a survey", list(labels), format_func=labels.get, key="ai_pick",
                           placeholder="None selected – choose a survey…")
        go = c2.button(":material/search: Research", type="primary", use_container_width=True, key="rs_go",
                       disabled=sid is None)
        c3.button(":material/close: Clear", use_container_width=True, key="rs_clear", on_click=_clear_research_filters)
    if sid is None:
        st.info("Choose a survey above. The filters (lesson topic, class) make the list shorter.",
                icon=":material/info:")
        return

    r = usable[usable["survey_id"] == sid].iloc[0]
    data = survey_responses(sid)
    if cls != "All classes":
        data = data[data["class"] == cls]
    picked = f"{cls}" if cls != "All classes" else "all classes"
    st.markdown(f"<div class='vm-head-card'>{_avatar(r['subject'])}<div><h2>{_e(r['title'])}</h2>"
                f"<div class='vm-small' style='margin-top:4px'>{badge(r['subject'].upper(), 'blue')} &nbsp;"
                f"{_e(r['topic'])} · {badge(picked.upper(), 'purple')} · "
                f"{plural(len(data), 'response')}</div></div></div>", unsafe_allow_html=True)
    _generation_compare(r)

    results = st.session_state.setdefault("research", {})
    key = (sid, cls)
    if go:
        _guard()
        entry = {"n": len(data), "time": datetime.now().strftime("%d %b %Y, %H:%M"), "text": None, "error": None}
        if len(data) < MIN_GROUP:
            entry["error"] = (f"Only {plural(len(data), 'response')} for this selection. At least {MIN_GROUP} are "
                              "needed, so the answers stay hidden to protect student privacy.")
        else:
            try:
                with st.spinner("Researching the selected answers…"):
                    entry["text"], entry["model"] = generate_research(data, r["title"], r["subject"], r["topic"],
                                                                       picked)
                log_answers_view(sid, f"AI research · {picked}", len(data))
            except AIUnavailable as problem:
                entry["error"] = str(problem)
        results[key] = entry

    entry = results.get(key)
    if not entry:
        st.info("Choose the survey and class, then press **Research** to analyse exactly these answers. "
                "You can change the class and press Research again at any time.", icon=":material/info:")
        saved = insights.get(sid)
        if saved:
            with st.expander("Saved insight for the whole survey (all classes)"):
                _ai_panel(r, int(r["answered"]), saved, button=False)
        return

    st.markdown(f"#### :material/analytics: Analyze this · {_e(r['title'])} · {_e(picked)}")
    st.caption(f"Research made {entry['time']} from {plural(entry['n'], 'response')}. "
               "All findings come only from this selection.")
    if len(data) >= MIN_GROUP:
        ok = data[data["understood"].astype(str) != ""] if "understood" in data else data.iloc[0:0]
        if len(ok) >= MIN_GROUP:
            yes = round((ok["understood"] == "Yes, completely").mean() * 100)
            part = round((ok["understood"] == "Partly").mean() * 100)
            no = round((ok["understood"] == "No").mean() * 100)
            stat_cards([(len(data), "RESPONSES", "navy", "💬", picked),
                        (f"{yes}%", "FULLY UNDERSTOOD", "green", "✅", "of these answers"),
                        (f"{part}%", "PARTIALLY", "orange", "⏳", "of these answers"),
                        (f"{no}%", "DID NOT UNDERSTAND", "red", "🆘", "of these answers")])
    if entry.get("error"):
        st.warning(entry["error"], icon=":material/lock:")
    elif entry.get("text"):
        level, note = confidence(entry["n"])
        (st.warning if level == "low" else st.info if level == "medium" else st.success)(note)
        _insight_cards(entry["text"], RESEARCH_PARTS)
        st.caption(f"{entry.get('model', '')} · The numbers come from the app; the AI only explains them and can "
                   "make mistakes.")
    if len(data) >= MIN_GROUP:
        _research_charts(r, data, picked)


def ai_insights_section():
    _guard()
    st.markdown(CSS, unsafe_allow_html=True)
    page_title("AI Insights", "🤖")
    _show_msg()
    st.markdown(f"<div class='vm-hero-ai'><div><h3>Insights that help teachers teach better</h3>"
                "<p>Strengths, difficulties, likely causes and suggestions for every survey, plus an assistant "
                f"you can ask.</p></div><div class='slogan'>{SLOGAN}</div></div>", unsafe_allow_html=True)
    surveys = load_surveys()
    insights = latest_insights()
    usable = surveys[surveys["state"].isin(["open", "closed"]) & (surveys["answered"] > 0)]
    with_ai = sum(1 for i in usable["survey_id"] if i in insights)
    waiting = sum(1 for _, r in usable.iterrows() if r["survey_id"] not in insights and r["answered"] >= MIN_GROUP)
    stat_cards([("ON" if ai_switched_on() else "OFF", "AI ASSISTANT", "green" if ai_switched_on() else "grey", "🤖",
                 "explains the numbers only"),
                (with_ai, "SURVEYS WITH INSIGHT", "purple", "🧠", "saved analyses"),
                (waiting, "READY TO ANALYSE", "orange", "⏳", f"{MIN_GROUP} or more responses"),
                (len(usable), "SURVEYS WITH ANSWERS", "navy", "📝", "active or closed")])
    t1, t2 = st.columns([3, 1.2], vertical_alignment="center")
    t1.caption("The AI only explains numbers the app calculated and never invents data. When it is off, every other "
               "part of VisionMap AI keeps working.")
    on = t2.toggle("AI is on" if ai_switched_on() else "AI is off", value=ai_switched_on(), key="ai_toggle")
    if on != ai_switched_on():
        set_setting("ai_enabled", "1" if on else "0")
        st.rerun()

    left, right = st.columns([1.7, 1], gap="large")
    with right:
        _assistant()
    with left:
        if usable.empty:
            st.info("No survey has answers yet.")
            return
        _research(usable.sort_values("created", ascending=False), insights)


# =====================================================================
#  PAGE ENTRY
# =====================================================================
def surveys_section():
    _guard()
    st.markdown(CSS, unsafe_allow_html=True)
    view = st.session_state.get("sv_view", "list")
    if view == "builder":
        builder_view()
    elif view == "detail" and st.session_state.get("sv_id"):
        detail_view(st.session_state["sv_id"])
    else:
        list_view()
