"""
VisionMap AI – Admin: Messages (8 Dec).

Two workspaces:
  Inbox            – messages students and teachers wrote to the School Administration (role / class / read filters)
  Message history  – messages the Admin sent, with View, Edit and Delete; "Create new message" opens the message window
Server-side checks are in utils/notifications.py (_require_host): only the Admin session can send, edit, delete or read
the inbox; students and teachers only ever see their own messages.
"""
import html
import secrets

import pandas as pd
import streamlit as st

from app_pages.notifications_admin import (CSS, HELP_BADGE, PRIO_BADGE, RECIPIENT_TYPES, ROLE_BADGE, _guard, _head, _kv,
                                           apply_history, history_filters, is_today, question_and_answers)
from utils.config import CLASSES
from utils.exports import export_buttons, paginate
from utils.notifications import (
    AI_REPORT, MESSAGE_CATEGORIES, PRIORITIES, admin_inbox, is_answered, linked_answers, batch_recipients, delete_inbox_message,
    delete_message_batch, edit_message_batch, message_history, recipients, related_question, send_messages,
    set_inbox_read,
)
from utils.storage import NotAllowed, all_accounts, mark_plan_read, plans_for_admin, set_plan_visible
from utils.styles import badge, fill_blanks, overview_boxes, page_title, plural, stat_cards


def _done(text):
    """Close the window and show the same success message as the other windows."""
    st.session_state["msg_flash"] = text
    st.rerun()


