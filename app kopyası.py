import os
from datetime import datetime

import pandas as pd
import streamlit as st

from reports import show_reports

# ---------- 1. BASIC SETTINGS ----------
st.set_page_config(page_title="VisionMapp", page_icon="🗺️", layout="wide")

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

TEACHERS_FILE = f"{DATA_DIR}/teachers.csv"
STUDENTS_FILE = f"{DATA_DIR}/students.csv"
RESPONSES_FILE = f"{DATA_DIR}/responses.csv"

TEACHER_COLS = ["first_name", "last_name", "subject", "email"]
STUDENT_COLS = ["first_name", "last_name", "class"]
RESPONSE_COLS = ["timestamp", "class", "student", "subject", "teacher",
                 "understood", "difficult_part", "clarity", "needs_example"]

CLASSES = ["1A", "1B", "2A", "2B"]
SUBJECTS = ["Turkish", "Math", "English"]
HOST_PASSWORD = "visionmapp2026"

# ---------- 2. LOOK (purple + green banner) ----------
st.markdown("""
<style>
.banner {background: linear-gradient(90deg, #7C3AED, #10B981);
         padding: 18px 24px; border-radius: 14px; color: white; margin-bottom: 18px;}
.banner h1 {margin: 0; color: white;}
.banner p {margin: 0;}
</style>
<div class="banner">
  <h1>VisionMapp 🗺️</h1>
  <p>Anonymous student feedback, turned into insights.</p>
</div>
""", unsafe_allow_html=True)


# ---------- 3. HELPER FUNCTIONS (read / write data) ----------
def load_data(path, columns):
    if os.path.exists(path):
        return pd.read_csv(path, dtype=str).fillna("")
    return pd.DataFrame(columns=columns)


def save_data(df, path):
    df.to_csv(path, index=False)


def load_demo_data():
    teachers = pd.DataFrame([
        {"first_name": "Ayse", "last_name": "Yilmaz", "subject": "Turkish", "email": "ayse@example.com"},
        {"first_name": "Mehmet", "last_name": "Kaya", "subject": "Math", "email": "mehmet@example.com"},
        {"first_name": "Emma", "last_name": "Brown", "subject": "English", "email": "emma@example.com"},
    ])
    first = ["Ali", "Zeynep", "Can", "Elif", "Deniz", "Mert", "Selin", "Burak", "Defne", "Kerem"]
    last = ["Demir", "Sahin", "Celik", "Arslan", "Polat", "Aydin", "Koc", "Ozturk", "Yildiz", "Aksoy"]
    rows = []
    for ci, c in enumerate(CLASSES):
        for i in range(10):
            rows.append({"first_name": first[i], "last_name": last[(i + ci) % 10], "class": c})
    save_data(teachers, TEACHERS_FILE)
    save_data(pd.DataFrame(rows), STUDENTS_FILE)


# ---------- 4. STUDENT SECTION ----------
def student_page():
    st.header("Student Section")
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    students = load_data(STUDENTS_FILE, STUDENT_COLS)

    if teachers.empty or students.empty:
        st.info("The host has not added teachers and students yet.")
        return

    c1, c2, c3 = st.columns(3)
    chosen_class = c1.selectbox("Select your class", CLASSES)
    class_students = students[students["class"] == chosen_class]
    names = sorted((class_students["first_name"] + " " + class_students["last_name"]).tolist())
    chosen_name = c2.selectbox("Select your name & surname", names)
    subject = c3.selectbox("Select Subject", SUBJECTS)

    # find the teacher of this subject automatically
    match = teachers[teachers["subject"] == subject]
    if match.empty:
        teacher_name = "Not assigned"
    else:
        teacher_name = match.iloc[0]["first_name"] + " " + match.iloc[0]["last_name"]
    st.success(f"Teacher: **{teacher_name}**")

    with st.form("survey"):
        q1 = st.radio("1. Did you understand today's topic?",
                      ["Yes, completely", "Partly", "No"], index=None)
        q2 = st.text_area("2. Which part of the lesson did you find difficult?")
        q3 = st.slider("3. Was the teacher's explanation clear? (1 = not clear, 5 = very clear)", 1, 5, 3)
        q4 = st.radio("4. Do you need another example on this topic?", ["Yes", "No"], index=None)
        send = st.form_submit_button("Submit")

    if send:
        if q1 is None or q4 is None:
            st.warning("Please answer questions 1 and 4.")
            return

        responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
        student_id = f"{chosen_name} ({chosen_class})"
        today = datetime.now().strftime("%Y-%m-%d")

        already = responses[
            (responses["student"] == student_id)
            & (responses["subject"] == subject)
            & (responses["timestamp"].str.startswith(today))
        ]
        if not already.empty:
            st.error("You already submitted feedback for this subject today.")
            return

        new_row = pd.DataFrame([{
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "class": chosen_class, "student": student_id, "subject": subject,
            "teacher": teacher_name, "understood": q1, "difficult_part": q2.strip(),
            "clarity": str(q3), "needs_example": q4,
        }])
        save_data(pd.concat([responses, new_row], ignore_index=True), RESPONSES_FILE)
        st.balloons()
        st.success("Thank you! Your answers were sent anonymously to your teacher.")


