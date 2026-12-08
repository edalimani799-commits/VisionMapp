from datetime import datetime, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from app_pages.common import forgot_password_box, messages_box
from utils.notifications import message_admin, my_admin_messages
from utils.notifications import HELP_STATUSES, TEACHER_MESSAGE_CATEGORIES, help_requests, latest_shared_insights, \
    is_answered, send_messages, teacher_send_message, update_help_request
from utils.styles import plural, topbar, welcome_banner

from reports import ai_conclusion, class_breakdown, mind_map, smart_summary
from utils.auth import check_password
from utils.config import (
    QUESTION_BANK, RESPONSE_COLS, RESPONSES_FILE, STUDENTS_FILE, STUDENT_COLS, SURVEYS_FILE, SURVEY_COLS, TEACHERS_FILE,
    TEACHER_COLS,
)
from utils.storage import (
    NotAllowed, action_plans, add_action_plan, class_sizes, completions_by_survey_class,
    load_data, session_ok, survey_state, teacher_classes,
)

GREEN, AMBER, RED, PURPLE = "#20B486", "#F4A340", "#E45B65", "#7950D8"
MIN = 5  # fewer answers than this are hidden to protect student privacy


def count_text(series, value):
    """'62% (13 of 21)', blank answers are not counted (rule 87, 88)."""
    answered = series[series != ""]
    if len(answered) == 0:
        return "–"
    n = int((answered == value).sum())
    return f"{round(n / len(answered) * 100)}% ({n} of {len(answered)})"


