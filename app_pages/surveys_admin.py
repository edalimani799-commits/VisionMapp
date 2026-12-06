"""
VisionMapp – Admin: Surveys (table + Google-Forms-like builder) and AI Insights.

Rules kept from before:
  - Question 1 is always "Did you understand today's lesson?" (all reports use it).
  - A survey can be edited only while nobody has answered it.
  - Individual answers are anonymous, hidden below 5 answers, and every opening is logged.
  - The AI only explains numbers the app calculated. It can be switched off.
"""
import html
import secrets
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from utils.ai import AIUnavailable, ai_ready, ai_switched_on, confidence, generate_insight
from utils.config import CLASSES, DEFAULT_QUESTIONS, QUESTION_BANK, SUBJECTS, SURVEYS_FILE, SURVEY_COLS, \
    TEACHERS_FILE, TEACHER_COLS
from utils.exports import export_buttons, paginate
from utils.storage import (
    NotAllowed, add_custom_question, archive_survey, close_survey, delete_survey, latest_insights, load_data,
    log_answers_view, publish_survey, reopen_survey, restore_survey, save_data, save_insight, set_setting,
    survey_response_counts, survey_responses, survey_state, update_survey,
)
from utils.styles import BLUE, PURPLE, _html, badge, page_title, stat_cards, status_tabs

MAX_QUESTIONS = 10
TYPES = {"Multiple choice": "choice", "Short answer": "text", "Rating 1–5": "scale", "Yes / No": "yesno"}
TYPE_NAMES = {v: k for k, v in TYPES.items()}
STATE_PILL = {"draft": ("DRAFT", "grey"), "open": ("OPEN", "green"), "closed": ("CLOSED", "blue"),
              "archived": ("ARCHIVED", "orange")}

FORM_CSS = _html(f"""
<style>
[class*="st-key-vm_form_head"] {{ background:#fff; border-radius:14px; border-top:10px solid {PURPLE};
  padding:18px 20px 8px 20px; box-shadow:0 2px 10px rgba(15,37,87,.08); }}
[class*="st-key-vm_q_"] {{ background:#fff; border-radius:14px; border-left:6px solid {BLUE};
  padding:14px 18px 6px 18px; box-shadow:0 2px 10px rgba(15,37,87,.06); margin-bottom:6px; }}
.vm-form-hint {{ color:#6B7489; font-size:.85rem; margin:-4px 0 6px 0; }}
</style>
""")


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _msg(kind, text):
    st.session_state["survey_msg"] = (kind, text)


def _do(action, ok_text):
    """Runs one survey action, then reloads the page with a message."""
    try:
        action()
        _msg("ok", ok_text)
    except NotAllowed as problem:
        _msg("error", str(problem))
    st.rerun()


def _short_date(text):
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").strftime("%d %b %Y")
    except ValueError:
        return "—"


# =====================================================================
#  QUESTION BUILDER (looks like Google Forms)
# =====================================================================
def _start_builder(prefix, keys):
    """Puts the questions of a survey (or the default ones) into the builder."""
    questions = []
    for key in ["understood"] + [k for k in keys if k != "understood"]:
        if key in QUESTION_BANK:
            q = QUESTION_BANK[key]
            questions.append({"uid": secrets.token_hex(4), "key": key, "text": q["text"], "type": q["type"],
                              "options": list(q.get("options", []))})
    st.session_state[prefix] = questions


def _move(prefix, i, step):
    qs = st.session_state[prefix]
    j = i + step
    if 1 <= j < len(qs):  # question 1 never moves
        qs[i], qs[j] = qs[j], qs[i]


def _remove(prefix, i):
    st.session_state[prefix].pop(i)


def _add_blank(prefix):
    st.session_state[prefix].append({"uid": secrets.token_hex(4), "key": None, "text": "", "type": "choice",
                                     "options": ["Option 1", "Option 2"]})


def _add_from_bank(prefix, pick_key):
    key = st.session_state.get(pick_key)
    if key in QUESTION_BANK:
        q = QUESTION_BANK[key]
        st.session_state[prefix].append({"uid": secrets.token_hex(4), "key": key, "text": q["text"],
                                         "type": q["type"], "options": list(q.get("options", []))})
    st.session_state[pick_key] = None


