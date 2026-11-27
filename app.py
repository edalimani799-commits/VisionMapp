import os
from datetime import datetime
import hashlib
import secrets

import pandas as pd
import streamlit as st

from reports import show_reports, smart_summary, class_breakdown, ai_conclusion, weekly_progress, teacher_pdf
from reports import mind_map
from reports import DEMO_MODE
# ---------- 1. BASIC SETTINGS ----------
st.set_page_config(page_title="VisionMapp", page_icon="🗺️", layout="wide")

DATA_DIR = "data"
os.makedirs(DATA_DIR, exist_ok=True)

TEACHERS_FILE = f"{DATA_DIR}/teachers.csv"
STUDENTS_FILE = f"{DATA_DIR}/students.csv"
RESPONSES_FILE = f"{DATA_DIR}/responses.csv"
SURVEYS_FILE = f"{DATA_DIR}/surveys.csv"
SURVEY_COLS = ["survey_id", "title", "subject", "teacher", "topic", "created", "classes", "questions", "status"]
COMPLETIONS_FILE = f"{DATA_DIR}/completions.csv"
COMPLETION_COLS = ["timestamp", "student", "class", "subject", "survey_id"]


TEACHER_COLS = ["first_name", "last_name", "subject", "email", "username", "password", "active"]
STUDENT_COLS = ["first_name", "last_name", "class", "username", "password"]
RESPONSE_COLS = ["timestamp", "class", "student", "subject", "teacher",
                 "understood", "difficult_part", "clarity", "needs_example"]

CLASSES = ["1A", "1B", "2A", "2B"]
SUBJECTS = ["Turkish", "Math", "English"]

# Ready-made questions the host can pick from
QUESTION_BANK = {
    "understood": {
        "text": "Did you understand today's lesson?",
        "type": "choice",
        "options": ["Yes, completely", "Partly", "No"],
    },
    "difficult_part": {
        "text": "Which part of the lesson did you find difficult?",
        "type": "text",
    },
    "clarity": {
        "text": "Was the teacher's explanation clear? (1 = not clear, 5 = very clear)",
        "type": "scale",
    },
    "needs_example": {
        "text": "Do you need another example on this topic?",
        "type": "yesno",
    },
    "organised": {
        "text": "Was the lesson organised and easy to follow?",
        "type": "yesno",
    },
    "enjoyed": {
        "text": "Which part of the lesson did you enjoy most?",
        "type": "text",
    },
    "repeat": {
        "text": "What would you like the teacher to explain again?",
        "type": "text",
    },
}

DEFAULT_QUESTIONS = ["understood", "difficult_part", "clarity", "needs_example"]
MAX_ANSWER_CHARS = 500
HOST_PASSWORD = "visionmapp2026"




