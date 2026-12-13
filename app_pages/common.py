"""Small pieces used by the Student, Teacher and Parent panels."""
import html

import streamlit as st

from utils.notifications import (HELP_CATEGORIES, ask_for_help, mark_all_read, mark_message_read, messages_for,
                                 request_password)
from utils.storage import NotAllowed
from utils.styles import fill_blanks


def forgot_password_box(role):
    """Only the Admin can make a new password, so the person sends a request."""
    with st.expander(":material/key: Forgot your password?"):
        st.caption("Only the school Admin can give you a new password. "
                   "Send a request and the Admin will contact you.")
        user = st.text_input("Your username", key=f"forgot_{role}")
        if st.button("Send request to the Admin", key=f"forgot_btn_{role}") and fill_blanks({"Your username": user}):
            request_password(role, user)
            st.success("Thank you. If this username exists, the Admin has received your request.")


PRIORITY_COLOURS = {"High": ("#FDECEC", "#C62828"), "Normal": ("#EEF3FE", "#2F5BD3"), "Low": ("#F1F3F7", "#5B6478")}


def messages_box(role, person_id):
    """Notifications: messages from the school Admin (one system for students, teachers and parents).
    Only this person's own messages are loaded (checked on the server with role + id)."""
    msgs = messages_for(role, person_id)
    unread = [m for m in msgs if not m["is_read"]]
    title = f":material/notifications: Notifications ({len(unread)} new)" if unread else ":material/notifications: Notifications"
    with st.expander(title, expanded=bool(unread)):
        if not msgs:
            st.caption("No messages from the school yet.")
            return
        if unread and st.button(":material/done_all: Mark all as read", key=f"readall_{role}"):
            mark_all_read(role, person_id)
            st.rerun()
        for m in msgs[:30]:
            bg, fg = PRIORITY_COLOURS.get(m.get("priority") or "Normal", PRIORITY_COLOURS["Normal"])
            new = not m["is_read"]
            report = m.get("category") == "AI Report"
            border = "4px solid #6C3FD1" if new else "1px solid #E3E7EF"
            dot = "<span style='color:#6C3FD1;font-size:.7rem;font-weight:800'>● NEW</span> " if new else ""
            st.markdown(
                f"<div style='border:1px solid #E3E7EF;border-left:{border};border-radius:12px;padding:10px 14px;"
                f"margin-bottom:6px;background:{'#FBF9FF' if new else '#FFFFFF'}'>"
                f"<div style='display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap'>"
                f"<div>{dot}<b style='color:#0F2557'>{html.escape(m['title'])}</b></div>"
                f"<span style='color:#6B7488;font-size:.78rem'>{m['created_at'][:16]}</span></div>"
                f"<div style='font-size:.76rem;color:#6B7488;margin:2px 0 6px 0'>From {html.escape(m.get('sender') or 'School Admin')}"
                f" · {html.escape(m.get('category') or 'General Announcement')} · "
                f"<span style='background:{bg};color:{fg};border-radius:8px;padding:1px 7px;font-weight:700'>"
                f"{html.escape(m.get('priority') or 'Normal')}</span></div>"
                + ("<div style='font-size:.88rem;color:#3B4457'>📊 An AI analysis of your survey, reviewed by the "
                   "school. Open it below.</div></div>" if report else
                   f"<div style='white-space:pre-wrap;font-size:.92rem;color:#172033'>{html.escape(m['body'])}</div></div>"),
                unsafe_allow_html=True)
            if report and st.toggle(":material/auto_awesome: Open report", value=new, key=f"rep_{m['id']}"):
                with st.container(border=True):  # (no expander here: expanders cannot be nested)
                    st.markdown(m["body"])
            if new and st.button("Mark as read", key=f"read_{m['id']}"):
                mark_message_read(m["id"], role, person_id)
                st.rerun()


def ask_for_help_box(student_id, subjects):
    """A student asks the school for help. Only the request is sent, never survey answers."""
    with st.expander(":material/support: Ask for help"):
        st.caption("The school Admin reads your request and answers in your Notifications. "
                   "Your survey answers stay anonymous.")
        with st.form(f"help_form_{student_id}", clear_on_submit=True):
            c1, c2 = st.columns(2)
            category = c1.selectbox("Category *", HELP_CATEGORIES)
            subject = c2.selectbox("Subject (optional)", ["—"] + list(subjects))
            text = st.text_area("Describe your problem *", max_chars=800, height=110,
                                placeholder="e.g. I do not understand fractions and would like extra exercises.")
            sent = st.form_submit_button(":material/send: Send request", type="primary")
        if sent:
            try:
                ask_for_help(student_id, category, text, "" if subject == "—" else subject)
                st.success("Your request was sent. The school will answer in your Notifications.")
            except NotAllowed as problem:
                st.error(str(problem))