def _question_cards(prefix):
    """Draws one card per question. Changes are kept in st.session_state[prefix]."""
    qs = st.session_state[prefix]
    for i, q in enumerate(qs):
        locked = q["key"] == "understood"
        with st.container(key=f"vm_q_{prefix}_{q['uid']}"):
            top = st.columns([6, 2.6], vertical_alignment="bottom")
            q["text"] = top[0].text_input(f"Question {i + 1}", value=q["text"], disabled=locked,
                                          key=f"{prefix}_text_{q['uid']}", placeholder="Untitled question")
            names = list(TYPES)
            q["type"] = TYPES[top[1].selectbox("Type", names, index=names.index(TYPE_NAMES[q["type"]]),
                                               disabled=locked, key=f"{prefix}_type_{q['uid']}")]
            if q["type"] == "choice":
                text = st.text_area("Answer options (one per line)", value="\n".join(q["options"]), height=96,
                                    disabled=locked, key=f"{prefix}_opts_{q['uid']}")
                q["options"] = [o.strip() for o in text.splitlines() if o.strip()]
            else:
                hint = {"text": "✍️ Students write a short answer (max 500 characters).",
                        "scale": "⭐ Students choose a number from 1 (low) to 5 (high).",
                        "yesno": "🔘 Students choose Yes or No."}[q["type"]]
                st.markdown(f'<div class="vm-form-hint">{hint}</div>', unsafe_allow_html=True)
            if locked:
                st.markdown('<div class="vm-form-hint">🔒 Always question 1, because every report uses it.</div>',
                            unsafe_allow_html=True)
            else:
                b = st.columns([1, 1, 1, 6])
                b[0].button("⬆", key=f"{prefix}_up_{q['uid']}", help="Move up", disabled=i <= 1,
                            on_click=_move, args=(prefix, i, -1))
                b[1].button("⬇", key=f"{prefix}_down_{q['uid']}", help="Move down", disabled=i == len(qs) - 1,
                            on_click=_move, args=(prefix, i, 1))
                b[2].button("🗑", key=f"{prefix}_del_{q['uid']}", help="Remove question",
                            on_click=_remove, args=(prefix, i))

    full = len(qs) >= MAX_QUESTIONS
    a1, a2, a3 = st.columns([1.3, 2.2, 0.9], vertical_alignment="bottom")
    a1.button("➕ Add question", key=f"{prefix}_add", on_click=_add_blank, args=(prefix,), disabled=full,
              use_container_width=True)
    used = {q["key"] for q in qs}
    bank = [k for k in QUESTION_BANK if k not in used]
    pick_key = f"{prefix}_bank"
    a2.selectbox("Or add a ready-made question", bank, index=None, key=pick_key, disabled=full or not bank,
                 format_func=lambda k: QUESTION_BANK[k]["text"], placeholder="Question bank…")
    a3.button("Add", key=f"{prefix}_bank_add", on_click=_add_from_bank, args=(prefix, pick_key),
              disabled=full or not bank, use_container_width=True)
    st.caption(f"{len(qs)} of {MAX_QUESTIONS} questions.")


def _builder_keys(prefix):
    """Checks the questions and returns their keys. New or changed questions are saved to the bank."""
    qs = st.session_state[prefix]
    for n, q in enumerate(qs, start=1):
        if not q["text"].strip():
            raise NotAllowed(f"Question {n} has no text.")
        if q["type"] == "choice" and len(q["options"]) < 2:
            raise NotAllowed(f"Question {n} needs at least 2 answer options.")
    keys = []
    for q in qs:
        same = (q["key"] in QUESTION_BANK and QUESTION_BANK[q["key"]]["text"] == q["text"].strip()
                and QUESTION_BANK[q["key"]]["type"] == q["type"]
                and list(QUESTION_BANK[q["key"]].get("options", [])) == (q["options"] if q["type"] == "choice" else []))
        keys.append(q["key"] if same else add_custom_question(q["text"], q["type"], q["options"]))
    return keys