# ---------- 2. LOOK (VisionMapp design system) ----------
st.markdown("""
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
:root { --vm-purple:#7950D8; --vm-green:#20B486; --vm-amber:#F4A340; --vm-red:#E45B65; --vm-bg:#F5F6FA; --vm-card:#FFFFFF; --vm-text:#172033; --vm-muted:#778197; --vm-border:#E6E8EF; }
html, body, [class*="css"], .stApp { font-family:'Inter',sans-serif; }
.stApp { background:var(--vm-bg); }
.block-container { padding-top:2rem; max-width:1200px; }
h1,h2,h3 { color:var(--vm-text); font-weight:600; letter-spacing:-0.2px; }
h1 { font-size:1.9rem; }
h2 { font-size:1.35rem; }
h3 { font-size:1.1rem; }
p, label, .stMarkdown { color:var(--vm-text); }
.vm-header { background:var(--vm-card); border:1px solid var(--vm-border); border-left:5px solid var(--vm-purple); border-radius:16px; padding:22px 26px; margin-bottom:26px; box-shadow:0 1px 3px rgba(23,32,51,0.06); }
.vm-header h1 { margin:0; color:var(--vm-purple); }
.vm-header p { margin:6px 0 0 0; color:var(--vm-muted); font-size:0.95rem; }
div[data-testid="stMetric"] { background:var(--vm-card); border:1px solid var(--vm-border); border-radius:14px; padding:18px 20px; box-shadow:0 1px 3px rgba(23,32,51,0.06); }
div[data-testid="stMetricLabel"] p { color:var(--vm-muted); font-size:0.82rem; font-weight:500; text-transform:uppercase; letter-spacing:0.4px; }
div[data-testid="stMetricValue"] { color:var(--vm-text); font-size:1.9rem; font-weight:700; }
.stTabs [data-baseweb="tab-list"] { gap:4px; border-bottom:1px solid var(--vm-border); }
.stTabs [data-baseweb="tab"] { font-size:0.95rem; font-weight:500; color:var(--vm-muted); padding:10px 16px; }
.stTabs [aria-selected="true"] { color:var(--vm-purple); font-weight:600; }
.stButton > button, .stFormSubmitButton > button { background:var(--vm-purple); color:#FFFFFF; border:none; border-radius:10px; padding:10px 22px; font-weight:500; transition:all 0.15s ease; }
.stButton > button:hover, .stFormSubmitButton > button:hover { background:#6840C4; color:#FFFFFF; transform:translateY(-1px); }
.stDownloadButton > button { background:var(--vm-green); color:#FFFFFF; border:none; border-radius:10px; padding:10px 22px; font-weight:500; }
div[data-testid="stForm"], div[data-testid="stDataFrame"], .js-plotly-plot { background:var(--vm-card); border:1px solid var(--vm-border); border-radius:14px; padding:18px; box-shadow:0 1px 3px rgba(23,32,51,0.06); }
div[data-testid="stAlert"] { border-radius:12px; border:none; }
section[data-testid="stSidebar"] { background:var(--vm-card); border-right:1px solid var(--vm-border); }
section[data-testid="stSidebar"] h1 { font-size:1.25rem; color:var(--vm-purple); }
.stTextInput input, .stTextArea textarea, .stSelectbox div[data-baseweb="select"] > div { border-radius:10px; border-color:var(--vm-border); }
</style>
<div class="vm-header">
<h1>VisionMapp</h1>
<p>Understand Better. Teach Smarter. Improve Together.</p>
</div>
""", unsafe_allow_html=True)

if DEMO_MODE:
    st.warning("🧪 **Demo mode:** the students, teachers and answers shown here are sample data "
               "created for the competition prototype. They are not real student feedback.")

# ---------- 2b. PASSWORD SECURITY ----------
import hashlib
import secrets


def hash_password(password, salt=None):
    """Turns a password into a secure hash. The real password is never stored."""
    if salt is None:
        salt = secrets.token_hex(8)
    digest = hashlib.sha256((salt + password).encode()).hexdigest()
    return f"{salt}${digest}"


def check_password(password, stored):
    """Checks a typed password against the stored hash."""
    if not stored or "$" not in str(stored):
        return False
    salt = str(stored).split("$")[0]
    return hash_password(password, salt) == stored
# ---------- 3. HELPER FUNCTIONS (read / write data) ----------
def load_data(path, columns):
    if os.path.exists(path):
        df = pd.read_csv(path, dtype=str).fillna("")
        for col in columns:
            if col not in df.columns:
                df[col] = ""
        return df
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

# ---------- 3b. LOGIN CREATION ----------
def make_username(first, last, taken):
    """Creates a username like ali.demir, adds a number if it is already used."""
    base = f"{first}.{last}".lower().replace(" ", "")
    name = base
    counter = 2
    while name in taken:
        name = f"{base}{counter}"
        counter += 1
    return name


def create_logins(df, path, columns):
    """Gives a username and password to everyone who does not have one yet."""
    taken = set(df["username"].tolist())
    new_logins = []
    for i, row in df.iterrows():
        if row["username"]:
            continue
        username = make_username(row["first_name"], row["last_name"], taken)
        taken.add(username)
        password = secrets.token_hex(3)
        df.at[i, "username"] = username
        df.at[i, "password"] = hash_password(password)
        new_logins.append({"name": f"{row['first_name']} {row['last_name']}",
                           "username": username, "password": password})
    save_data(df, path)
    return pd.DataFrame(new_logins)
def save_login_list(new_logins, path):
    """Keeps an up-to-date login list in the project folder. Old passwords are replaced."""
    if os.path.exists(path):
        old = pd.read_csv(path, dtype=str, encoding="utf-8-sig")
        old = old[~old["username"].isin(new_logins["username"])]
        new_logins = pd.concat([old, new_logins], ignore_index=True)
    new_logins.to_csv(path, index=False, encoding="utf-8-sig")
    # ---------- 4. STUDENT SECTION ----------
def student_login():
    """Shows the login form. Returns the logged-in student row, or None."""
    students = load_data(STUDENTS_FILE, STUDENT_COLS)

    if st.session_state.get("student_user"):
        me = students[students["username"] == st.session_state["student_user"]]
        if not me.empty:
            return me.iloc[0]
        st.session_state.pop("student_user", None)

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
        else:
            st.session_state["student_user"] = me.iloc[0]["username"]
            st.rerun()
    return None


