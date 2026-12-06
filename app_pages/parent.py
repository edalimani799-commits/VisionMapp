"""
Parent panel.

Rules (decided 6 Dec):
  - Only the Admin creates parent accounts and passwords. A parent cannot sign up
    and cannot change the password ("Forgot password?" asks the Admin).
  - A parent only sees the children the Admin linked to them.
  - A parent never sees any survey answers.
"""
import streamlit as st

from utils.auth import check_password
from utils.database import get_conn
from app_pages.common import forgot_password_box, messages_box
from utils.styles import topbar, welcome_banner


def _find_parent(username):
    conn = get_conn()
    try:
        return conn.execute("SELECT * FROM parents WHERE username = ?", (username,)).fetchone()
    finally:
        conn.close()


def _logged_in_parent():
    """Returns the parent row while the login is still valid, otherwise None."""
    user = st.session_state.get("parent_user")
    if not user:
        return None
    row = _find_parent(user)
    if row and row["active"] == 1 and str(row["session_version"]) == str(st.session_state.get("parent_version")):
        return row
    # account disabled, deleted or password changed by the Admin: this login has ended
    st.session_state.pop("parent_user", None)
    return None


def parent_name():
    row = _logged_in_parent()
    return f"{row['first_name']} {row['last_name']}" if row else None


def parent_login():
    st.markdown("### 👪 Parent Login")
    st.caption("Use the username and password given to you by the school. "
               "Parent accounts are created only by the school Admin.")
    with st.form("parent_login"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        ok = st.form_submit_button("Log in")
    if ok:
        row = _find_parent(username.strip().lower())
        if row is None or not check_password(password, row["password_hash"]):
            st.error("Wrong username or password.")
        elif row["active"] != 1:
            st.error("This account has been disabled. Please contact the school administration.")
        else:
            st.session_state["parent_user"] = row["username"]
            st.session_state["parent_version"] = row["session_version"]
            st.rerun()
    forgot_password_box("parent")


def parent_page():
    me = _logged_in_parent()
    if me is None:
        parent_login()
        return
    name = f"{me['first_name']} {me['last_name']}"
    topbar("Parent Panel", name)
    welcome_banner(name, "Follow your child's survey participation. For privacy, individual answers are not shown.")
    messages_box("parent", me["id"])
    st.info("Your child's dashboard is being prepared.")