def _survey_builder(prefix, row=None):
    """The whole form. row=None: a new survey. Returns nothing; saves and reloads on success."""
    st.markdown(FORM_CSS, unsafe_allow_html=True)
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    teachers = teachers[teachers["active"] != "no"]
    editing = row is not None

    with st.container(key=f"vm_form_head_{prefix}"):
        title = st.text_input("Survey title *", value=row["title"] if editing else "", key=f"{prefix}_title",
                              placeholder="e.g. Equations – week 3")
        topic = st.text_input("Lesson topic *", value=row["topic"] if editing else "", key=f"{prefix}_topic",
                              placeholder="What was the lesson about?")
        c1, c2 = st.columns(2)
        if editing:
            c1.text_input("Subject", value=row["subject"], disabled=True, key=f"{prefix}_subj_ro")
            c2.text_input("Teacher", value=row["teacher"] or "—", disabled=True, key=f"{prefix}_teach_ro")
            subj, teacher_name = row["subject"], row["teacher"]
        else:
            subj = c1.selectbox("Subject *", SUBJECTS, key=f"{prefix}_subj")
            mine = teachers[teachers["subject"] == subj]
            names = (mine["first_name"] + " " + mine["last_name"]).tolist()
            teacher_name = c2.selectbox("Teacher *", names, key=f"{prefix}_teacher",
                                        placeholder="No teacher for this subject" if not names else "Choose…")
        c3, c4 = st.columns([2, 1])
        old_classes = [c for c in str(row["classes"]).split(",") if c in CLASSES] if editing else CLASSES
        classes = c3.multiselect("Send to classes *", CLASSES, default=old_classes, key=f"{prefix}_classes")
        old_day = datetime.now().date() + timedelta(days=3)
        if editing and row["deadline"] and row["deadline"] > _now():
            old_day = datetime.strptime(row["deadline"][:10], "%Y-%m-%d").date()
        day = c4.date_input("Deadline (closes 23:59) *", value=old_day, key=f"{prefix}_day",
                            min_value=datetime.now().date())

    st.markdown("#### Questions")
    _question_cards(prefix)

    st.divider()
    b1, b2, b3 = st.columns([1, 1.3, 1.3])
    if b1.button("Cancel", key=f"{prefix}_cancel", use_container_width=True):
        st.session_state.pop(prefix, None)
        st.rerun()
    save = b2.button("💾 Save as draft" if not editing else "💾 Save changes", key=f"{prefix}_save",
                     use_container_width=True)
    publish = (not editing or row["status"] == "draft") and b3.button(
        "🚀 Save & publish", type="primary", key=f"{prefix}_pub", use_container_width=True)
    if not (save or publish):
        return
    try:
        if not title.strip() or not topic.strip():
            raise NotAllowed("Please fill in the survey title and the lesson topic.")
        if not classes:
            raise NotAllowed("Please choose at least one class.")
        if not editing and not teacher_name:
            raise NotAllowed(f"There is no active {subj} teacher. Add one on the Teachers page first.")
        keys = _builder_keys(prefix)
        deadline = f"{day} 23:59"
        if editing:
            sid = row["survey_id"]
            update_survey(sid, title, topic, classes, keys, deadline)
        else:
            sid = datetime.now().strftime("%Y%m%d%H%M%S")
            save_data(pd.DataFrame([{
                "survey_id": sid, "title": title.strip(), "subject": subj, "teacher": teacher_name,
                "topic": topic.strip(), "classes": ",".join(classes), "questions": ",".join(keys),
                "status": "draft", "created": _now(), "deadline": deadline}]), SURVEYS_FILE)
        if publish:
            publish_survey(sid)
            _msg("ok", f"“{title.strip()}” is published. Students of {', '.join(classes)} can answer it now.")
        else:
            _msg("ok", f"“{title.strip()}” was saved" + (" as a draft." if not editing else "."))
        st.session_state.pop(prefix, None)
        st.rerun()
    except NotAllowed as problem:
        st.error(str(problem))


@st.dialog("📝 Create a new survey", width="large")
def create_survey_dialog():
    if "qb_new" not in st.session_state:
        _start_builder("qb_new", DEFAULT_QUESTIONS)
    _survey_builder("qb_new")