def teacher_login():
    """Shows the teacher login form. Returns the logged-in teacher row, or None."""
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)

    if st.session_state.get("teacher_user"):
        me = teachers[teachers["username"] == st.session_state["teacher_user"]]
        if not me.empty and session_ok(me.iloc[0], st.session_state.get("teacher_version")):
            return me.iloc[0]
        # account disabled, deleted or password changed: this login has ended
        st.session_state.pop("teacher_user", None)
        st.info("Your session has ended. Please log in again.")

    st.subheader("Teacher Login")
    st.caption("Use the username and password given to you by the school administration.")
    with st.form("teacher_login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        ok = st.form_submit_button("Log in")

    if ok:
        row = teachers[teachers["username"] == username.strip().lower()]
        if row.empty or not check_password(password, row.iloc[0]["password"]):
            st.error("Wrong username or password.")
        elif row.iloc[0]["active"] == "no":
            st.error("This account has been disabled. Please contact the school administration.")
        else:
            st.session_state["teacher_user"] = row.iloc[0]["username"]
            st.session_state["teacher_version"] = row.iloc[0]["session_version"]
            st.rerun()
    forgot_password_box("teacher")
    return None


def teacher_page():
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    if teachers.empty:
        st.info("No teachers registered yet.")
        return

    my_row = teacher_login()
    if my_row is None:
        return

    me = f"{my_row['first_name']} {my_row['last_name']}"
    topbar("Teacher Panel", me)
    welcome_banner(me, f"Subject: {my_row['subject']} · Here is how your classes are doing.")
    messages_box("teacher", my_row["_id"])

    # ---- only the classes this teacher is assigned to (rule 91) ----
    my_classes = teacher_classes(my_row["_id"])
    if not my_classes:
        st.info("You are not assigned to any class yet. Please contact the school administration.")
        return
    responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
    mine_all = responses[(responses["teacher"] == me) & (responses["class"].isin(my_classes))].copy()
    mine_all = mine_all.drop(columns=["student"])  # teachers only see anonymous, grouped results
    mine_all["clarity"] = pd.to_numeric(mine_all["clarity"], errors="coerce")

    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    my_surveys = surveys[(surveys["teacher"] == me) & (surveys["status"] == "published")].copy()
    my_surveys["state"] = [survey_state(r, now_s) for _, r in my_surveys.iterrows()]
    my_surveys = my_surveys[my_surveys["classes"].apply(
        lambda c: any(x in my_classes for x in str(c).split(",")))]
    saved_ai = latest_shared_insights()  # only AI reports the Admin reviewed and sent
    done = completions_by_survey_class()
    sizes = class_sizes()

    class_choice = st.selectbox("Show results for", ["All my classes"] + my_classes)
    classes_now = my_classes if class_choice == "All my classes" else [class_choice]
    mine = mine_all[mine_all["class"].isin(classes_now)]

    def participation(s):
        cls = [c for c in str(s["classes"]).split(",") if c in classes_now]
        expected = sum(sizes.get(c, 0) for c in cls)
        answered = sum(done.get((s["survey_id"], c), 0) for c in cls)
        return answered, expected

    notifications(my_surveys, participation, saved_ai, now_s,
                  sum(1 for h in help_requests("teacher", my_row["_id"]) if h["status"] == "new"))

    my_help = help_requests("teacher", my_row["_id"])
    new_help = sum(1 for h in my_help if h["status"] == "new")
    t_over, t_surveys, t_progress, t_plans, t_help, t_msg = st.tabs(
        ["📊 Overview", "📝 My Surveys", "📈 Progress", "🎯 Action Plans",
         f"🆘 Help Requests{f' ({new_help})' if new_help else ''}", "✉️ Message students"])
    with t_over:
        overview(me, my_row, class_choice, mine, my_surveys, saved_ai)
    with t_surveys:
        survey_list(my_row, my_surveys, mine, participation, saved_ai, class_choice, now_s)
    with t_progress:
        progress(mine)
    with t_plans:
        plan_history(my_row)
    with t_help:
        teacher_help(my_row, my_help)
    with t_msg:
        teacher_messages(my_row, my_classes)


def notifications(my_surveys, participation, saved_ai, now_s, new_help=0):
    """Short notices for the teacher (rule 92)."""
    notes = []
    if new_help:
        notes.append(f"🆘 **{plural(new_help, 'new help request')}** from your students (see Help Requests).")
    soon = (datetime.now() + timedelta(hours=24)).strftime("%Y-%m-%d %H:%M")
    week_ago = (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    for _, s in my_surveys.iterrows():
        answered, expected = participation(s)
        if s["state"] == "open":
            if s["deadline"] and s["deadline"] <= soon:
                notes.append(f"⏰ **{s['title']}** closes soon ({s['deadline']}).")
            if expected and answered / expected < 0.5:
                notes.append(f"📉 Low participation in **{s['title']}**: {answered} of {plural(expected, 'student')} "
                             "answered. A short reminder in class may help.")
        info = saved_ai.get(s["survey_id"])
        if info and (info.get("shared_at") or info["created_at"])[:10] >= week_ago:
            notes.append(f"🤖 New AI report for **{s['title']}** (see My Surveys).")
    with st.expander(f":material/notifications: Notifications ({len(notes)})", expanded=bool(notes)):
        if not notes:
            st.caption("Nothing new right now.")
        for n in notes:
            st.markdown(n)


def overview(me, my_row, class_choice, mine, my_surveys, saved_ai):
    if len(mine) < MIN:
        st.warning("🔒 Fewer than 5 responses here. Results are hidden to protect student privacy.")
        return
    m1, m2, m3 = st.columns(3)
    m1.metric("Understood completely", count_text(mine["understood"], "Yes, completely"))
    m2.metric("Partially understood", count_text(mine["understood"], "Partly"))
    m3.metric("Did not understand", count_text(mine["understood"], "No"))
    st.caption(f"Based on {len(mine)} anonymous responses. Unanswered questions are not counted.")

    # 8 Dec: no PDF any more; the AI reports are read inside the app (My Surveys → AI insight)

    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Did students understand?")
        answered = mine[mine["understood"] != ""]
        counts = answered["understood"].value_counts().rename_axis("answer").reset_index(name="students")
        fig = px.pie(counts, names="answer", values="students", hole=0.5, color="answer",
                     color_discrete_map={"Yes, completely": GREEN, "Partly": AMBER, "No": RED})
        fig.update_traces(textinfo="value+percent")
        st.plotly_chart(fig, use_container_width=True, key="teacher_pie")
    with c2:
        st.subheader("🧠 Smart Summary")
        st.info(smart_summary(mine))
        st.subheader("💡 Smart Tips")
        for tip in ai_conclusion(mine):
            st.markdown(f"- {tip}")
        st.caption("Calculated by the app from real student answers.")
    if class_choice == "All my classes":
        class_breakdown(mine)
    mind_map(mine, my_row["subject"])


def question_charts(data, q_keys, prefix):
    """Answer distribution for every question (choice, yes/no and scale questions)."""
    for n, key in enumerate(q_keys, start=1):
        q = QUESTION_BANK[key]
        if key not in data:
            continue
        if q["type"] == "scale":  # clarity is stored as a number (4.0) -> "4"
            answers = pd.to_numeric(data[key], errors="coerce").dropna().astype(int).astype(str)
        elif q["type"] == "multiple":  # checkboxes: every ticked option is counted
            answers = data[key][data[key] != ""].str.split("; ").explode()
        else:
            answers = data[key][data[key] != ""]
        if q["type"] in ("text", "paragraph"):
            st.markdown(f"**{n}. {q['text']}** · {plural(len(answers), 'written answer')} "
                        "(not shown one by one; they are summarised in the AI insight)")
            continue
        if len(answers) == 0:
            continue
        order = {"choice": q.get("options", []), "multiple": q.get("options", []), "yesno": ["Yes", "No"],
                 "scale": ["1", "2", "3", "4", "5"]}.get(q["type"], sorted(answers.unique()))
        counts = answers.value_counts().reindex(order, fill_value=0).rename_axis("answer").reset_index(name="students")
        counts["answer"] = counts["answer"].map(lambda a: q.get("labels", {}).get(a, a))
        fig = px.bar(counts, x="answer", y="students", text="students", color_discrete_sequence=[PURPLE])
        fig.update_layout(height=230, margin=dict(t=10, b=10, l=10, r=10), xaxis_title=None, yaxis_title=None)
        st.markdown(f"**{n}. {q['text']}** · {plural(len(answers), 'answer')}")
        st.plotly_chart(fig, use_container_width=True, config={"displayModeBar": False},
                        key=f"{prefix}_{key}")


def survey_list(my_row, my_surveys, mine, participation, saved_ai, class_choice, now_s):
    if my_surveys.empty:
        st.info("No surveys have been sent for your lessons yet.")
        return
    st.caption("Open surveys first, then closed ones. Results appear when a survey has at least 5 responses.")
    plans = action_plans(my_row["_id"])
    ordered = pd.concat([my_surveys[my_surveys["state"] == "open"].iloc[::-1],
                         my_surveys[my_surveys["state"] == "closed"].iloc[::-1]])
    for _, s in ordered.iterrows():
        answered, expected = participation(s)
        rate = round(answered / expected * 100) if expected else 0
        badge = "✅ Open" if s["state"] == "open" else "🔒 Closed"
        with st.expander(f"{badge} · {s['title']} · {answered}/{expected} answered ({rate}%)"):
            st.markdown(f"**Topic:** {s['topic']}  \n**Classes:** {s['classes']}  \n"
                        f"**Deadline:** {s['deadline'] or 'no deadline'}")
            st.progress(min(rate, 100) / 100, text=f"Completion: {answered} of {plural(expected, 'student')} ({rate}%)")
            if s["state"] == "open" and expected and rate < 50:
                st.warning(f"📉 Low participation: only {rate}% of students answered so far.")
            data = mine[mine["survey_id"] == s["survey_id"]]
            if len(data) < MIN:
                st.info("🔒 Fewer than 5 responses. Results are hidden to protect student privacy.")
            else:
                q_keys = [k for k in str(s["questions"]).split(",") if k in QUESTION_BANK]
                question_charts(data, q_keys, f"q_{s['survey_id']}")
            info = saved_ai.get(s["survey_id"])
            st.markdown("**🤖 AI insight**")
            if info:
                try:  # the same readable coloured cards as in the Admin panel (only grouped results)
                    from app_pages.surveys_admin import CSS as SURVEY_CSS, _insight_cards
                    st.markdown(SURVEY_CSS, unsafe_allow_html=True)
                    _insight_cards(info["text"])
                except Exception:
                    st.markdown(info["text"])
                st.caption(f"Created {info['created_at']} · Numbers are calculated by the app; "
                           "the AI only explains them and can make mistakes.")
            else:
                st.caption("No AI report yet. The school sends one after the survey has enough responses.")

            # ---- action plan for this survey (T2) ----
            st.markdown("**🎯 My action plan**")
            for p in [p for p in plans if p["survey_id"] == s["survey_id"]]:
                st.markdown(f"- *{p['created_at'][:16]} · {p['cls']}*: {p['text']}")
            with st.form(f"plan_{s['survey_id']}", clear_on_submit=True):
                text = st.text_area("What will you do in the next lessons?", max_chars=1000,
                                    placeholder="e.g. Start with 3 short worked examples on fractions.")
                if st.form_submit_button(":material/save: Save action plan"):
                    try:
                        add_action_plan(my_row["_id"], s["survey_id"],
                                        None if class_choice == "All my classes" else class_choice, text)
                        st.success("Action plan saved.")
                        st.rerun()
                    except NotAllowed as problem:
                        st.error(str(problem))


def progress(mine):
    """How understanding changed over time (T3). Periods with fewer than 5 answers are skipped."""
    view = st.radio("Show progress", ["Weekly", "Monthly"], horizontal=True, key="teacher_period")
    data = mine[mine["understood"] != ""].copy()
    if data.empty:
        st.info("No responses yet.")
        return
    dates = pd.to_datetime(data["timestamp"].str[:10])
    data["period"] = dates.dt.to_period("W" if view == "Weekly" else "M").dt.start_time
    table = data.groupby("period").agg(
        responses=("understood", "size"),
        understood=("understood", lambda x: round((x == "Yes, completely").mean() * 100))).reset_index()
    table = table[table["responses"] >= MIN]
    if table.empty:
        st.info("Not enough responses yet to show progress.")
        return
    table["Period"] = table["period"].dt.strftime("Week of %d %b" if view == "Weekly" else "%B %Y")
    if len(table) >= 2:
        last, before = table.iloc[-1]["understood"], table.iloc[-2]["understood"]
        st.metric(f"Understood completely ({table.iloc[-1]['Period']})", f"{last}%",
                  delta=f"{last - before} points vs previous {'week' if view == 'Weekly' else 'month'}")
    fig = px.line(table, x="Period", y="understood", markers=True, text="understood", range_y=[0, 100],
                  color_discrete_sequence=[GREEN], labels={"understood": "% understood completely"})
    fig.update_traces(textposition="top center")
    st.plotly_chart(fig, use_container_width=True, key="teacher_progress")
    st.dataframe(table[["Period", "responses", "understood"]].rename(
        columns={"responses": "Responses", "understood": "Understood completely %"}), hide_index=True)
    st.caption("Self-reported understanding. This shows how learning develops; it is not a teacher rating.")


def plan_history(my_row):
    plans = action_plans(my_row["_id"])
    st.subheader("🎯 My Action Plans")
    if not plans:
        st.info("No action plans yet. Open a survey in **My Surveys** and write what you will do next.")
        return
    for p in plans:
        st.markdown(f"**{p['title']}** · {p['cls']} · *{p['created_at'][:16]}*  \n{p['text']}")
        st.divider()


# ---------------- Help requests sent to this teacher (7 Dec) ----------------
HELP_LABEL = {"new": "New", "in_progress": "In Progress", "resolved": "Resolved",
              "closed": "Closed"}
HELP_COLOUR = {"new": "🟣", "in_progress": "🟠", "waiting": "🔵", "resolved": "🟢", "closed": "⚪"}


@st.dialog("Help request", width="large")
def teacher_help_dialog(h, my_row):
    me = f"{my_row['first_name']} {my_row['last_name']}"
    if h["status"] == "new":  # 8 Dec: opened by the teacher = In Progress (the student can no longer edit it)
        try:
            update_help_request(h["id"], "in_progress", actor=f"teacher:{my_row['_id']}", teacher_id=my_row["_id"])
            h["status"] = "in_progress"
        except NotAllowed:
            pass
    st.markdown(f"**{h['title'] or h['category']}** · {h['student']} · Class {h['class']}")
    st.caption(f"{h['category']} · {h['priority']} priority · sent {h['created_on']} · "
               f"status: {HELP_LABEL[h['status']]}")
    st.markdown(f"> {h['description']}")
    st.caption("🔒 Only the request is shown. The student's survey answers stay anonymous.")
    c1, c2 = st.columns([2, 1])
    status = c1.selectbox("Status", HELP_STATUSES, index=HELP_STATUSES.index(h["status"]),
                          format_func=HELP_LABEL.get, key=f"ths_{h['id']}")
    c2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    if c2.button(":material/save: Save status", use_container_width=True, key=f"thsave_{h['id']}"):
        try:
            update_help_request(h["id"], status, actor=f"teacher:{my_row['_id']}", teacher_id=my_row["_id"])
            st.session_state["teacher_msg"] = f"The request of {h['student']} was updated."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))
    if is_answered("help", h["id"]) or h["status"] == "closed":  # 8 Dec: one question -> one answer
        st.caption("✓ This request has already been answered (or is closed). Each request gets one answer.")
        return
    st.markdown("**Respond to the student**")
    body = st.text_area("Your answer", max_chars=2000, key=f"thb_{h['id']}",
                        placeholder="e.g. Come to room 12 on Monday after the 4th lesson, we will practise together.")
    if st.button(":material/send: Send answer", type="primary", key=f"thsend_{h['id']}"):
        try:
            send_messages([("student", h["student_id"])], h["student"],
                          f"About your help request: {h['title'] or h['category']}", body, "Help Request Response",
                          actor=f"teacher:{my_row['_id']}", related=("help", h["id"]),
                          sender=(me, "teacher", int(my_row["_id"])))
            # the answer makes the request Resolved by itself (one answer per request)
            st.session_state["teacher_msg"] = f"Your answer was sent to {h['student']}."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


