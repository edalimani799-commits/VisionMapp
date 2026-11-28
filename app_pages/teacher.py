import streamlit as st
import pandas as pd

from reports import (
    ai_conclusion, class_breakdown, mind_map, smart_summary,
    teacher_pdf, weekly_progress,
)
from utils.auth import check_password
from utils.config import (
    CLASSES, RESPONSE_COLS, RESPONSES_FILE, TEACHERS_FILE, TEACHER_COLS,
)
from utils.storage import latest_insights, load_data, session_ok
from utils.config import SURVEYS_FILE, SURVEY_COLS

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
    return None


def teacher_page():
    st.header("Teacher Section")
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    responses = load_data(RESPONSES_FILE, RESPONSE_COLS)

    if teachers.empty:
        st.info("No teachers registered yet.")
        return

    my_row = teacher_login()
    if my_row is None:
        return

    me = f"{my_row['first_name']} {my_row['last_name']}"
    top1, top2 = st.columns([4, 1])
    top1.success(f"Welcome, **{me}** · Subject: **{my_row['subject']}**")
    if top2.button("Log out", key="teacher_logout"):
        st.session_state.pop("teacher_user", None)
        st.rerun()
    mine = responses[responses["teacher"] == me].copy()

    if mine.empty:
        st.info("No feedback received yet.")
        return

    # student names are removed: teachers only see anonymous, grouped results
    mine = mine.drop(columns=["student"])
    mine["clarity"] = pd.to_numeric(mine["clarity"], errors="coerce")

    # teacher can look at all classes together or one class at a time
    class_choice = st.selectbox("Show results for", ["All classes"] + sorted(mine["class"].unique()))
    if class_choice != "All classes":
        mine = mine[mine["class"] == class_choice]
    if len(mine) < 5:
        st.warning("🔒 Fewer than 5 responses here. Results are hidden to protect student privacy.")
        return

    understood = round((mine["understood"] == "Yes, completely").mean() * 100)
    partly = round((mine["understood"] == "Partly").mean() * 100)
    no = round((mine["understood"] == "No").mean() * 100)

    m1, m2, m3 = st.columns(3)
    m1.metric("Understood completely", f"{understood}%")
    m2.metric("Partially understood", f"{partly}%")
    m3.metric("Did not understand", f"{no}%")

    # saved AI insights of this teacher's surveys (only surveys with at least 5 responses get one)
    my_surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    my_surveys = my_surveys[my_surveys["teacher"] == me]
    saved = latest_insights()
    my_insights = [(s["title"], saved[s["survey_id"]]) for _, s in my_surveys.iloc[::-1].iterrows()
                   if s["survey_id"] in saved]

    pdf = teacher_pdf(me, my_row["subject"], class_choice, mine, my_insights)
    st.download_button("📄 Download PDF report", pdf,
                       file_name=f"VisionMapp_{my_row['last_name']}_{class_choice}.pdf".replace(" ", "_"),
                       mime="application/pdf")
    st.subheader("🧠 Smart Summary")
    st.info(smart_summary(mine))
    if class_choice == "All classes":
        class_breakdown(mine)
    st.subheader("🤖 AI Insights")
    if not my_insights:
        st.info("No AI analysis yet. The school creates one when a survey has at least 5 responses.")
    else:
        pick = st.selectbox("Survey", [t for t, _ in my_insights], key="ai_pick")
        info = dict(my_insights)[pick]
        st.markdown(info["text"])
        st.caption(f"Created {info['created_at']} · Numbers are calculated by the app; "
                   "the AI only explains them and can make mistakes.")

    st.subheader("💡 Smart Tips")
    for tip in ai_conclusion(mine):
        st.markdown(f"- {tip}")
    st.caption("Calculated by the app from real student answers.")
    mind_map(mine, my_row["subject"])