# ---------- 5. HOST PANEL ----------
def host_page():
    st.header("Host Panel")

    if not st.session_state.get("host_ok"):
        pwd = st.text_input("Host password", type="password")
        if st.button("Log in"):
            if pwd == HOST_PASSWORD:
                st.session_state["host_ok"] = True
                st.rerun()
            else:
                st.error("Wrong password.")
        return

    tab1, tab2, tab3, tab4 = st.tabs(["📊 Dashboard", "👩‍🏫 Teachers", "🎓 Students", "📈 Reports"])

    # --- Dashboard ---
    with tab1:
        students = load_data(STUDENTS_FILE, STUDENT_COLS)
        responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
        today = datetime.now().strftime("%Y-%m-%d")
        today_resp = responses[responses["timestamp"].str.startswith(today)]
        voted = today_resp["student"].nunique()
        not_voted = max(len(students) - voted, 0)

        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Total students", len(students))
        m2.metric("Voted today", voted)
        m3.metric("Not voted today", not_voted)
        m4.metric("All responses", len(responses))

        st.subheader("Latest responses (names hidden)")
        if responses.empty:
            st.info("No responses yet.")
        else:
            st.dataframe(responses.drop(columns=["student"]).tail(10))

        st.divider()
        if st.button("Load demo teachers & students"):
            load_demo_data()
            st.success("Demo data loaded! Open the other tabs to see it.")

    # --- Teachers ---
    with tab2:
        teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
        with st.form("add_teacher", clear_on_submit=True):
            a, b = st.columns(2)
            fn = a.text_input("First name")
            ln = b.text_input("Last name")
            subj = a.selectbox("Subject", SUBJECTS)
            email = b.text_input("Email")
            ok = st.form_submit_button("Save teacher")
        if ok:
            if fn and ln and email:
                new = pd.DataFrame([{"first_name": fn, "last_name": ln,
                                     "subject": subj, "email": email}])
                teachers = pd.concat([teachers, new], ignore_index=True)
                save_data(teachers, TEACHERS_FILE)
                st.success("Teacher saved.")
            else:
                st.warning("Please fill in all fields.")
        st.dataframe(teachers)

    # --- Students ---
    with tab3:
        students = load_data(STUDENTS_FILE, STUDENT_COLS)
        with st.form("add_student", clear_on_submit=True):
            a, b, c = st.columns(3)
            fn = a.text_input("First name")
            ln = b.text_input("Last name")
            cl = c.selectbox("Class", CLASSES)
            ok = st.form_submit_button("Save student")
        if ok:
            if fn and ln:
                new = pd.DataFrame([{"first_name": fn, "last_name": ln, "class": cl}])
                students = pd.concat([students, new], ignore_index=True)
                save_data(students, STUDENTS_FILE)
                st.success("Student saved.")
            else:
                st.warning("Please fill in all fields.")
        st.dataframe(students)

    # --- Reports ---
    with tab4:
        show_reports()


# ---------- 6. MENU ----------
st.sidebar.title("VisionMapp 🗺️")
page = st.sidebar.radio("Go to", ["Student Section", "Host Panel"])

if page == "Student Section":
    student_page()
else:
    host_page()