@st.dialog("✏️ Edit survey", width="large")
def edit_survey_dialog(row, answered):
    if answered:
        st.info(f"🔒 {answered} student(s) have already answered “{row['title']}”, so its questions are locked "
                "(otherwise the results would mix different questions). Create a new survey instead.")
        return
    if row["state"] == "archived":
        st.info("🗄️ This survey is archived. Restore it first (👁️ Overview → Restore as draft).")
        return
    prefix = f"qb_{row['survey_id']}"
    if prefix not in st.session_state:
        _start_builder(prefix, [k for k in str(row["questions"]).split(",") if k])
    _survey_builder(prefix, row)


# =====================================================================
#  OVERVIEW, DELETE and individual answers
# =====================================================================
def anonymous_answers(row):
    """The Admin can read individual answers, but never who wrote them.
    No names, no dates, shuffled order, classes with fewer than 5 answers stay hidden. Logged."""
    data = survey_responses(row["survey_id"])
    q_keys = [k for k in str(row["questions"]).split(",") if k in QUESTION_BANK]
    counts = data["class"].value_counts()
    ok_classes = sorted(c for c, n in counts.items() if n >= 5)
    hidden = sorted(c for c, n in counts.items() if n < 5)
    pick = st.selectbox("Class", ["All classes"] + ok_classes, key=f"anon_cls_{row['survey_id']}")
    view = data[data["class"].isin(ok_classes)] if pick == "All classes" else data[data["class"] == pick]
    if len(view) < 5:
        st.info("🔒 Fewer than 5 answers. They are hidden to protect student privacy.")
        return
    st.warning("👁️ **This access is logged.** Answers are anonymous: no names, no dates, random order. "
               "Use them only to improve teaching.")
    logged = st.session_state.setdefault("answers_logged", set())
    if (row["survey_id"], pick) not in logged:
        log_answers_view(row["survey_id"], pick)
        logged.add((row["survey_id"], pick))
    table = view[[k for k in q_keys if k in view.columns]].sample(frac=1, random_state=7)
    table.columns = [f"{n}. {QUESTION_BANK[k]['text']}" for n, k in enumerate(table.columns, start=1)]
    st.dataframe(table.fillna("").astype(str).replace({"": "–", "None": "–", "nan": "–"}), hide_index=True)
    st.caption(f"{len(view)} anonymous answers. "
               + (f"Not shown (fewer than 5 answers): {', '.join(hidden)}." if hidden else ""))


@st.dialog("👁️ Survey overview", width="large")
def overview_dialog(row, answered, insight):
    sid, state, title = row["survey_id"], row["state"], row["title"]
    text, colour = STATE_PILL[state]
    st.markdown(f"### {html.escape(title)} &nbsp; {badge(text, colour)}", unsafe_allow_html=True)
    a, b = st.columns(2)
    a.markdown(f"**Subject:** {row['subject']}  \n**Teacher:** {row['teacher'] or '—'}  \n"
               f"**Topic:** {row['topic']}  \n**Classes:** {row['classes'] or '—'}")
    b.markdown(f"**Created:** {row['created']} by Admin  \n**Deadline:** {row['deadline'] or 'not set'}  \n"
               f"**Responses:** {answered}  \n**Survey ID:** `{sid}`")

    q_list = [k for k in str(row["questions"]).split(",") if k in QUESTION_BANK]
    st.markdown(f"**Questions ({len(q_list)})**")
    for n, key in enumerate(q_list, start=1):
        q = QUESTION_BANK[key]
        extra = f" — {' / '.join(q['options'])}" if q["type"] == "choice" else ""
        st.markdown(f"{n}. {q['text']} · *{TYPE_NAMES[q['type']]}{extra}*")

    st.divider()
    if state == "draft":
        st.warning("📝 Draft: students cannot see it yet.")
        need = not row["deadline"] or row["deadline"] <= _now()
        day = st.date_input("Deadline (closes at 23:59)", value=datetime.now().date() + timedelta(days=3),
                            key=f"ov_pub_{sid}") if need else None
        if st.button("🚀 Publish survey", type="primary", key=f"ov_pub_btn_{sid}"):
            _do(lambda: publish_survey(sid, f"{day} 23:59" if day else None),
                f"“{title}” is published. Students can answer it now.")
    elif state == "open":
        st.success("✅ Open. Students see it on their page after logging in.")
        if st.button("🔒 Close survey now", key=f"ov_close_{sid}"):
            try:
                close_survey(sid)
                note = f"“{title}” is closed. Answers already sent are kept."
                if answered >= 5 and ai_ready():  # the AI analysis runs when a survey closes
                    ok, ai_text = run_ai(row)
                    note += " " + ai_text
                _msg("ok", note)
            except NotAllowed as problem:
                _msg("error", str(problem))
            st.rerun()
    elif state == "closed":
        st.info("🔒 Closed. Students can no longer answer.")
        c1, c2 = st.columns([2, 1], vertical_alignment="bottom")
        day = c1.date_input("New deadline for reopening", value=datetime.now().date() + timedelta(days=3),
                            key=f"ov_reopen_{sid}")
        if c2.button("🔓 Reopen", key=f"ov_reopen_btn_{sid}", use_container_width=True):
            _do(lambda: reopen_survey(sid, f"{day} 23:59"),
                f"“{title}” is open again. Only students who have not answered yet can answer.")
    else:
        st.info("🗄️ Archived. Its questions, responses and reports are kept.")
        if st.button("♻️ Restore as draft", key=f"ov_restore_{sid}"):
            _do(lambda: restore_survey(sid), f"“{title}” is a draft again. Set a new deadline before publishing.")
    if state not in ("archived",):
        if st.button("🗄️ Archive", key=f"ov_archive_{sid}"):
            _do(lambda: archive_survey(sid), f"“{title}” was archived.")

    if state in ("open", "closed") and answered:
        st.divider()
        if insight:
            st.caption(f"🤖 An AI insight exists for this survey ({insight['created_at'][:16]}). "
                       "Open **AI Insights** in the menu to read it.")
        if answered >= 5 and st.checkbox("👁️ Show individual responses (anonymous, access is logged)",
                                         key=f"ov_anon_{sid}"):
            anonymous_answers(row)
        elif answered < 5:
            st.caption("🔒 Individual responses appear after at least 5 answers.")