# =====================================================================
#  WINDOWS
# =====================================================================
@st.dialog("Send message", width="large")  # the same title as the other message windows
def compose_dialog():
    _guard()
    if "sm_nonce" not in st.session_state:  # one id per open window: a double click can never send twice
        st.session_state["sm_nonce"] = secrets.token_hex(4)
    nonce = st.session_state["sm_nonce"]
    accounts = all_accounts()
    accounts = accounts[accounts["active"] == 1].copy()
    accounts["label"] = accounts["first_name"] + " " + accounts["last_name"] + accounts["detail"].map(
        lambda d: f" ({d})" if d else "")
    c1, c2 = st.columns(2)
    rtype = c1.selectbox("Recipient type *", list(RECIPIENT_TYPES), key="sm_type")
    kind = RECIPIENT_TYPES[rtype]
    people, label = [], ""
    if kind in ("student", "teacher", "parent"):
        opts = accounts[accounts["role"] == kind.title()].sort_values("label")
        pick = c2.selectbox("Select recipient *", opts["_id"].tolist(), index=None, key="sm_pick",
                            format_func=dict(zip(opts["_id"], opts["label"])).get, placeholder="Choose a person…")
        if pick is not None:
            people, label = recipients(kind, pick)
    elif kind in ("class", "class_parents"):
        cls = c2.selectbox("Class selection *", CLASSES, key="sm_cls")
        people, label = recipients(kind, cls)
    elif kind == "selected":
        opts = accounts.sort_values(["role", "label"])
        keys = [f"{r}|{i}" for r, i in zip(opts["role"].str.lower(), opts["_id"])]
        names = dict(zip(keys, opts["role"].str[0] + " · " + opts["label"]))
        sel = c2.multiselect("Select users *", keys, format_func=names.get, key="sm_sel",
                             placeholder="Search and pick people…")
        people, label = recipients("selected", [(k.split("|")[0], int(k.split("|")[1])) for k in sel])
    else:
        people, label = recipients(kind)
        c2.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    c2.markdown(badge(plural(len(people), "recipient").upper(), "green" if people else "grey"), unsafe_allow_html=True)
    if st.session_state.get("sm_related"):
        st.caption(":material/reply: This is a reply: the person sees their question and your answer together.")
    c3, c4 = st.columns(2)
    cat = c3.selectbox("Message category *", MESSAGE_CATEGORIES, key="sm_cat")
    prio = c4.selectbox("Message priority", PRIORITIES, index=1, key="sm_prio")
    rel = st.session_state.get("sm_related")
    if rel and rel[0] == "help":
        st.session_state.pop("sm_related", None)  # chosen again below while the category fits
    if cat == "Help Request Response" and kind == "student" and people:
        # link the answer to the student's help request, so the student sees question + answer together
        from utils.notifications import help_requests
        open_reqs = {h["id"]: f"{h['title'] or h['category']} · {str(h['created_on'])[:10]}"
                     for h in help_requests("admin") if h["student_id"] == people[0][1]}
        if open_reqs:
            hid = st.selectbox("Answer to which help request? *", list(open_reqs), format_func=open_reqs.get,
                               key="sm_help_pick")
            st.session_state["sm_related"] = ("help", int(hid))
    title = st.text_input("Message subject *", max_chars=120, key="sm_title")
    body = st.text_area("Message content *", max_chars=2000, height=160, key="sm_body", placeholder="Write your message…")
    st.caption("🔒 Never write passwords or survey answers in a message. Only active accounts receive it.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key="sm_cancel"):
        _clear_compose()
        st.rerun()
    used = nonce in st.session_state.get("sm_used", set())
    if b2.button(":material/send: Send message", type="primary", use_container_width=True, key="sm_send",
                 disabled=not people or used) and fill_blanks({"Message subject *": title, "Message content *": body}):
        if used:
            return
        try:
            related = st.session_state.get("sm_related")  # ("inbox", id): the student sees question + reply together
            n = send_messages(people, label, title, body, cat, prio, related=related)
            st.session_state.setdefault("sm_used", set()).add(nonce)
            _clear_compose()
            _done(f"Message sent to {plural(n, 'person')} ({label}).")
        except NotAllowed as problem:
            st.error(str(problem))


def _clear_compose():
    for k in ("sm_title", "sm_body", "sm_pick", "sm_sel", "sm_nonce", "sm_related"):
        st.session_state.pop(k, None)


@st.dialog("Message", width="large")
def view_sent_dialog(m):
    """8 Dec: the same layout as the Help request window: title + status badges, fact cards, the question with
    its status in the corner, then the answers (Edited / Read at the bottom of each box)."""
    _guard()
    gone, n_read, n_sent = bool(m["deleted"]), int(m["read"] or 0), int(m["sent"] or 0)
    state = (badge("✕ DELETED", "grey") if gone else badge("✓ READ", "grey") if n_read and n_read == n_sent else
             badge(f"◐ {n_read}/{n_sent} READ", "blue") if n_read else badge("● NOT READ YET", "blue"))
    edited = m.get("edited_at") and str(m["edited_at"]) not in ("", "nan", "None")
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{state}"
                + (f" &nbsp;{badge('✎ EDITED', 'grey')}" if edited else ""), unsafe_allow_html=True)
    st.markdown(overview_boxes(sender="School Administration", sent_to=m["batch_label"], created_at=m["created_at"],
                               category=m["category"], priority=m["priority"],
                               status="Deleted" if gone else f"Read by {n_read} of {n_sent}",
                               edited_by="School Administration" if edited and not gone else None,
                               edited_at=m.get("edited_at")),
                unsafe_allow_html=True)
    rel_type, rel_id = m.get("related_type"), m.get("related_id")
    q = related_question(rel_type, rel_id) if rel_type in ("help", "inbox") and str(rel_id) not in ("", "nan", "None") \
        else None
    if q:  # an answer: show the question it answers, then all answers to it (oldest first)
        st.markdown("**Student's question**" if q["kind"] == "help" else "**Question**")
        corner = (badge(*HELP_BADGE[q["status"]]) if q["status"] in HELP_BADGE else
                  badge("✕ DELETED", "grey") if q["status"] in ("cancelled", "deleted") else badge("✓ READ", "grey"))
        question_and_answers(q["text"] or "No description provided.", corner, linked_answers(rel_type, int(rel_id)))
    else:  # a normal message: the text with its status in the corner, like the question box
        st.markdown("**Message**")
        foot = " · ".join(x for x in [f"✎ Edited {str(m['edited_at'])[11:16]}" if edited else "",
                                      "✓ Read" if n_read == n_sent and n_sent else
                                      f"{n_read}/{n_sent} read" if n_read else "Not read yet"] if x)
        st.markdown(f"<div class='vm-desc vm-qbox'><span class='vm-corner'>{state}</span>"
                    f"<div style='white-space:pre-wrap'>{html.escape(m['body'])}</div><div class='ft'>{foot}</div>"
                    "</div>", unsafe_allow_html=True)
    if n_sent > 1:  # a class or group: who has read it
        people = pd.DataFrame(batch_recipients(m["batch"]))
        if not people.empty:
            st.markdown("**Recipients**")
            people["Status"] = people["read"].map(lambda r: "Read" if r else "Not read yet")
            st.dataframe(people.rename(columns={"name": "Name", "role": "Role", "read_at": "Read at"})[
                ["Name", "Role", "Status", "Read at"]], hide_index=True, use_container_width=True)
    st.caption("🔒 You can edit or delete a message only until someone has read it.")


