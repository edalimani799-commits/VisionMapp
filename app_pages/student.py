import hashlib
import secrets

import streamlit as st

from app_pages.common import ask_for_help_box, forgot_password_box, messages_box
from utils.styles import topbar, welcome_banner
import pandas as pd
from datetime import datetime, timedelta

from utils.auth import check_password
from utils.config import (
    COMPLETION_COLS, COMPLETIONS_FILE, DEFAULT_QUESTIONS, HELP_COLS, HELP_FILE,
    MAX_ANSWER_CHARS, QUESTION_BANK, RESPONSE_COLS, RESPONSES_FILE, SUBJECTS,
    STUDENTS_FILE, STUDENT_COLS, SURVEY_COLS, SURVEYS_FILE,
    TEACHERS_FILE, TEACHER_COLS,
)
from utils.storage import (
    AlreadySubmitted, SurveyNotAvailable, load_data, session_ok, submit_survey, update_answers,
)


# ---------- Answer codes ----------
def make_code():
    """A random private code like 4F9-A1C. Only the student sees it."""
    raw = secrets.token_hex(3).upper()
    return f"{raw[:3]}-{raw[3:]}"


def code_hash(code):
    """Codes are stored hashed, so nobody can read them from the file."""
    clean = str(code).replace("-", "").replace(" ", "").strip().upper()
    return hashlib.sha256(clean.encode()).hexdigest()


def is_open(survey, now_s):
    """A survey is open until its deadline (surveys without a deadline stay open)."""
    return survey["deadline"] == "" or now_s <= survey["deadline"]


def nice(deadline):
    try:
        return datetime.strptime(deadline, "%Y-%m-%d %H:%M").strftime("%d %b, %H:%M")
    except ValueError:
        return "no deadline"