def teacher_help(my_row, my_help):
    if st.session_state.get("teacher_msg"):
        st.success(st.session_state.pop("teacher_msg"))
    st.caption("Help requests that your students sent to you. Only you (and the school Admin) can see them.")
    if not my_help:
        st.info("No help requests yet.")
        return
    show = st.segmented_control("Show", ["Open", "All"], default="Open", key="th_show")
    rows = [h for h in my_help if show == "All" or h["status"] not in ("resolved", "closed")]
    if not rows:
        st.info("No open requests. 🎉")
    for h in rows:
        with st.container(border=True):
            a, b = st.columns([5, 1.2], vertical_alignment="center")
            a.markdown(f"{HELP_COLOUR[h['status']]} **{h['title'] or h['category']}** · {h['student']} · "
                       f"Class {h['class']}  \n{h['category']} · {h['priority']} priority · {h['created_on']} · "
                       f"*{HELP_LABEL[h['status']]}*" + (f" · ✎ Edited {str(h['edited_at'])[5:16]}"
                                                        if h.get("edited_at") else ""))
            if b.button(":material/open_in_full: Open", key=f"tho_{h['id']}", use_container_width=True):
                teacher_help_dialog(h, my_row)


# ---------------- Messages from the teacher to students of their own classes (7 Dec) ----------------
def teacher_messages(my_row, my_classes):
    from utils.storage import load_data as _load
    if st.session_state.get("tmsg_ok"):
        st.success(st.session_state.pop("tmsg_ok"))
    st.caption("Write to one student or to a whole class you teach. It appears in the students' Messages. "
               "Never write survey answers or passwords in a message.")
    with st.expander(":material/admin_panel_settings: Write to the School Administration"):
        with st.form("teacher_to_admin", clear_on_submit=True):
            a_title = st.text_input("Subject *", max_chars=120, key="ta_title")
            a_body = st.text_area("Message *", max_chars=2000, height=110, key="ta_body")
            to_admin = st.form_submit_button(":material/send: Send to the School Administration", type="primary")
        if to_admin:
            try:
                message_admin("teacher", my_row["_id"], a_title, a_body)
                st.session_state["tmsg_ok"] = "Your message was sent to the School Administration."
                st.rerun()
            except NotAllowed as problem:
                st.error(str(problem))
        for m in my_admin_messages("teacher", my_row["_id"])[:10]:
            st.caption(f"{m['created_at'][:16]} · {m['title']} · {'read' if m['is_read'] else 'not read yet'}")
    students = _load(STUDENTS_FILE, STUDENT_COLS)
    students = students[(students["class"].isin(my_classes)) & (students["active"] != "no")]
    with st.form("teacher_msg", clear_on_submit=True):
        c1, c2 = st.columns(2)
        kind = c1.radio("Send to", ["A whole class", "One student"], horizontal=True)
        cls = c2.selectbox("Class", my_classes)
        names = students[students["class"] == cls]
        labels = dict(zip(names["_id"], names["first_name"] + " " + names["last_name"]))
        who = st.selectbox("Student (only for “One student”)", list(labels), format_func=labels.get, index=None,
                           placeholder="Choose a student…")
        c3, _ = st.columns(2)
        category = c3.selectbox("Category", TEACHER_MESSAGE_CATEGORIES)
        title = st.text_input("Subject *", max_chars=120)
        body = st.text_area("Message *", max_chars=2000, height=130)
        sent = st.form_submit_button(":material/send: Send message", type="primary")
    if sent:
        try:
            if kind == "One student":
                if who is None:
                    raise NotAllowed("Please choose a student.")
                n = teacher_send_message(my_row["_id"], "student", who, title, body, category)
            else:
                n = teacher_send_message(my_row["_id"], "class", cls, title, body, category)
            st.session_state["tmsg_ok"] = f"Your message was sent to {plural(n, 'student')}."
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))