def student_page():
    st.header("Student Section")
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    students = load_data(STUDENTS_FILE, STUDENT_COLS)

    if teachers.empty or students.empty:
        st.info("The host has not added teachers and students yet.")
        return

    me = student_login()
    if me is None:
        return

    top1, top2 = st.columns([4, 1])
    top1.success(f"Welcome, **{me['first_name']} {me['last_name']}** · Class **{me['class']}**")
    if top2.button("Log out"):
        st.session_state.pop("student_user", None)
        st.rerun()

    chosen_class = me["class"]
    chosen_name = f"{me['first_name']} {me['last_name']}"

    # find the survey from the link (?survey=...)
    survey_id = st.query_params.get("survey", "")
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    survey_row = surveys[surveys["survey_id"] == survey_id]
    if not survey_row.empty:
        st.info(f"📝 Survey: **{survey_row.iloc[0]['title']}** · Topic: **{survey_row.iloc[0]['topic']}**")
        subject = survey_row.iloc[0]["subject"]
        st.write(f"Subject: **{subject}**")
    else:
        subject = st.selectbox("Select Subject", SUBJECTS)

    # ---- My Surveys: which surveys were sent to my class, and did I answer them? ----
    all_surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    my_done = load_data(COMPLETIONS_FILE, COMPLETION_COLS)
    my_done = my_done[my_done["student"] == f"{chosen_name} ({chosen_class})"]

    published = all_surveys[all_surveys["status"] == "published"]
    published = all_surveys[all_surveys["status"] == "published"]
    mine = published[published["classes"].str.contains(chosen_class, na=False)]
    st.subheader("📋 My Surveys")
    if mine.empty:
        st.info("No surveys have been sent to your class yet.")
    else:
        done_ids = set(my_done["survey_id"].tolist())
        total = len(mine)
        completed = len([s for s in mine["survey_id"] if s in done_ids])
        pending = total - completed
        percent = round(completed / total * 100) if total else 0

        o1, o2, o3, o4 = st.columns(4)
        o1.metric("Total surveys", total)
        o2.metric("Completed", completed)
        o3.metric("Pending", pending)
        o4.metric("Completion", f"{percent}%")

        def show_list(rows):
            if rows.empty:
                st.info("Nothing here.")
                return
            for _, s in rows.iloc[::-1].iterrows():
                if s["survey_id"] in done_ids:
                    status = "✅ Successfully Done"
                else:
                    status = "❌ Not Done"
                st.markdown(
                    f"**{s['title']}** · {s['subject']} · Teacher: {s['teacher']}  \n"
                    f"Topic: {s['topic']} · Sent: {s['created']}  \n"
                    f"{status}"
                )
                st.divider()

        t_all, t_done, t_pending = st.tabs(["All surveys", "✅ Completed", "❌ Pending"])
        with t_all:
            show_list(mine)
        with t_done:
            show_list(mine[mine["survey_id"].isin(done_ids)])
        with t_pending:
            show_list(mine[~mine["survey_id"].isin(done_ids)])

    # find the teacher of this subject automatically
    match = teachers[teachers["subject"] == subject]
    if match.empty:
        teacher_name = "Not assigned"
    else:
        teacher_name = match.iloc[0]["first_name"] + " " + match.iloc[0]["last_name"]
    st.success(f"Teacher: **{teacher_name}**")

        # which questions did the host choose for this survey?
    if not survey_row.empty and survey_row.iloc[0]["questions"]:
        q_keys = survey_row.iloc[0]["questions"].split(",")
    else:
        q_keys = DEFAULT_QUESTIONS
    q_keys = [k for k in q_keys if k in QUESTION_BANK]

    answers = {}
    with st.form("survey"):
        for n, key in enumerate(q_keys, start=1):
            q = QUESTION_BANK[key]
            label = f"{n}. {q['text']}"
            if q["type"] == "choice":
                answers[key] = st.radio(label, q["options"], index=None)
            elif q["type"] == "yesno":
                answers[key] = st.radio(label, ["Yes", "No"], index=None, key=f"yn_{key}")
            elif q["type"] == "scale":
                answers[key] = str(st.slider(label, 1, 5, 3))
            else:
                answers[key] = st.text_area(label, max_chars=MAX_ANSWER_CHARS)
                st.caption(f"Maximum {MAX_ANSWER_CHARS} characters.")
        send = st.form_submit_button("Submit")
    if send:
        missing = [QUESTION_BANK[k]["text"] for k in q_keys
                   if QUESTION_BANK[k]["type"] in ("choice", "yesno") and answers[k] is None]
        if missing:
            st.warning("Please answer all multiple-choice questions.")
            return

        responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
        student_id = f"{chosen_name} ({chosen_class})"
        today = datetime.now().strftime("%Y-%m-%d")

        done_before = load_data(COMPLETIONS_FILE, COMPLETION_COLS)
        already = done_before[
            (done_before["student"] == student_id)
            & (done_before["subject"] == subject)
            & (done_before["timestamp"].str.startswith(today))
        ]
        if not already.empty:
            st.error("You already submitted feedback for this subject today.")
            return

        # 1) anonymous answer: no student name is written here
        new_row = pd.DataFrame([{
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "class": chosen_class, "student": "", "subject": subject,
            "teacher": teacher_name,
            "understood": answers.get("understood", ""),
            "difficult_part": str(answers.get("difficult_part", "")).strip(),
            "clarity": answers.get("clarity", ""),
            "needs_example": answers.get("needs_example", ""),
        }])
        save_data(pd.concat([responses, new_row], ignore_index=True), RESPONSES_FILE)

        # 2) completion record: who answered, but no answers are stored here
        done = load_data(COMPLETIONS_FILE, COMPLETION_COLS)
        new_done = pd.DataFrame([{
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "student": student_id, "class": chosen_class,
            "subject": subject, "survey_id": survey_id,
        }])
        save_data(pd.concat([done, new_done], ignore_index=True), COMPLETIONS_FILE)

        st.balloons()
        st.success("Thank you! Your answers were sent anonymously to your teacher.")# ---------- 5. HOST PANEL ----------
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

    tab1, tab2, tab3, tab_surveys, tab4 = st.tabs(
        ["📊 Dashboard", "👩‍🏫 Teachers", "🎓 Students", "📝 Surveys", "📈 Reports"])

    # --- Dashboard ---
    with tab1:
        students = load_data(STUDENTS_FILE, STUDENT_COLS)
        responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
        today = datetime.now().strftime("%Y-%m-%d")
        done = load_data(COMPLETIONS_FILE, COMPLETION_COLS)
        # filters: the host can look at one class and/or one subject
        f1, f2 = st.columns(2)
        class_filter = f1.selectbox("Class", ["All classes"] + CLASSES, key="dash_class")
        subject_filter = f2.selectbox("Subject", ["All subjects"] + SUBJECTS, key="dash_subject")
        if class_filter != "All classes":
            students = students[students["class"] == class_filter]
            responses = responses[responses["class"] == class_filter]
            done = done[done["class"] == class_filter]
        if subject_filter != "All subjects":
            responses = responses[responses["subject"] == subject_filter]
            done = done[done["subject"] == subject_filter]
        today_done = done[done["timestamp"].str.startswith(today)]
        voted = today_done["student"].nunique()
        not_voted = max(len(students) - voted, 0)

        answered = responses[responses["understood"] != ""]
        if len(answered) >= 5:
            rate = f"{round((answered['understood'] == 'Yes, completely').mean() * 100)}%"
        else:
            rate = "🔒"

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("Total students", len(students))
        m2.metric("Voted today", voted)
        m3.metric("Not voted today", not_voted)
        m4.metric("All responses", len(responses))
        m5.metric("Understanding rate", rate)

        st.subheader("Latest responses (names hidden)")
        if responses.empty:
            st.info("No responses yet.")
        else:
            st.dataframe(responses.drop(columns=["student"]).tail(10))

        st.divider()
        with st.expander("⚠️ Danger zone: reset demo data"):
            st.warning("This replaces ALL teachers and students with demo data. "
                       "All usernames and passwords will be deleted.")
            sure = st.checkbox("I understand, all logins will be deleted", key="demo_sure")
            if st.button("Load demo teachers & students", disabled=not sure):
                load_demo_data()
                st.success("Demo data loaded. Create new logins in the Teachers and Students tabs.")

    # --- Teachers ---
    with tab2:
        teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
        st.markdown("**Manage teachers**")
        if teachers.empty:
            st.info("No teachers registered yet.")
        else:
            labels = (teachers["first_name"] + " " + teachers["last_name"] +
                      " (" + teachers["subject"] + ")").tolist()
            pick = st.selectbox("Select a teacher to manage", labels, key="manage_t")
            idx = labels.index(pick)
            t = teachers.iloc[idx]

            with st.form("edit_teacher"):
                e1, e2 = st.columns(2)
                new_first = e1.text_input("First name", value=t["first_name"])
                new_last = e2.text_input("Last name", value=t["last_name"])
                new_subject = e1.selectbox("Subject", SUBJECTS,
                                           index=SUBJECTS.index(t["subject"]) if t["subject"] in SUBJECTS else 0)
                new_email = e2.text_input("Email", value=t["email"])
                is_active = st.checkbox("Account active", value=(t["active"] != "no"))
                saved = st.form_submit_button("Save changes")

            if saved:
                teachers.at[teachers.index[idx], "first_name"] = new_first
                teachers.at[teachers.index[idx], "last_name"] = new_last
                teachers.at[teachers.index[idx], "subject"] = new_subject
                teachers.at[teachers.index[idx], "email"] = new_email
                teachers.at[teachers.index[idx], "active"] = "yes" if is_active else "no"
                save_data(teachers, TEACHERS_FILE)
                st.success("Teacher updated.")
                st.rerun()

            r1, r2 = st.columns(2)
            if r1.button("🔑 Reset password", key="reset_t"):
                new_pw = secrets.token_hex(3)
                teachers.at[teachers.index[idx], "password"] = hash_password(new_pw)
                save_data(teachers, TEACHERS_FILE)
                st.session_state["new_password"] = (pick, new_pw)
            if r2.button("🚫 Disable account", key="disable_t"):
                teachers.at[teachers.index[idx], "active"] = "no"
                save_data(teachers, TEACHERS_FILE)
                st.success("Account disabled.")
                st.rerun()
        st.divider()
        if st.session_state.get("new_password"):
            who, pw = st.session_state["new_password"]
            st.warning(f"🔑 New password for **{who}**: `{pw}`")
            st.caption("Write it down now. It will not be shown again.")
            if st.button("I wrote it down", key="clear_pw"):
                st.session_state.pop("new_password", None)
                st.rerun()
            st.divider()
            st.markdown("**Teacher logins**")
        missing_t = len(teachers[teachers["username"] == ""])
        if missing_t == 0:
            st.success("All teachers already have a login.")
        else:
            st.info(f"{missing_t} teachers do not have a login yet.")
            if st.button("Create logins for all teachers"):
                new_t = create_logins(teachers, TEACHERS_FILE, TEACHER_COLS)
                save_login_list(new_t, "giris_ogretmen.csv")
                st.success(f"Created {len(new_t)} logins. "
                           "Write them down now, passwords are not stored and cannot be shown again.")
                st.dataframe(new_t)
        st.divider()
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
        st.markdown("**Student logins**")
        missing = len(students[students["username"] == ""])
        if missing == 0:
            st.success("All students already have a login.")
        else:
            st.info(f"{missing} students do not have a login yet.")
            if st.button("Create logins for all students"):
                new_logins = create_logins(students, STUDENTS_FILE, STUDENT_COLS)
                save_login_list(new_logins, "giris_ogrenci.csv")
                st.success(f"Created {len(new_logins)} logins. "
                           "Write them down now, passwords are not stored and cannot be shown again.")
                st.dataframe(new_logins)
        st.divider()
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
    # --- Surveys ---
    with tab_surveys:
        teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
        st.subheader("Create a new survey")

        if teachers.empty:
            st.info("Please add teachers first (Teachers tab).")
        else:
            with st.form("add_survey", clear_on_submit=True):
                a, b = st.columns(2)
                title = a.text_input("Survey title")
                subj = b.selectbox("Subject", SUBJECTS)
                topic = a.text_input("Lesson topic")
                chosen_classes = st.multiselect("Send to classes", CLASSES, default=CLASSES)
                picked = st.multiselect(
                   "Questions (max 10)",
                    options=list(QUESTION_BANK.keys()),
                    default=DEFAULT_QUESTIONS,
                    format_func=lambda k: QUESTION_BANK[k]["text"],
                )
                ok = st.form_submit_button("Create survey")

            if ok:
                match = teachers[teachers["subject"] == subj]
                if not title or not topic:
                    st.warning("Please fill in all fields.")
                elif not picked:
                    st.warning("Please choose at least one question.")
                elif len(picked) > 10:
                    st.warning("A survey can have at most 10 questions.")                  
                    st.warning("Please fill in all fields.")
                elif match.empty:
                    st.warning(f"There is no teacher registered for {subj}.")
                else:
                    teacher_name = match.iloc[0]["first_name"] + " " + match.iloc[0]["last_name"]
                    old = load_data(SURVEYS_FILE, SURVEY_COLS)
                    new = pd.DataFrame([{
                        "survey_id": datetime.now().strftime("%Y%m%d%H%M%S"),
                        "title": title, "subject": subj, "teacher": teacher_name,
                        "topic": topic, "classes": chosen_classes,
                        "classes": ",".join(chosen_classes),
                        "questions": ",".join(picked),
                        "status": "draft",
                        "created": datetime.now().strftime("%Y-%m-%d %H:%M"),
                    }])
                    save_data(pd.concat([old, new], ignore_index=True), SURVEYS_FILE)
                    st.success("Draft created! Check the preview below and publish it when ready.")
                st.subheader("Your surveys")
        surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
        if surveys.empty:
            st.info("No surveys yet.")
        else:
            for _, row in surveys.iloc[::-1].iterrows():
                is_draft = row["status"] != "published"
                badge = "📝 Draft" if is_draft else "✅ Published"
                with st.expander(f"{badge} · {row['title']} · {row['subject']}", expanded=is_draft):
                    st.markdown(
                        f"**Subject:** {row['subject']}  \n"
                        f"**Teacher:** {row['teacher']}  \n"
                        f"**Topic:** {row['topic']}  \n"
                        f"**Classes:** {row['classes']}  \n"
                        f"**Created:** {row['created']}"
                    )
                    q_list = [k for k in str(row["questions"]).split(",") if k in QUESTION_BANK]
                    st.markdown(f"**Questions ({len(q_list)}):**")
                    for n, key in enumerate(q_list, start=1):
                        q = QUESTION_BANK[key]
                        st.write(f"{n}. {q['text']}  ·  *{q['type']}*")

                    if is_draft:
                        st.warning("This survey has not been sent to students yet.")
                        if st.button("🚀 Submit & Share", key=f"pub_{row['survey_id']}"):
                            all_s = load_data(SURVEYS_FILE, SURVEY_COLS)
                            all_s.loc[all_s["survey_id"] == row["survey_id"], "status"] = "published"
                            save_data(all_s, SURVEYS_FILE)
                            st.rerun()
                    else:
                        st.success("Published. Students can open this link:")
                        st.code(f"http://localhost:8501/?survey={row['survey_id']}")
    # --- Reports ---
    with tab4:
        show_reports()