# ---------- Login ----------
def student_login():
    """Shows the login form. Returns the logged-in student row, or None."""
    students = load_data(STUDENTS_FILE, STUDENT_COLS)

    if st.session_state.get("student_user"):
        me = students[students["username"] == st.session_state["student_user"]]
        if not me.empty and session_ok(me.iloc[0], st.session_state.get("student_version")):
            return me.iloc[0]
        # account disabled, deleted or password changed: this login has ended
        st.session_state.pop("student_user", None)
        st.info("Your session has ended. Please log in again.")

    st.subheader("Student Login")
    st.caption("Use the username and password given to you by your school.")
    with st.form("student_login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        ok = st.form_submit_button("Log in")

    if ok:
        me = students[students["username"] == username.strip().lower()]
        if me.empty or not check_password(password, me.iloc[0]["password"]):
            st.error("Wrong username or password.")
        elif me.iloc[0]["active"] == "no":
            st.error("This account has been disabled. Please contact the school administration.")
        else:
            st.session_state["student_user"] = me.iloc[0]["username"]
            st.session_state["student_version"] = me.iloc[0]["session_version"]
            st.rerun()
    forgot_password_box("student")
    return None


# ---------- The survey form (used for new answers and for changing answers) ----------
def survey_form(survey, form_key, old=None):
    """Shows the questions. Returns (answers, wants_help) after a valid submit, otherwise None."""
    q_keys = [k for k in str(survey["questions"]).split(",") if k in QUESTION_BANK]
    if not q_keys:
        q_keys = DEFAULT_QUESTIONS

    answers = {}
    with st.form(form_key):
        for n, key in enumerate(q_keys, start=1):
            q = QUESTION_BANK[key]
            label = f"{n}. {q['text']}"
            before = str(old.get(key, "")) if old is not None else ""
            if q["type"] in ("choice", "yesno"):
                options = q["options"] if q["type"] == "choice" else ["Yes", "No"]
                start = options.index(before) if before in options else None
                shown = q.get("labels", {})  # e.g. "Yes, completely" is shown as "Fully understood"
                answers[key] = st.radio(label, options, index=start, key=f"{form_key}_{key}",
                                        format_func=lambda o, s=shown: s.get(o, o))
            elif q["type"] == "multiple":  # checkboxes: more than one answer is allowed
                st.markdown(f"**{label}**  \n*You can choose more than one.*")
                picked_before = before.split("; ") if before else []
                ticks = [o for o in q["options"]
                         if st.checkbox(o, value=o in picked_before, key=f"{form_key}_{key}_{o}")]
                answers[key] = "; ".join(ticks)
            elif q["type"] == "scale":  # no answer is chosen for the student: they pick 1-5 themselves
                scale = ["1", "2", "3", "4", "5"]
                pick = st.radio(label if "1 =" in label else label + "  (1 = low, 5 = high)", scale, horizontal=True,
                                index=scale.index(before) if before in scale else None, key=f"{form_key}_{key}")
                answers[key] = pick
            else:  # short answer, or paragraph (a bigger box)
                answers[key] = st.text_area(label, value=before, max_chars=MAX_ANSWER_CHARS,
                                            height=160 if q["type"] == "paragraph" else None,
                                            key=f"{form_key}_{key}")
                st.caption(f"⚠️ Do not write your name or personal information. Maximum {MAX_ANSWER_CHARS} characters.")
        wants_help = False
        if old is None:
            wants_help = st.checkbox(":material/support: I would like extra help. The school may contact me.")
        sent = st.form_submit_button("Submit" if old is None else "Save changes")

    if not sent:
        return None
    missing = [k for k in q_keys if QUESTION_BANK[k]["type"] in ("choice", "yesno", "scale") and answers[k] is None]
    if missing:
        st.warning("Please answer all multiple-choice and rating questions.")
        return None
    return answers, wants_help


# ---------- Student page ----------
def student_page():
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    students = load_data(STUDENTS_FILE, STUDENT_COLS)

    if teachers.empty or students.empty:
        st.info("The Admin has not added teachers and students yet.")
        return

    me = student_login()
    if me is None:
        return

    topbar("Student Panel", f"{me['first_name']} {me['last_name']}")
    welcome_banner(f"{me['first_name']} {me['last_name']}", f"Class {me['class']} · Here are your surveys for today.")

    my_class = me["class"]
    student_id = f"{me['first_name']} {me['last_name']} ({my_class})"
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")

    st.info("🔒 Your answers are anonymous. Your teacher and the school only see grouped results. "
            "Your name is only shared if you ask for help.")
    messages_box("student", me["_id"])
    ask_for_help_box(me["_id"], SUBJECTS)

    # ---- Show the answer code right after submitting ----
    if st.session_state.get("last_code"):
        st.balloons()
        st.success("Thank you! Your answers were sent anonymously.")
        st.markdown("🔑 **Your private answer code:**")
        st.code(st.session_state["last_code"])
        st.warning("Save this code (for example, take a photo). With it you can view or change your "
                   "answers until the survey closes. It cannot be shown again, because the school "
                   "does not know which answers are yours.")
        if st.button("I saved my code"):
            st.session_state.pop("last_code", None)
            st.rerun()

    # ---- My Surveys ----
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    done = load_data(COMPLETIONS_FILE, COMPLETION_COLS)
    my_done = done[done["student"] == student_id]
    done_ids = set(my_done["survey_id"].tolist())
    done_when = dict(zip(my_done["survey_id"], my_done["timestamp"].str[:10]))
    soon_s = (datetime.now() + timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    published = surveys[surveys["status"] == "published"]
    mine = published[published["classes"].apply(lambda c: my_class in str(c).split(","))]

    st.subheader("📋 My Surveys")
    if mine.empty:
        st.info("No surveys have been sent to your class yet.")
    else:
        total = len(mine)
        completed = len([s for s in mine["survey_id"] if s in done_ids])
        pending = len([1 for _, x in mine.iterrows() if x["survey_id"] not in done_ids and is_open(x, now_s)])
        missed = total - completed - pending
        o1, o2, o3, o4, o5 = st.columns(5)
        o1.metric("Total surveys", total)
        o2.metric("Completed", completed)
        o3.metric("Pending", pending)
        o4.metric("Closed", missed, help="Closed before you answered")
        o5.metric("Completion", f"{round(completed / total * 100)}%")

        # S4: surveys that close within 24 hours and are not answered yet
        due = [x for _, x in mine.iterrows() if x["survey_id"] not in done_ids and is_open(x, now_s)
               and x["deadline"] and x["deadline"] <= soon_s]
        if due:
            st.warning(f"⏰ {len(due)} survey(s) close within 24 hours: " + ", ".join(f"**{x['title']}**" for x in due))

        # rule 99: filter surveys by subject
        subject_pick = st.selectbox("Filter by subject", ["All subjects"] + sorted(mine["subject"].unique()),
                                    key="student_subject")
        shown = mine if subject_pick == "All subjects" else mine[mine["subject"] == subject_pick]

        def show_list(rows, tab):
            if rows.empty:
                st.info("Nothing here.")
                return
            for _, s in rows.iloc[::-1].iterrows():
                if s["survey_id"] in done_ids:
                    status = f"✅ Completed · submitted on {done_when.get(s['survey_id'], '')}"
                elif is_open(s, now_s) and s["deadline"] and s["deadline"] <= soon_s:
                    status = f"⏰ **Due soon** · closes {nice(s['deadline'])}"
                elif is_open(s, now_s):
                    status = (f"⏳ Not done yet · closes {nice(s['deadline'])}" if s["deadline"]
                              else "⏳ Not done yet · no deadline")
                else:
                    status = "🔒 Closed · you can no longer submit a response"
                st.markdown(f"**{s['title']}** · {s['subject']} · Teacher: {s['teacher'] or '–'}  \n"
                            f"Topic: {s['topic']} · Sent: {s['created'][:10]}  \n{status}")
                if s["survey_id"] not in done_ids and is_open(s, now_s):
                    if st.button(":material/edit_note: Open survey", key=f"open_{tab}_{s['survey_id']}"):
                        st.query_params["survey"] = s["survey_id"]
                        st.rerun()
                st.divider()

        t_all, t_done, t_pending = st.tabs(["All surveys", ":material/check_circle: Completed", ":material/hourglass_top: Pending"])
        with t_all:
            show_list(shown, "all")
        with t_done:
            show_list(shown[shown["survey_id"].isin(done_ids)], "done")
        with t_pending:
            show_list(shown[shown.apply(lambda x: x["survey_id"] not in done_ids and is_open(x, now_s), axis=1)]
                      if len(shown) else shown, "pending")

    # ---- Answer the chosen survey ----
    survey_id = st.query_params.get("survey", "")
    if survey_id:
        st.subheader("📝 Survey")
        row = mine[mine["survey_id"] == survey_id]
        if row.empty:
            st.error("Survey not found.")
        elif survey_id in done_ids:
            st.success("✅ You already answered this survey. Use your answer code below to view or change it.")
        elif not is_open(row.iloc[0], now_s):
            st.warning("🔒 This survey has been closed by the school administrator. "
                       "You can no longer submit a response.")
        else:
            s = row.iloc[0]
            st.info(f"**{s['title']}** · {s['subject']} · Teacher: {s['teacher']} · "
                    f"Topic: {s['topic']} · Closes {nice(s['deadline'])}")
            result = survey_form(s, "new_answers")
            if result:
                answers, wants_help = result
                code = make_code()
                try:
                    # checked and saved on the server: who answered, what was answered (no name),
                    # and the help request. All together, or nothing.
                    submit_survey(me["username"], s["survey_id"], answers, wants_help, code_hash(code))
                except AlreadySubmitted:
                    st.error("You have already submitted this survey.")
                    st.stop()
                except SurveyNotAvailable as problem:
                    st.error(str(problem))
                    st.stop()
                st.session_state["last_code"] = code
                st.query_params.clear()
                st.rerun()
    elif not mine.empty:
        st.caption("👆 Choose a survey above and press **Open survey** to answer it.")

    # ---- My answers: view or change answers with the private code ----
    st.divider()
    st.subheader("🔑 My answers")
    st.caption("Enter the answer code you received after submitting a survey. "
               "You can view your answers and change them until the survey closes.")
    typed = st.text_input("Answer code", placeholder="e.g. 4F9-A1C", key="answer_code")
    if typed:
        responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
        found = responses[responses["code"] == code_hash(typed)]
        if found.empty:
            st.error("No answers found for this code. Please check it and try again.")
            return
        idx, old = found.index[0], found.iloc[0]
        srow = surveys[surveys["survey_id"] == old["survey_id"]]
        if srow.empty:
            st.error("The survey for this code no longer exists.")
            return
        s = srow.iloc[0]
        st.info(f"**{s['title']}** · {s['subject']} · answered on {old['timestamp']}")
        if is_open(s, now_s):
            st.caption(f"You can change your answers until {nice(s['deadline'])}.")
            result = survey_form(s, "edit_answers", old)
            if result:
                answers, _ = result
                try:
                    update_answers(code_hash(typed), answers)
                except SurveyNotAvailable as problem:
                    st.error(str(problem))
                    st.stop()
                st.success("✅ Your answers were updated. They are still anonymous.")
        else:
            st.warning("🔒 This survey is closed, so your answers can no longer be changed.")
            q_keys = [k for k in str(s["questions"]).split(",") if k in QUESTION_BANK] or DEFAULT_QUESTIONS
            for key in q_keys:
                st.markdown(f"**{QUESTION_BANK[key]['text']}**  \n{old.get(key, '') or '–'}")