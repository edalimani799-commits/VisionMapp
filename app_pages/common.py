"""Small pieces used by the Student, Teacher and Parent panels."""
import html

import streamlit as st

from utils.storage import mark_message_read, messages_for, request_password


def forgot_password_box(role):
    """Only the Admin can make a new password, so the person sends a request."""
    with st.expander(":material/key: Forgot your password?"):
        st.caption("Only the school Admin can give you a new password. "
                   "Send a request and the Admin will contact you.")
        user = st.text_input("Your username", key=f"forgot_{role}")
        if st.button("Send request to the Admin", key=f"forgot_btn_{role}"):
            request_password(role, user)
            st.success("Thank you. If this username exists, the Admin has received your request.")


def messages_box(role, person_id):
    """Messages from the Admin (for example an answer to a help request)."""
    msgs = messages_for(role, person_id)
    if not msgs:
        return
    unread = [m for m in msgs if not m["is_read"]]
    with st.expander(f":material/inbox: Messages from the school ({len(unread)} new)", expanded=bool(unread)):
        for m in msgs:
            new = "🔵 " if not m["is_read"] else ""
            st.markdown(f"{new}**{html.escape(m['title'])}** · "
                        f"<span style='color:#6B7488;font-size:0.8rem'>{m['created_at'][:16]}</span>",
                        unsafe_allow_html=True)
            st.write(m["body"])
            if not m["is_read"] and st.button("Mark as read", key=f"read_{m['id']}"):
                mark_message_read(m["id"])
                st.rerun()
            st.divider()