@st.dialog("🗑️ Delete survey")
def delete_survey_dialog(row, answered):
    sid, title = row["survey_id"], row["title"]
    st.error(f"**Delete “{title}” permanently?** This cannot be undone.\n\n"
             f"**Will be deleted:** the survey, its questions, its {answered} responses, its reports and AI insights.\n\n"
             "**Will be kept:** all other surveys, students and teachers.")
    if row["state"] != "archived":
        st.info("💡 Tip: **Archive** hides the survey but keeps all its answers. You can restore it later.")
    c1, c2, c3 = st.columns(3)
    if c1.button("Cancel", use_container_width=True, key=f"del_no_{sid}"):
        st.rerun()
    if row["state"] != "archived" and c2.button("🗄️ Archive instead", use_container_width=True, key=f"del_arch_{sid}"):
        _do(lambda: archive_survey(sid), f"“{title}” was archived.")
    if c3.button("Delete permanently", type="primary", use_container_width=True, key=f"del_yes_{sid}"):
        def both():
            if row["state"] != "archived":
                archive_survey(sid)
            delete_survey(sid)
        _do(both, f"“{title}” was deleted permanently.")


# =====================================================================
#  SURVEYS PAGE (table)
# =====================================================================
def _clear_filters():
    for k in ("svf_search", "svf_subject", "svf_class", "svf_status", "svf_sort"):
        st.session_state.pop(k, None)