# ---------- 5b. TEACHER SECTION ----------
def teacher_login():
    """Shows the teacher login form. Returns the logged-in teacher row, or None."""
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)

    if st.session_state.get("teacher_user"):
        me = teachers[teachers["username"] == st.session_state["teacher_user"]]
        if not me.empty:
            return me.iloc[0]
        st.session_state.pop("teacher_user", None)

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

    pdf = teacher_pdf(me, my_row["subject"], class_choice, mine)
    st.download_button("📄 Download PDF report", pdf,
                       file_name=f"VisionMapp_{my_row['last_name']}_{class_choice}.pdf".replace(" ", "_"),
                       mime="application/pdf")
    st.subheader("🧠 Smart Summary")
    st.info(smart_summary(mine))
    if class_choice == "All classes":
        class_breakdown(mine)
    st.subheader("🤖 AI Conclusion")
    for tip in ai_conclusion(mine):
        st.markdown(f"- {tip}")
    st.caption("Generated from real student answers. All numbers are calculated by the app.")
    mind_map(mine, my_row["subject"])
    weekly_progress(mine) 
    st.subheader("Topics students found difficult")
    hard = mine[mine["difficult_part"] != ""]["difficult_part"].value_counts()
    if len(mine) < 5 or hard.empty:
        st.write("Not enough data to show topics.")
    else:
        for topic, count in hard.head(5).items():
            st.write(f"- **{topic}**: {count} students")
    # ---------- 6. MENU ----------
st.sidebar.title("VisionMapp 🗺️")
page = st.sidebar.radio("Go to", ["Student Section", "Host Panel", "Teacher Section"])

st.sidebar.divider()
st.sidebar.caption("**VisionMapp** · firSTep 2026 prototype")
st.sidebar.caption("Anonymous student feedback → clear reports for teachers.")

if page == "Student Section":
    student_page()
elif page == "Host Panel":
    host_page()
else:
    teacher_page()