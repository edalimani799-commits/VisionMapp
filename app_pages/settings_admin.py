"""
VisionMap AI – Admin: Settings and My Account.

Settings  = school information + every user account (students, teachers, parents) in one place:
            usernames, passwords (reset, never shown in a table), edit, delete, export, Danger zone.
My Account = the Admin's own profile and a secure password change (only a hash is stored).

Only a logged-in Admin can open these pages (checked on the server on every run).
"""
import html

import pandas as pd
import streamlit as st

from utils.config import CLASSES, STUDENTS_FILE, STUDENT_COLS, TEACHERS_FILE, TEACHER_COLS
from utils.exports import export_buttons, paginate
from utils.storage import (
    ACADEMIC_YEARS, SCHOOL_OPTIONS, NotAllowed, admin_profile, all_accounts, change_admin_password,
    load_data, load_demo_data, load_parents, reset_parent_password, reset_password, save_admin_profile,
    save_school_info, school_info, update_account, use_generic_demo_names,
)
from utils.styles import BLUE, GREEN, NAVY, PINK, PURPLE, RED, _html, badge, page_title, plural, svg_icon

ROLE_COLOURS = {"Student": ("blue", BLUE), "Teacher": ("purple", PURPLE), "Parent": ("pink", PINK)}
TABLE = {"Student": "students", "Teacher": "teachers", "Parent": "parents"}
GENDERS = ["Female", "Male", "Other"]

CSS = _html(f"""
<style>
.vm-pill.pink {{ background:#FCE4F1; color:#B0236B; }}
.vm-set-card {{ background:#fff; border-radius:16px; padding:16px 20px; box-shadow:0 2px 12px rgba(15,37,87,.07);
  margin-bottom:12px; }}
.vm-set-h {{ display:flex; align-items:center; gap:10px; font-weight:800; font-size:1.02rem; color:{NAVY};
  margin-bottom:6px; }}
.vm-set-h span {{ width:32px; height:32px; border-radius:10px; display:inline-flex; align-items:center;
  justify-content:center; background:linear-gradient(135deg,{PURPLE},{BLUE}); }}
.vm-kv {{ display:grid; grid-template-columns:repeat(2,1fr); gap:10px; }}
.vm-kv div {{ border:1px solid #E3E7EF; border-radius:12px; padding:10px 12px; background:#FAFBFD; }}
.vm-kv span {{ display:block; font-size:.7rem; color:#6B7489; text-transform:uppercase; letter-spacing:.5px;
  font-weight:700; }}
.vm-kv b {{ font-size:.92rem; color:#172033; word-break:break-word; }}
.vm-user {{ font-family:ui-monospace,Menlo,monospace; font-size:.82rem; background:#EEF1F7; border-radius:8px;
  padding:2px 8px; color:{NAVY}; }}
.vm-uo-cell {{ display:flex; align-items:center; gap:10px; min-width:0; }}
.vm-uo-cell b {{ white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
.vm-uo-av {{ min-width:32px; width:32px; height:32px; border-radius:50%; color:#fff; font-weight:800; font-size:.72rem;
  display:inline-flex; align-items:center; justify-content:center; }}
.vm-dots {{ letter-spacing:2px; color:#6B7489; font-weight:800; }}
[class*="st-key-vm_danger"] {{ background:#FFF5F5; border:2px solid #F5C2C2; border-radius:16px; padding:16px 20px;
  margin-top:18px; }}
.vm-danger-h {{ display:flex; align-items:center; gap:10px; font-weight:800; color:{RED}; font-size:1.05rem; }}
.vm-profile-card {{ display:flex; align-items:center; gap:14px; margin-bottom:10px; }}
.vm-profile-card .av {{ width:58px; height:58px; border-radius:16px; background:{NAVY}; color:#fff; font-weight:800;
  font-size:1.2rem; display:flex; align-items:center; justify-content:center; }}
.vm-profile-card h3 {{ margin:0; padding:0; font-size:1.15rem; }}
</style>
""")