@st.dialog("Edit message", width="large")
def edit_sent_dialog(m):
    _guard()
    st.caption(f"To {m['batch_label']} · possible only until someone reads it. Recipients see it marked “Edited”.")
    with st.form(f"me_{m['batch']}"):
        title = st.text_input("Message subject *", value=m["title"], max_chars=120)
        body = st.text_area("Message content *", value=m["body"], max_chars=2000, height=160)
        b1, b2 = st.columns(2)
        cancel = b1.form_submit_button("Cancel", use_container_width=True)
        save = b2.form_submit_button(":material/save: Save changes", type="primary", use_container_width=True)
    if cancel:
        st.rerun()
    if save:
        try:
            edit_message_batch(m["batch"], title, body)
            _done("Message updated.")
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Delete message")
def delete_sent_dialog(m):
    _guard()
    st.markdown(f"Delete **“{html.escape(m['title'])}”**?")
    st.warning(f"Its text disappears for all {plural(int(m['sent']), 'recipient')} ({m['batch_label']}). They see "
               "“This message was deleted by the School Administration.” This cannot be undone.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"md_c_{m['batch']}"):
        st.rerun()
    if b2.button(":material/delete: Delete", type="primary", use_container_width=True, key=f"md_ok_{m['batch']}"):
        try:
            delete_message_batch(m["batch"])
            _done("Message deleted.")
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Message to the School Administration", width="large")
def view_inbox_dialog(m):
    _guard()
    if not m["is_read"]:
        set_inbox_read(m["id"], True)
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge(m['from_role'].upper(), ROLE_BADGE[m['from_role']])}",
                unsafe_allow_html=True)
    answers = linked_answers("inbox", m["id"])
    edited = m.get("edited_at") and str(m["edited_at"]) not in ("", "nan", "None")
    st.markdown(overview_boxes(sender=f"{m['name']} · {m['cls']}" if m["cls"] else m["name"],
                               sent_to="School Administration", received=m["created_at"],
                               status="Answered" if answers else "Read",
                               edited_by=m["name"] if edited else None, edited_at=m.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown(f"**{m['from_role'].title()}'s message**")
    question_and_answers(m["body"], badge("✓ READ", "grey"), answers,
                         empty="No answer yet. Use the ✉ icon in the table to answer.")


@st.dialog("Action plan", width="large")
def view_plan_dialog(m):
    """A teacher's action plan for an AI report. Opening it marks it read: the teacher can no longer change it."""
    _guard()
    if not m["is_read"]:
        mark_plan_read(int(m["plan_id"]))
    edited = m.get("edited_at") and str(m["edited_at"]) not in ("", "nan", "None")
    st.markdown(f"**{html.escape(m['title'])}** &nbsp;{badge('ACTION PLAN', 'purple')} {badge('✓ READ', 'grey')}"
                + (f" &nbsp;{badge('✎ EDITED', 'grey')}" if edited else ""), unsafe_allow_html=True)
    st.markdown(overview_boxes(sender=m["name"], sent_to="School Administration", received=m["created_at"],
                               category="Action plan", status="Read",
                               edited_by=m["name"] if edited else None, edited_at=m.get("edited_at")),
                unsafe_allow_html=True)
    st.markdown("**Teacher's action plan**")
    st.markdown(f"<div class='vm-desc vm-qbox'><span class='vm-corner'>{badge('✓ READ', 'grey')}</span>"
                f"<div style='white-space:pre-wrap'>{html.escape(m['body'])}</div></div>", unsafe_allow_html=True)
    st.caption("Now that you have read it, the teacher can no longer change or delete it.")
    # 13 Dec: the Admin decides whether parents may see it (default: not shared). Teacher names are never shown.
    st.markdown("**Visible to Parent**")
    shared_to = f"Parents of class {m['plan_classes']}" if m.get("plan_classes") else "Parents of the survey's classes"
    opts = ["Not shared (private)", shared_to]
    c1, c2 = st.columns([2.4, 1])
    pick = c1.selectbox("Select recipient", opts, index=1 if int(m.get("visible") or 0) else 0,
                        key=f"plan_vis_{m['plan_id']}", label_visibility="collapsed")
    if c2.button(":material/save: Save", type="primary", use_container_width=True, key=f"plan_vis_s_{m['plan_id']}"):
        try:
            set_plan_visible(int(m["plan_id"]), pick != opts[0])  # Admin only, checked on the server
            _done("The plan is now shared with the parents." if pick != opts[0] else "The plan is private again.")
        except NotAllowed as problem:
            st.error(str(problem))
    st.caption("Parents see only the plan text and the survey, never the teacher's name, and only for their own "
               "child's class.")


def _answer(m):
    """✉ in the Inbox: the message window, already filled in and linked to this question."""
    _clear_compose()
    st.session_state["sm_type"] = {"student": "One student", "parent": "One parent"}.get(m["from_role"], "One teacher")
    st.session_state["sm_pick"] = int(m["from_id"])
    st.session_state["sm_title"] = f"Re: {m['title']}"[:120]
    if m.get("kind") == "plan":  # a plan needs no "one answer" link: a normal message to the teacher
        if not m["is_read"]:
            mark_plan_read(int(m["plan_id"]))
        compose_dialog()
        return
    st.session_state["sm_related"] = ("inbox", int(m["id"]))
    if not m["is_read"]:
        set_inbox_read(m["id"], True)  # answering means it was read
    compose_dialog()


@st.dialog("Delete message")
def delete_inbox_dialog(m):
    _guard()
    st.markdown(f"Delete the message **“{html.escape(m['title'])}”** from {html.escape(m['name'])}?")
    st.warning("It is removed from your inbox. The writer sees it as “Closed by the School Administration”. "
               "This cannot be undone.")
    b1, b2 = st.columns(2)
    if b1.button("Cancel", use_container_width=True, key=f"ibd_c_{m['id']}"):
        st.rerun()
    if b2.button(":material/delete: Delete", type="primary", use_container_width=True, key=f"ibd_ok_{m['id']}"):
        delete_inbox_message(m["id"])
        _done("Message deleted.")


# =====================================================================
#  PANELS
# =====================================================================
def _inbox_panel(mode="inbox"):
    """mode "inbox": today's messages + unread ones. mode "history": every message received (Period + Sort)."""
    cols = ["id", "from_role", "from_id", "title", "body", "created_at", "is_read", "read_at", "deleted", "edited_at",
            "name", "cls", "kind"]
    items = [{**m, "kind": "message"} for m in admin_inbox()]
    # 9 Dec: teachers' action plans for AI reports arrive here too ("ACTION PLAN"); opening one marks it read
    items += [{"id": f"p{p['id']}", "plan_id": p["id"], "visible": int(p["visible_to_parents"] or 0),
               "plan_classes": p["classes"] or "", "from_role": "teacher", "from_id": p["teacher_id"],
               "title": f"Action plan: {p['title']}", "body": p["text"], "created_at": p["created_at"],
               "is_read": p["is_read"], "read_at": p["read_at"], "deleted": 0, "edited_at": p["edited_at"],
               "name": p["teacher"], "cls": "", "kind": "plan"} for p in plans_for_admin()]
    rows = pd.DataFrame(items, columns=cols + ["plan_id", "visible", "plan_classes"]).sort_values("created_at",
                                                                                                    ascending=False)
    unread = int((rows["is_read"] == 0).sum()) if len(rows) else 0
    stat_cards([(len(rows), "Messages received", "navy", "message"), (unread, "Unread", "purple", "bell"),
                (int((rows["from_role"] == "student").sum()) if len(rows) else 0, "From students", "blue", "users"),
                (int((rows["from_role"] != "student").sum()) if len(rows) else 0, "From teachers and parents", "green", "teacher")])
    with st.container(border=True):
        f = st.columns([2, 1, 1, 1.2, 1.2] if mode == "history" else [2, 1, 1])
        q = f[0].text_input("Search", placeholder="Name or subject…", key=f"ib_q_{mode}")
        role = f[1].selectbox("Role", ["All", "Student", "Teacher", "Parent"], key=f"ib_role_{mode}")
        cls = f[2].selectbox("Class", ["All"] + CLASSES, key=f"ib_cls_{mode}")
        if mode == "history":
            period, order = history_filters(f[3], f[4], "ibh")
    if rows.empty:
        st.info("No messages yet. Students and teachers can write to the School Administration in their panel.")
        return
    view = rows[(rows["is_read"] == 0) | is_today(rows["created_at"])] if mode == "inbox" else rows
    if mode == "inbox" and view.empty:
        st.success("No new messages today. Older messages are in Inbox History.")
        return
    if q:
        view = view[(view["name"] + " " + view["title"]).str.contains(q, case=False, regex=False)]
    if role != "All":
        view = view[view["from_role"] == role.lower()]
    if cls != "All":
        view = view[view["cls"] == cls]
    if mode == "history":
        view = apply_history(view, "created_at", period, order)
    page = paginate(view, f"msg_ib_{mode}")
    w = [1.8, 0.9, 0.7, 2.4, 1.2, 0.9, 1.3]
    _head(f"msg_ib_{mode}", w, ["From", "Role", "Class", "Subject", "Received", "Status", "Actions"])
    if page.empty:
        st.info("No messages match these filters.")
    for _, m in page.iterrows():
        m = m.to_dict()
        with st.container(key=f"vm_row_msgib_{m['id']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(m['name'])}</b>", unsafe_allow_html=True)
            plan = m["kind"] == "plan"
            c[1].markdown(badge("ACTION PLAN", "purple") if plan else
                          badge(m["from_role"].upper(), ROLE_BADGE[m["from_role"]]), unsafe_allow_html=True)
            c[2].markdown(badge(m["cls"], "blue") if m["cls"] else "—", unsafe_allow_html=True)
            c[3].markdown(("<b>● </b>" if not m["is_read"] else "") +
                          f"<span style='font-size:.88rem'>{html.escape(m['title'])}</span>", unsafe_allow_html=True)
            c[4].markdown(f"<span style='font-size:.84rem'>{m['created_at'][:16]}</span>", unsafe_allow_html=True)
            done = not plan and is_answered("inbox", m["id"])  # 8 Dec: one question -> one answer
            c[5].markdown((badge("● UNREAD", "blue") if not m["is_read"] else
                           badge("↩ ANSWERED", "grey") if done else badge("✓ READ", "grey"))
                          + (f"<div class='vm-small'>✎ Edited</div>"
                             if m.get("edited_at") and str(m["edited_at"]) not in ("nan", "None", "") else ""),
                          unsafe_allow_html=True)
            a = c[6].columns(3)
            if a[0].button(":material/visibility:", key=f"ib_v_{m['id']}", help="View"):
                (view_plan_dialog if plan else view_inbox_dialog)(m)
            if a[1].button(":material/mail:", key=f"ib_t_{m['id']}", disabled=done,
                           help="Already answered (one answer per message)" if done else
                           "Write to the teacher" if plan else "Answer (only once)"):
                _answer(m)
            if a[2].button(":material/delete:", key=f"ib_d_{m['id']}", disabled=plan,
                           help="Action plans stay in the teacher's history" if plan else "Delete"):
                delete_inbox_dialog(m)


def _history_panel():
    hist = pd.DataFrame(message_history(), columns=["batch", "first_id", "created_at", "title", "body", "category",
                                                    "priority", "batch_label", "sent", "read", "roles", "one_role",
                                                    "one_id", "deleted", "edited_at", "related_type",
                                                    "related_id"])
    hist["deleted"] = hist["deleted"].fillna(0).astype(int)
    hist["edited_at"] = hist["edited_at"].fillna("").astype(str)
    with st.container(border=True):
        h = st.columns([2.2, 1.4, 1.1, 1.1, 1.4], vertical_alignment="bottom")
        q = h[0].text_input("Search messages", placeholder="Subject or recipient…", key="mh_q")
        hc = h[1].selectbox("Category", ["All"] + MESSAGE_CATEGORIES + [AI_REPORT], key="mh_cat")
        period, order = history_filters(h[2], h[3], "mh")
        if h[4].button(":material/add: Create new message", type="primary", use_container_width=True, key="mh_new"):
            _clear_compose()
            compose_dialog()
    if hist.empty:
        st.info("No messages sent yet.")
        return
    if q:
        hist = hist[(hist["title"] + " " + hist["batch_label"]).str.contains(q, case=False, regex=False)]
    if hc != "All":
        hist = hist[hist["category"] == hc]
    hist = apply_history(hist, "created_at", period, order)
    hist["role_txt"] = hist["roles"].map(lambda r: ", ".join(sorted({x.title() for x in str(r).split(",")})))
    export_buttons(pd.DataFrame({"Recipient": hist["batch_label"], "Role": hist["role_txt"], "Subject": hist["title"],
                                 "Category": hist["category"], "Date sent": hist["created_at"].str[:16],
                                 "Delivered": hist["sent"], "Read": hist["read"]}), "Message history", "msg_mh")
    page = paginate(hist, "msg_mh")
    w = [1.9, 0.95, 2.0, 1.45, 1.1, 1.2, 1.3]
    _head("msg_mh", w, ["Recipient", "Role", "Subject", "Category", "Date sent", "Delivery", "Actions"])
    if page.empty:
        st.info("No messages match these filters.")
    for _, m in page.iterrows():
        m = m.to_dict()
        with st.container(key=f"vm_row_msgmh_{m['batch']}"):
            c = st.columns(w, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(m['batch_label'])}</b>", unsafe_allow_html=True)
            c[1].markdown(" ".join(badge(r.upper(), ROLE_BADGE.get(r.lower(), "grey")) for r in m["role_txt"].split(", ")),
                          unsafe_allow_html=True)
            c[2].markdown(f"<span style='font-size:.88rem'>{html.escape(m['title'])}</span>", unsafe_allow_html=True)
            c[3].markdown(f"<span style='font-size:.82rem'>{html.escape(m['category'])}</span>", unsafe_allow_html=True)
            c[4].markdown(f"<span style='font-size:.84rem'>{m['created_at'][:16]}</span>", unsafe_allow_html=True)
            gone = bool(m["deleted"])
            seen = int(m["read"] or 0) > 0  # 8 Dec: once someone has read it, it cannot be changed or deleted
            why = ("Deleted" if gone else f"Locked: already read by {int(m['read'])}" if seen else None)
            c[5].markdown(badge("✕ DELETED", "grey") if gone else
                          f"<span class='vm-small'>{int(m['read'] or 0)}/{m['sent']} read</span>"
                          + (f"<div class='vm-small'>✎ Edited</div>" if m["edited_at"] else ""),
                          unsafe_allow_html=True)
            a = c[6].columns(3)
            if a[0].button(":material/visibility:", key=f"mh_v_{m['batch']}", help="View"):
                view_sent_dialog(m)
            if a[1].button(":material/edit:", key=f"mh_e_{m['batch']}", disabled=gone or seen,
                           help=why or "Edit (possible until someone reads it)"):
                edit_sent_dialog(m)
            if a[2].button(":material/delete:", key=f"mh_d_{m['batch']}", disabled=gone or seen,
                           help=why or "Delete (possible until someone reads it)"):
                delete_sent_dialog(m)


def unread_inbox():
    try:
        return sum(1 for m in admin_inbox() if not m["is_read"]) + sum(1 for p in plans_for_admin() if not p["is_read"])
    except NotAllowed:
        return 0


def messages_section():
    _guard()
    st.markdown(CSS, unsafe_allow_html=True)
    page_title("Messages", "💬")
    st.caption("Messages from students and teachers, and the messages you sent. Never write passwords or survey "
               "answers in a message.")
    if st.session_state.get("msg_flash"):
        text = st.session_state.pop("msg_flash")
        st.toast(text, icon=":material/check_circle:")
        st.success(text)
    n = unread_inbox()
    names = {"inbox": f":material/inbox: Inbox{f' ({n})' if n else ''}",
             "inbox_history": ":material/history: Inbox History", "history": ":material/send: Sent Messages"}
    if st.session_state.get("msg_tab") not in names:
        st.session_state["msg_tab"] = "inbox"
    with st.container(key="nc_tab"):
        tab = st.segmented_control("Messages", list(names), format_func=names.get, key="msg_tab",
                                   label_visibility="collapsed")
    st.write("")
    if st.session_state.pop("msg_open_compose", False):  # "Answer" in an inbox message
        st.session_state.pop("sm_nonce", None)
        compose_dialog()
    if tab == "history":
        _history_panel()
    else:
        _inbox_panel("history" if tab == "inbox_history" else "inbox")