def surveys_section():
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    now_s = _now()
    counts = survey_response_counts()
    insights = latest_insights()
    surveys["state"] = [survey_state(r, now_s) for _, r in surveys.iterrows()] if len(surveys) else []
    surveys["answered"] = [counts.get(i, 0) for i in surveys["survey_id"]] if len(surveys) else []
    n = surveys["state"].value_counts().to_dict() if len(surveys) else {}

    t1, t2 = st.columns([3, 1.2], vertical_alignment="center")
    with t1:
        page_title("Surveys Management", "📝")
    if t2.button("➕ Create Survey", type="primary", use_container_width=True, key="new_survey"):
        st.session_state.pop("qb_new", None)
        create_survey_dialog()
    if st.session_state.get("survey_msg"):
        kind, text = st.session_state.pop("survey_msg")
        (st.success if kind == "ok" else st.error)(text)

    status_tabs([("All", len(surveys), "navy"), ("Draft", n.get("draft", 0), "grey"),
                 ("Open", n.get("open", 0), "green"), ("Closed", n.get("closed", 0), "blue"),
                 ("Archived", n.get("archived", 0), "orange")])

    with st.container(border=True):
        st.markdown("**▽ Filters**")
        f1, f2, f3, f4, f5, f6 = st.columns([2.6, 1.6, 1.3, 1.4, 1.6, 0.9])
        search = f1.text_input("Search", placeholder="Title or topic…", key="svf_search")
        subj = f2.selectbox("Subject", ["All Subjects"] + sorted(s for s in surveys["subject"].unique() if s)
                            if len(surveys) else ["All Subjects"], key="svf_subject")
        cls = f3.selectbox("Class", ["All Classes"] + CLASSES, key="svf_class")
        status = f4.selectbox("Status", ["All", "Draft", "Open", "Closed", "Archived"], key="svf_status")
        sort = f5.selectbox("Sort by", ["Newest first", "Oldest first", "Deadline", "Title A–Z", "Most responses"],
                            key="svf_sort")
        f6.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        f6.button("✕ Clear", on_click=_clear_filters, use_container_width=True, key="svf_clear")

    view = surveys.copy()
    if search:
        view = view[(view["title"] + " " + view["topic"]).str.contains(search, case=False, regex=False)]
    if subj != "All Subjects":
        view = view[view["subject"] == subj]
    if cls != "All Classes":
        view = view[view["classes"].apply(lambda c: cls in str(c).split(","))]
    if status != "All":
        view = view[view["state"] == status.lower()]
    by = {"Newest first": ("created", False), "Oldest first": ("created", True), "Deadline": ("deadline", True),
          "Title A–Z": ("title", True), "Most responses": ("answered", False)}[sort]
    if len(view):
        view = view.sort_values(by[0], ascending=by[1], key=(lambda s: s.str.lower()) if by[0] == "title" else None)

    export = pd.DataFrame({
        "Survey": view["title"], "Topic": view["topic"], "Subject": view["subject"], "Teacher": view["teacher"],
        "Classes": view["classes"].str.replace(",", ", "), "Created": view["created"].str[:10],
        "Deadline": view["deadline"].str[:10], "Status": view["state"].str.capitalize(),
        "Responses": view["answered"], "Created by": "Admin"})
    export_buttons(export, "Surveys", "surveys")
    page = paginate(view, "surveys")

    widths = [2.5, 1.3, 1.5, 1.2, 1.1, 1.1, 1.1, 0.9, 1.9]
    with st.container(key="vm_thead_surveys"):
        for col, head in zip(st.columns(widths), ["Survey", "Subject", "Teacher", "Classes", "Created",
                                                   "Deadline", "Status", "Answers", "Actions"]):
            col.markdown(f"**{head.upper()}**")
    if page.empty:
        st.info("No surveys match these filters." if len(surveys) else "No surveys yet. Click ➕ Create Survey.")
    for _, r in page.iterrows():
        sid = r["survey_id"]
        with st.container(key=f"vm_row_sv{sid}"):
            c = st.columns(widths, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(r['title'])}</b><br><span style='font-size:.8rem;color:#6B7489'>"
                          f"{html.escape(r['topic'])}</span>", unsafe_allow_html=True)
            c[1].write(r["subject"] or "—")
            c[2].write(r["teacher"] or "—")
            c[3].markdown(f"<span style='font-size:.85rem'>{html.escape(r['classes'].replace(',', ', ')) or '—'}"
                          "</span>", unsafe_allow_html=True)
            c[4].markdown(f"<span style='font-size:.85rem'>{_short_date(r['created'])}</span>", unsafe_allow_html=True)
            c[5].markdown(f"<span style='font-size:.85rem'>{_short_date(r['deadline'])}</span>",
                          unsafe_allow_html=True)
            text, colour = STATE_PILL[r["state"]]
            c[6].markdown(badge(text, colour), unsafe_allow_html=True)
            c[7].markdown(badge(str(r["answered"]), "blue"), unsafe_allow_html=True)
            a1, a2, a3 = c[8].columns(3)
            if a1.button("👁️", key=f"sv_view_{sid}", help="Overview"):
                overview_dialog(r, r["answered"], insights.get(sid))
            if a2.button("✏️", key=f"sv_edit_{sid}", help="Edit"):
                st.session_state.pop(f"qb_{sid}", None)
                edit_survey_dialog(r, r["answered"])
            if a3.button("🗑️", key=f"sv_del_{sid}", help="Delete"):
                delete_survey_dialog(r, r["answered"])
    st.caption("Every survey starts with “Did you understand today's lesson?”. Surveys are created by the Admin. "
               "A survey can be edited until the first student answers it.")