def _guard():
    if not st.session_state.get("host_ok"):
        st.error("Only the Admin can open this page.")
        st.stop()


def _h(icon, text):
    return f"<div class='vm-set-h'><span>{svg_icon(icon, 18, '#fff')}</span>{html.escape(text)}</div>"


def _msg():
    if st.session_state.get("people_msg"):
        kind, text = st.session_state.pop("people_msg")
        (st.success if kind == "ok" else st.error)(text)


def _host():
    from app_pages import host  # imported here: host.py also imports this file
    return host


# =====================================================================
#  WINDOWS: edit account, change password, danger zone
# =====================================================================
@st.dialog("Edit account", width="large")
def edit_account_dialog(role, row):
    _guard()
    table = TABLE[role]
    st.markdown(f"**{html.escape(row['first_name'] + ' ' + row['last_name'])}** &nbsp;"
                f"{badge(role.upper(), ROLE_COLOURS[role][0])}", unsafe_allow_html=True)
    with st.form(f"acc_form_{table}_{row['_id']}"):
        a, b = st.columns(2)
        first = a.text_input("First name *", value=row["first_name"], max_chars=40)
        last = b.text_input("Last name *", value=row["last_name"], max_chars=40)
        user = a.text_input("Username", value=row.get("username", ""), max_chars=30,
                            help="3-30 characters: small letters, numbers, dot, dash or underscore.")
        email = b.text_input("Email", value=row.get("email", ""), max_chars=120)
        cls = None
        if role == "Student":
            options = CLASSES
            cls = a.selectbox("Class", options, index=options.index(row["class"]) if row.get("class") in options else 0)
        active = b.toggle("Active account", value=row.get("active", "yes") not in ("no", 0, "0"))
        c1, c2 = st.columns(2)
        cancel = c1.form_submit_button("Cancel", use_container_width=True)
        save = c2.form_submit_button(":material/save: Save changes", type="primary", use_container_width=True)
    if cancel:
        st.rerun()
    if save:
        try:
            update_account(table, row["_id"], first, last, user, email, active, cls)
            st.session_state["people_msg"] = ("ok", f"{first} {last} was updated.")
            st.rerun()
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Change password")
def change_password_dialog(role, row):
    _guard()
    key = f"newpw_{TABLE[role]}_{row['_id']}"
    name = html.escape(f"{row['first_name']} {row['last_name']}")
    if st.session_state.get(key):
        user, password = st.session_state[key]
        st.success(f"New password for **{name}** is ready. Give it to the person; it is shown only here.")
        st.markdown(f"**Username:** <span class='vm-user'>{html.escape(user)}</span>", unsafe_allow_html=True)
        st.code(password, language=None)
        st.caption("The old password stopped working. The new one is also kept in the encrypted password safe.")
        if st.button("Done", type="primary", use_container_width=True):
            st.session_state.pop(key, None)
            st.rerun()
        return
    st.markdown(f"**Are you sure you want to change the password of {name}?**")
    st.caption("A new random password is created. The old password stops working at once and open logins end.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True):
        st.rerun()
    if c2.button("Change", type="primary", use_container_width=True):
        try:
            if role == "Parent":
                user, password = reset_parent_password(row["_id"])
            else:
                password = reset_password(TABLE[role], row["_id"])
                user = row.get("username") or ""
            st.session_state[key] = (user or "(created at next login list)", password)
            st.rerun(scope="fragment")
        except NotAllowed as problem:
            st.error(str(problem))


@st.dialog("Reset demo data")
def reset_demo_dialog():
    _guard()
    st.markdown("**Are you sure you want to reset the demo data?**")
    st.error("All teachers and students are replaced with the demo teachers and students. All their usernames and "
             "passwords are deleted. Only use this with sample data, never with real school records.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True):
        st.rerun()
    if c2.button("Reset", type="primary", use_container_width=True):
        load_demo_data()
        st.session_state["people_msg"] = ("ok", "Demo data was reset. Create new logins in Settings → Students "
                                                "and Settings → Teachers.")
        st.rerun()


@st.dialog("Build the competition demo", width="large")
def build_demo_dialog():
    _guard()
    result = st.session_state.get("demo_result")
    if result:
        c = result["counts"]
        st.success(f"The demo school is ready: {c['teachers']} teachers, {c['students']} students, {c['parents']} parents, "
                   f"{c['surveys']} surveys and {c['responses']} anonymous answers.")
        for line in result["ai"]:
            st.markdown(f"- {line}")
        st.warning("🔑 Download the login list now: the passwords are shown only here. They are also kept in the "
                   "encrypted password safe (Settings → Students / Teachers / Parents → Show usernames & passwords).")
        st.download_button(":material/download: Download demo logins (CSV)",
                           result["logins"].to_csv(index=False).encode("utf-8-sig"),
                           file_name="visionmap_demo_logins.csv", mime="text/csv", type="primary",
                           use_container_width=True)
        st.caption(f"A backup of the old data was saved in {result['backup']} (on this computer only).")
        if st.button("Done", use_container_width=True, key="demo_done"):
            st.session_state.pop("demo_result", None)
            st.rerun()
        return
    st.markdown("**Are you sure you want to replace ALL school data with the competition demo?**")
    st.markdown("The system builds a complete demo school with today's dates:\n"
                "- 4 teachers, 8 classes with 15–20 students each, 10 parents (all named “… Demo”)\n"
                "- 6 weeks of closed weekly surveys with realistic anonymous answers "
                "(Mathematics improves, Turkish needs attention)\n"
                "- active surveys open until next week, one draft and one archived survey\n"
                "- help requests, password requests and messages in the Notification Center\n"
                "- real AI analyses for the last week (if the AI is on); the Mathematics report is sent to its teacher")
    st.error("Deleted: all current students, teachers, parents, surveys, answers, requests and messages. "
             "Kept: your Admin password and profile, the school information and the question bank. "
             "One backup of the current data is saved first (data/backups).")
    typed = st.text_input("Type DEMO to confirm", key="demo_confirm")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True, key="demo_cancel"):
        st.rerun()
    if c2.button(":material/rocket_launch: Build demo", type="primary", use_container_width=True,
                 disabled=typed.strip().upper() != "DEMO", key="demo_go"):
        from app_pages.surveys_admin import run_ai
        from utils.ai import ai_ready
        from utils.database import get_conn
        from utils.demo_builder import build_competition_demo, demo_action_plan
        from utils.notifications import mark_message_read, send_teacher_report
        with st.spinner("Building the demo school…"):
            result = build_competition_demo()
        lines = []
        if ai_ready():
            conn = get_conn()
            rows = {r["id"]: dict(r) for r in conn.execute(
                "SELECT s.id AS survey_id, s.id, s.title, COALESCE(s.topic, '') AS topic, sb.name AS subject "
                "FROM surveys s JOIN subjects sb ON sb.id = s.subject_id")}
            conn.close()
            for sid in result["ai_surveys"]:
                with st.spinner(f"The AI is analysing “{rows[sid]['title']}”…"):
                    ok, text = run_ai(rows[sid])
                lines.append(("✅ " if ok else "⚠️ ") + f"{rows[sid]['title']}: " +
                             ("AI analysis created." if ok else text.replace(":material/auto_awesome: ", "")))
            math = result["ai_surveys"][0]
            try:
                send_teacher_report(math)
                conn = get_conn()
                msg = conn.execute("SELECT id, to_id FROM messages WHERE category = 'AI Report' ORDER BY id DESC "
                                   "LIMIT 1").fetchone()
                conn.close()
                mark_message_read(msg["id"], "teacher", msg["to_id"])
                demo_action_plan(math)
                lines.append("✅ The Mathematics report was sent to Teacher 2 Demo, who read it and wrote an action plan.")
            except Exception as problem:  # the demo still works without this step
                lines.append(f"⚠️ The Mathematics report was not sent: {problem}")
        else:
            lines.append("⚠️ The AI is off or not set up: no AI analyses were made. Create them later with ✨ in "
                         "Notifications → Teacher Reports.")
        result["ai"] = lines
        st.session_state["demo_result"] = result
        for k in [k for k in st.session_state if k.startswith(("st_", "uo_", "pw_", "hr_", "sa_", "tr_", "nc_"))]:
            st.session_state.pop(k, None)  # old filters may point to deleted people or surveys
        st.rerun(scope="fragment")


@st.dialog("Use generic demo names")
def demo_names_dialog():
    _guard()
    st.markdown("**Are you sure you want to rename every account?**")
    st.warning("Every student, teacher and parent gets a generic name (Student 1 Demo …), username (student1 …) "
               "and demo email (student1@example.com). Passwords and survey answers do not change.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True):
        st.rerun()
    if c2.button("Rename", type="primary", use_container_width=True):
        n = use_generic_demo_names()
        st.session_state["people_msg"] = ("ok", f"{plural(n, 'account')} renamed.")
        st.rerun()


# =====================================================================
#  ACCOUNT TABLES (one design for students, teachers and parents)
# =====================================================================
def _login_cells(row, has_password):
    user = (f"<span class='vm-user'>{html.escape(row['username'])}</span>" if row["username"]
            else "<span class='vm-small'>No login yet</span>")
    pw = (f"<span class='vm-dots'>••••••••</span> {badge('SET', 'green')}" if has_password
          else badge("NOT CREATED", "grey"))
    return user, pw


def _account_table(role, people, extra_label, extra_col, has_pw, key):
    """Filters, export (Print / CSV / PDF) and the table with Overview, Edit, Change password, Delete."""
    H = _host()
    table = TABLE[role]
    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([2.4, 1.6, 1.3, 0.9])
        search = f1.text_input("Search", placeholder="Name, username or email…", key=f"st_{key}_q")
        groups = sorted(g for g in people[extra_col].unique() if g) if len(people) else []
        group = f2.selectbox(extra_label, ["All"] + groups, key=f"st_{key}_g")
        status = f3.selectbox("Status", ["All", "Active", "Inactive"], key=f"st_{key}_s")
        f4.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
        if f4.button(":material/close: Clear", use_container_width=True, key=f"st_{key}_c"):
            for k in (f"st_{key}_q", f"st_{key}_g", f"st_{key}_s"):
                st.session_state.pop(k, None)
            st.rerun()
    view = people.copy()
    if search and len(view):
        view = view[(view["first_name"] + " " + view["last_name"] + " " + view["username"] + " " + view["email"])
                    .str.contains(search, case=False, regex=False)]
    if group != "All":
        view = view[view[extra_col] == group]
    if status != "All":
        view = view[(view["active"] != "no") == (status == "Active")]

    export = pd.DataFrame({
        "First name": view["first_name"], "Last name": view["last_name"], "Username": view["username"],
        "Email": view["email"], extra_label: view[extra_col],
        "Login": [("Password set" if has_pw.get(str(i)) else "No password yet") for i in view["_id"]],
        "Status": view["active"].map(lambda a: "Inactive" if a == "no" else "Active")})
    export = H.password_bar(table, export, view["_id"])
    export_buttons(export, f"{role} accounts", f"set_{key}")
    page = paginate(view, f"set_{key}")

    widths = [1.25, 1.25, 1.45, 1.7, 1.45, 1.05, 0.9, 1.9]
    with st.container(key=f"vm_thead_set_{key}"):
        for col, head in zip(st.columns(widths), ["First name", "Last name", "Username", "Email", "Password",
                                                   extra_label, "Status", "Actions"]):
            col.markdown(f"**{head.upper()}**")
    if page.empty:
        st.info("No accounts match these filters.")
    for _, r in page.iterrows():
        pid = r["_id"]
        user, pw = _login_cells(r, has_pw.get(str(pid)))
        with st.container(key=f"vm_row_set_{key}_{pid}"):
            c = st.columns(widths, vertical_alignment="center")
            c[0].markdown(f"<b>{html.escape(r['first_name'])}</b>", unsafe_allow_html=True)
            c[1].markdown(f"<b>{html.escape(r['last_name'])}</b>", unsafe_allow_html=True)
            c[2].markdown(user, unsafe_allow_html=True)
            c[3].markdown(f"<span style='font-size:.84rem'>{html.escape(r['email'] or '—')}</span>",
                          unsafe_allow_html=True)
            c[4].markdown(pw, unsafe_allow_html=True)
            c[5].markdown(badge((r[extra_col] or "—").upper(), "blue"), unsafe_allow_html=True)
            c[6].markdown(badge("ACTIVE", "green") if r["active"] != "no" else badge("INACTIVE", "grey"),
                          unsafe_allow_html=True)
            a1, a2, a3, a4 = c[7].columns(4)
            if a1.button(":material/visibility:", key=f"so_{key}_{pid}", help="Overview"):
                {"Student": H.student_view_dialog, "Teacher": H.view_teacher_dialog,
                 "Parent": H.view_parent_dialog}[role](r, login=True)
            if a2.button(":material/edit:", key=f"se_{key}_{pid}", help="Edit"):
                edit_account_dialog(role, r)
            if a3.button(":material/key:", key=f"sp_{key}_{pid}", help="Change password"):
                change_password_dialog(role, r)
            if a4.button(":material/delete:", key=f"sd_{key}_{pid}", help="Delete"):
                {"Student": H.student_delete_dialog, "Teacher": H.delete_teacher_dialog,
                 "Parent": H.delete_parent_dialog}[role](r)
    st.caption("Passwords are never shown in this table. Use the key button to create a new password, or "
               "“Show usernames & passwords” above (Admin password needed, logged) for the exports.")


def _people():
    students = load_data(STUDENTS_FILE, STUDENT_COLS)
    teachers = load_data(TEACHERS_FILE, TEACHER_COLS)
    parents = load_parents()
    if "email" not in parents:
        parents["email"] = ""
    accounts = all_accounts()
    has_pw = {r: {str(i): bool(h) for i, h in zip(g["_id"], g["has_password"])}
              for r, g in accounts.groupby("role")} if len(accounts) else {}
    return students, teachers, parents, accounts, has_pw


# =====================================================================
#  SETTINGS PAGE
# =====================================================================
def _school_tab():
    info = school_info()
    editing = st.session_state.get("school_edit", False)
    a, b = st.columns([1.4, 1], gap="large")
    with a.container(border=True):
        st.markdown(_h("school", "School Information"), unsafe_allow_html=True)
        if not editing:
            year = info["academic_year"].replace("/", "–")
            st.markdown("<div class='vm-kv'>" + "".join(
                f"<div><span>{k}</span><b>{html.escape(v or '—')}</b></div>" for k, v in [
                    ("School name", info["school_name"]), ("School email", info["school_email"]),
                    ("School website", info["school_website"]), ("Academic year", year)]) + "</div>",
                unsafe_allow_html=True)
            st.write("")
            if st.button(":material/edit: Edit", type="primary", key="school_edit_btn"):
                st.session_state["school_edit"] = True
                st.rerun()
        else:
            with st.form("school_form"):
                name = st.selectbox("School name *", SCHOOL_OPTIONS,
                                    index=SCHOOL_OPTIONS.index(info["school_name"])
                                    if info["school_name"] in SCHOOL_OPTIONS else 0)
                c1, c2 = st.columns(2)
                email = c1.text_input("School email *", value=info["school_email"], max_chars=120)
                website = c2.text_input("School website", value=info["school_website"], max_chars=200,
                                        placeholder="www.ykc.edu.mk")
                year = st.selectbox("Academic year *", ACADEMIC_YEARS,
                                    index=ACADEMIC_YEARS.index(info["academic_year"])
                                    if info["academic_year"] in ACADEMIC_YEARS else 0,
                                    format_func=lambda y: y.replace("/", "–"))
                s1, s2 = st.columns(2)
                cancel = s1.form_submit_button("Cancel", use_container_width=True)
                save = s2.form_submit_button(":material/save: Save Changes", type="primary", use_container_width=True)
            if cancel:
                st.session_state["school_edit"] = False
                st.rerun()
            if save:
                try:
                    save_school_info(name, email, website, year)
                    st.session_state["school_edit"] = False
                    st.session_state["people_msg"] = ("ok", "School information saved.")
                    st.rerun()
                except NotAllowed as problem:
                    st.error(str(problem))
    with b.container(border=True):
        st.markdown(_h("shield", "Privacy rules"), unsafe_allow_html=True)
        st.markdown("- Answers are stored **without names**.\n- Results are hidden below **5 responses**.\n"
                    "- Teachers and parents never see single answers.\n- Opening single answers is **logged**.\n"
                    "- Passwords are stored only as secure hashes.")


def _overview_tab(students, teachers, parents, accounts, has_pw):
    H = _host()
    if accounts.empty:
        st.info("No user accounts yet.")
        return
    counts = accounts["role"].value_counts().to_dict()
    st.markdown(" ".join(badge(f"{plural(counts.get(r, 0), r.lower())}", ROLE_COLOURS[r][0])
                         for r in ("Student", "Teacher", "Parent")), unsafe_allow_html=True)
    with st.container(border=True):
        f1, f2, f3 = st.columns([2.4, 1.4, 1.3])
        search = f1.text_input("Search", placeholder="Name or username…", key="uo_q")
        role = f2.selectbox("Role", ["All roles", "Student", "Teacher", "Parent"], key="uo_r")
        status = f3.selectbox("Status", ["All", "Active", "Inactive"], key="uo_s")
    view = accounts.copy()
    view["_id"] = view["_id"].astype(str)  # the other tables keep ids as text
    view["full"] = view["first_name"] + " " + view["last_name"]
    if search:
        view = view[(view["full"] + " " + view["username"]).str.contains(search, case=False, regex=False)]
    if role != "All roles":
        view = view[view["role"] == role]
    if status != "All":
        view = view[(view["active"] == 1) == (status == "Active")]
    view = view.sort_values(["role", "last_name", "first_name"])
    export = pd.DataFrame({"Full name": view["full"], "Username": view["username"], "Role": view["role"],
                           "Class / subject / relation": view["detail"],
                           "Login": view["has_password"].map(lambda h: "Password set" if h else "No password yet"),
                           "Status": view["active"].map(lambda a: "Active" if a == 1 else "Inactive")})
    export_buttons(export, "All users", "set_all")
    page = paginate(view, "set_all")
    rows = {"Student": students.set_index("_id"), "Teacher": teachers.set_index("_id"),
            "Parent": parents.set_index("_id")}
    widths = [2.2, 1.5, 1.0, 1.4, 1.2, 0.9, 1.5]
    with st.container(key="vm_thead_set_all"):
        for col, head in zip(st.columns(widths), ["Full name", "Username", "Role", "Class / Subject", "Login",
                                                   "Status", "Manage"]):
            col.markdown(f"**{head.upper()}**")
    for _, u in page.iterrows():
        colour = ROLE_COLOURS[u["role"]]
        with st.container(key=f"vm_row_set_all_{u['role']}_{u['_id']}"):
            c = st.columns(widths, vertical_alignment="center")
            initials = html.escape((u["first_name"][:1] + u["last_name"][:1]).upper() or "?")
            c[0].markdown(f"<div class='vm-uo-cell'><span class='vm-uo-av' style='background:{colour[1]}'>{initials}"
                          f"</span><b>{html.escape(u['full'])}</b></div>", unsafe_allow_html=True)
            c[1].markdown(f"<span class='vm-user'>{html.escape(u['username'])}</span>" if u["username"]
                          else "<span class='vm-small'>No login yet</span>", unsafe_allow_html=True)
            c[2].markdown(badge(u["role"].upper(), colour[0]), unsafe_allow_html=True)
            c[3].markdown(f"<span>{html.escape(u['detail'] or '—')}</span>", unsafe_allow_html=True)
            c[4].markdown(badge("PASSWORD SET", "green") if u["has_password"] else badge("NO PASSWORD", "grey"),
                          unsafe_allow_html=True)
            c[5].markdown(badge("ACTIVE", "green") if u["active"] == 1 else badge("INACTIVE", "grey"),
                          unsafe_allow_html=True)
            full = rows[u["role"]].loc[u["_id"]].to_dict() if u["_id"] in rows[u["role"]].index else None
            if full is None:
                continue
            full["_id"] = u["_id"]
            full = pd.Series(full)
            a1, a2, a3 = c[6].columns(3)
            if a1.button(":material/visibility:", key=f"uo_v_{u['role']}_{u['_id']}", help="Profile"):
                {"Student": H.student_view_dialog, "Teacher": H.view_teacher_dialog,
                 "Parent": H.view_parent_dialog}[u["role"]](full, login=True)
            if a2.button(":material/edit:", key=f"uo_e_{u['role']}_{u['_id']}", help="Edit"):
                edit_account_dialog(u["role"], full)
            if a3.button(":material/key:", key=f"uo_p_{u['role']}_{u['_id']}", help="Change password"):
                change_password_dialog(u["role"], full)


def settings_section():
    _guard()
    H = _host()
    st.markdown(CSS, unsafe_allow_html=True)
    page_title("Settings", "⚙️")
    st.caption("Central administration: school information and every user account. Only the Admin can open it.")
    _msg()
    students, teachers, parents, accounts, has_pw = _people()
    tabs = st.tabs([":material/apartment: School", ":material/school: Students", ":material/person: Teachers",
                    ":material/family_restroom: Parents", ":material/groups: All users"])
    with tabs[0]:
        _school_tab()
    with tabs[1]:
        _account_table("Student", students, "Class", "class", has_pw.get("Student", {}), "stu")
        with st.expander(":material/key: Create or reset student logins"):
            H.login_tools(students, STUDENTS_FILE, STUDENT_COLS, "students", "students")
    with tabs[2]:
        _account_table("Teacher", teachers, "Subject", "subject", has_pw.get("Teacher", {}), "tea")
        with st.expander(":material/key: Create or reset teacher logins"):
            H.login_tools(teachers, TEACHERS_FILE, TEACHER_COLS, "teachers", "teachers")
    with tabs[3]:
        _account_table("Parent", parents, "Relation", "relation", has_pw.get("Parent", {}), "par")
        with st.expander(":material/key: Create or reset parent logins"):
            H.parent_login_tools(parents)
    with tabs[4]:
        _overview_tab(students, teachers, parents, accounts, has_pw)

    with st.container(key="vm_danger"):
        st.markdown(f"<div class='vm-danger-h'>{svg_icon('alert', 20, RED)} Danger zone</div>"
                    "<div class='vm-small' style='margin:2px 0 10px 0'>These actions change many records at once. "
                    "Each one asks for confirmation first. Use them only with demo data.</div>",
                    unsafe_allow_html=True)
        st.markdown("**🏆 Build the competition demo**  \nCreates a complete demo school with today's dates: teachers, "
                    "classes, students, parents, 6 weeks of surveys with anonymous answers, requests, messages and AI "
                    "reports. Best before showing VisionMap AI to the jury.")
        if st.button(":material/rocket_launch: Build competition demo…", key="dz_demo", type="primary"):
            build_demo_dialog()
        st.divider()
        d1, d2 = st.columns(2)
        with d1:
            st.markdown("**Reset demo data**  \nReplaces all teachers and students with the demo set. "
                        "All their logins are deleted.")
            if st.button(":material/restart_alt: Reset demo data…", key="dz_reset", use_container_width=True):
                reset_demo_dialog()
        with d2:
            st.markdown("**Use generic demo names**  \nRenames every account to Student 1 Demo, Teacher 1 Demo … "
                        "Passwords stay the same.")
            if st.button(":material/badge: Rename to demo names…", key="dz_names", use_container_width=True):
                demo_names_dialog()


# =====================================================================
#  MY ACCOUNT
# =====================================================================
@st.dialog("Change password")
def confirm_admin_password_dialog():
    _guard()
    st.markdown("**Are you sure you want to change your password?**")
    st.caption("You will use the new password the next time you log in and to open the password safe.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", use_container_width=True):
        st.rerun()
    if c2.button("Change", type="primary", use_container_width=True):
        try:
            change_admin_password(st.session_state.get("ma_cur", ""), st.session_state.get("ma_new", ""),
                                  st.session_state.get("ma_conf", ""))
            st.session_state["ma_clear"] = True
            st.session_state["people_msg"] = ("ok", "Your password was changed.")
        except NotAllowed as problem:
            st.session_state["people_msg"] = ("error", str(problem))
        st.rerun()


def my_account_section():
    _guard()
    st.markdown(CSS, unsafe_allow_html=True)
    page_title("My Account", "👤")
    _msg()
    if st.session_state.pop("ma_clear", False):
        for k in ("ma_cur", "ma_new", "ma_conf"):
            st.session_state.pop(k, None)
    me = admin_profile()
    left, right = st.columns([1.3, 1], gap="large")
    with left.container(border=True):
        initials = html.escape((me["first_name"][:1] + me["last_name"][:1]).upper() or "A")
        st.markdown(f"<div class='vm-profile-card'><div class='av'>{initials}</div><div>"
                    f"<h3>{html.escape(me['full_name'])} &nbsp;{badge('ADMIN', 'purple')}</h3>"
                    f"<div class='vm-small'>{html.escape(me['email'] or 'No email yet')}</div></div></div>",
                    unsafe_allow_html=True)
        with st.form("my_profile"):
            full = st.text_input("Full name", value=me["full_name"], max_chars=80)
            a, b = st.columns(2)
            first = a.text_input("First name *", value=me["first_name"], max_chars=40)
            last = b.text_input("Last name *", value=me["last_name"], max_chars=40)
            email = a.text_input("Gmail address", value=me["email"], max_chars=120, placeholder="name@gmail.com")
            gender = b.selectbox("Gender", ["—"] + GENDERS,
                                 index=(["—"] + GENDERS).index(me["gender"]) if me["gender"] in GENDERS else 0)
            save = st.form_submit_button(":material/save: Save Profile", type="primary", use_container_width=True)
        if save:
            try:
                save_admin_profile(full, first, last, email, "" if gender == "—" else gender)
                st.session_state["people_msg"] = ("ok", "Your profile was saved.")
                st.rerun()
            except NotAllowed as problem:
                st.error(str(problem))
    with right.container(border=True):
        st.markdown(_h("key", "Change Password"), unsafe_allow_html=True)
        st.text_input("Current password", type="password", key="ma_cur")
        st.text_input("New password", type="password", key="ma_new", help="At least 8 characters.")
        st.text_input("Confirm new password", type="password", key="ma_conf")
        new, conf = st.session_state.get("ma_new", ""), st.session_state.get("ma_conf", "")
        problems = []
        if new and len(new) < 8:
            problems.append("The new password must have at least 8 characters.")
        if conf and new != conf:
            problems.append("The new password and the confirmation do not match.")
        for p in problems:
            st.markdown(f"<div style='color:{RED};font-size:.82rem;font-weight:600'>⚠ {p}</div>",
                        unsafe_allow_html=True)
        ready = bool(st.session_state.get("ma_cur")) and new and conf and not problems
        if st.button(":material/key: Change Password", type="primary", use_container_width=True, disabled=not ready):
            confirm_admin_password_dialog()
        st.caption("Only a secure hash of the new password is saved. Every change is written to the Access Logs.")
