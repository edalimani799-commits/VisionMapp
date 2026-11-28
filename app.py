import streamlit as st

from reports import DEMO_MODE
from app_pages.host import host_page
from app_pages.student import student_page
from app_pages.teacher import teacher_page
from utils.styles import apply_styles

st.set_page_config(page_title="VisionMapp", page_icon="🗺️", layout="wide")
apply_styles()

if DEMO_MODE:
    st.warning("🧪 **Demo mode:** the students, teachers and answers shown here are sample data "
               "created for the competition prototype. They are not real student feedback.")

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