# =====================================================================
#  AI INSIGHTS PAGE
# =====================================================================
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


def ai_insights_section():
    page_title("AI Insights", "🤖")
    if st.session_state.get("survey_msg"):
        kind, text = st.session_state.pop("survey_msg")
        (st.success if kind == "ok" else st.error)(text)

    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    counts = survey_response_counts()
    insights = latest_insights()
    now_s = _now()
    surveys["state"] = [survey_state(r, now_s) for _, r in surveys.iterrows()] if len(surveys) else []
    surveys["answered"] = [counts.get(i, 0) for i in surveys["survey_id"]] if len(surveys) else []
    usable = surveys[surveys["state"].isin(["open", "closed"]) & (surveys["answered"] > 0)] if len(surveys) \
        else surveys
    with_ai = sum(1 for i in usable["survey_id"] if i in insights)
    waiting = sum(1 for _, r in usable.iterrows() if r["survey_id"] not in insights and r["answered"] >= 5)
    stat_cards([
        ("ON" if ai_switched_on() else "OFF", "AI ASSISTANT", "green" if ai_switched_on() else "grey", "🤖",
         "explains the numbers only"),
        (with_ai, "SURVEYS WITH INSIGHT", "purple", "🧠", "saved analyses"),
        (waiting, "READY TO ANALYSE", "orange", "⏳", "5 or more responses"),
        (len(usable), "SURVEYS WITH ANSWERS", "navy", "📝", "open or closed"),
    ])

    with st.container(border=True):
        a1, a2 = st.columns([3, 1.2], vertical_alignment="center")
        a1.markdown("**🤖 AI assistant**  \nWrites **strengths, difficulties, likely causes and suggestions** for "
                    "a survey. It only explains numbers the app calculated and never invents data. When it is off, "
                    "every other part of VisionMapp keeps working.")
        on = a2.toggle("AI is on" if ai_switched_on() else "AI is off", value=ai_switched_on(), key="ai_toggle")
        if on != ai_switched_on():
            set_setting("ai_enabled", "1" if on else "0")
            st.rerun()

    if usable.empty:
        st.info("No survey has answers yet.")
        return
    usable = usable.sort_values("created", ascending=False)
    labels = {r["survey_id"]: f"{r['title']} · {r['subject']} · {r['answered']} responses"
                              + (" · 🧠" if r["survey_id"] in insights else "") for _, r in usable.iterrows()}
    sid = st.selectbox("Choose a survey", list(labels), format_func=labels.get, key="ai_pick")
    row = usable[usable["survey_id"] == sid].iloc[0]
    answered, insight = row["answered"], insights.get(sid)

    with st.container(border=True):
        st.markdown(f"#### {html.escape(row['title'])}", unsafe_allow_html=True)
        st.caption(f"{row['subject']} · {row['topic']} · Classes: {row['classes']} · {answered} responses")
        if answered < 5:
            st.info("🔒 An AI analysis needs at least 5 responses (this protects student privacy).")
        elif insight:
            level, note = confidence(answered)
            (st.warning if level == "low" else st.info if level == "medium" else st.success)(note)
            st.markdown(insight["text"])
            st.caption(f"Created {insight['created_at']} · {insight['model']} · Numbers are calculated by the app; "
                       "the AI only explains them and can make mistakes.")
        else:
            st.caption("No AI insight for this survey yet.")
        if answered >= 5:
            if not ai_switched_on():
                st.caption("⏸️ The AI is switched off. Switch it on above to create an insight.")
            elif st.button("🔄 Create a new AI insight" if insight else "🤖 Generate AI insight", type="primary",
                           key=f"ai_go_{sid}"):
                ok, text = run_ai(row)
                _msg("ok" if ok else "error", text)
                st.rerun()
