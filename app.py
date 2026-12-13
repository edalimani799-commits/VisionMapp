import streamlit as st

from reports import DEMO_MODE
from app_pages.host import host_page
from app_pages.student import student_page
from app_pages.teacher import teacher_page
from utils.config import STUDENTS_FILE, STUDENT_COLS, TEACHERS_FILE, TEACHER_COLS
from utils.storage import load_data
from app_pages.parent import parent_name, parent_page
from utils.styles import BRAND, CAP_SVG, _html, apply_styles, sidebar_profile, svg_icon

st.set_page_config(page_title="VisionMap AI", page_icon=":material/map:", layout="wide")
apply_styles()

ROLES = {
    "Admin":   (CAP_SVG, "School administration: accounts, classes, surveys, reports."),
    "Teacher": (svg_icon("teacher", 34, "#fff"), "Your classes' anonymous feedback, insights and action plans."),
    "Student": (svg_icon("book", 34, "#fff"), "Answer your surveys anonymously and ask for help."),
    "Parent":  (svg_icon("users", 34, "#fff"), "Follow your child's survey participation and support plans."),
}
PAGE_KEYS = ["admin_page", "teacher_page_pick", "student_page", "parent_page"]  # 13 Dec: always start on Dashboard
LOGIN_KEYS = PAGE_KEYS + ["parent_user", "parent_version", "host_ok", "teacher_user", "teacher_version", "student_user", "student_version",
              "last_code", "student_page", "student_survey", "answer_code", "student_vault_key"]


def logged_in_name(role):
    """Returns the name of the logged-in user for this role, or None if nobody is logged in."""
    if role == "Admin" and st.session_state.get("host_ok"):
        from utils.storage import admin_profile
        return admin_profile()["full_name"]
    for r, key, path, cols in [("Teacher", "teacher_user", TEACHERS_FILE, TEACHER_COLS),
                               ("Student", "student_user", STUDENTS_FILE, STUDENT_COLS)]:
        if role == r and st.session_state.get(key):
            people = load_data(path, cols)
            me = people[people["username"] == st.session_state[key]]
            if not me.empty:
                return f"{me.iloc[0]['first_name']} {me.iloc[0]['last_name']}"
    if role == "Parent":
        return parent_name()
    return None


def log_out():
    for key in LOGIN_KEYS + ["role"]:
        st.session_state.pop(key, None)
    st.rerun()


def landing():
    """First screen: choose how you want to log in."""
    st.markdown(_html(f"""
    <div class="vm-hero">
      <h1>{svg_icon("map", 40, "#fff")} {BRAND}</h1>
      <p>Understand Better. Teach Smarter. Improve Together.</p>
      <p style="margin-top:14px;font-size:0.9rem">Anonymous student feedback, turned into clear insights for teachers and schools.</p>
    </div>"""), unsafe_allow_html=True)
    st.markdown("#### Continue as")
    cols = st.columns(4)
    for col, (role, (icon, text)) in zip(cols, ROLES.items()):
        with col:
            st.markdown(f'<div class="vm-rolecard"><div class="ico">{icon}</div><div class="t">{role}</div>'
                        f'<div class="d">{text}</div></div>', unsafe_allow_html=True)
            if st.button(f"Continue as {role}", key=f"role_{role}", use_container_width=True):
                st.session_state["role"] = role
                for key in PAGE_KEYS:  # a panel always opens on its Dashboard
                    st.session_state.pop(key, None)
                st.rerun()


# ---------------- page routing ----------------
if DEMO_MODE:
    st.markdown('<div class="vm-demo">🧪 <b>Demo mode:</b> all students, teachers and answers are sample data '
                'created for the competition prototype. They are not real student feedback.</div>',
                unsafe_allow_html=True)

role = st.session_state.get("role")
if role not in ROLES:
    landing()
    st.stop()

name = logged_in_name(role)
icon = ROLES[role][0]
if name:
    sidebar_profile(name, role, icon)
else:
    sidebar_profile("Not logged in", role, icon)
    if st.sidebar.button(":material/arrow_back: Choose another role"):
        log_out()

if role == "Admin":
    host_page()
elif role == "Teacher":
    teacher_page()
elif role == "Student":
    student_page()
else:
    parent_page()

if name:
    st.sidebar.markdown("<br>", unsafe_allow_html=True)
    if st.sidebar.button("⏻ Log out"):
        log_out()
