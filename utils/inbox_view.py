"""
VisionMap AI – the same Inbox | History logic for every section (8 Dec), in the Admin AND the Student panel.

Inbox   = what came in today + what still waits for you.
History = everything, with a Period filter (Today / This week / This month / All time) and Sort by (Newest / Oldest).
"""
from datetime import date, timedelta

import streamlit as st

PERIODS = ["Today", "This week", "This month", "All time"]
ORDERS = ["Newest first", "Oldest first"]


def is_today(dates):
    return dates.astype(str).str[:10] == date.today().isoformat()


def inbox_or_history(key, n_inbox, n_all, inbox_label="Inbox", history_label="History", extra=None):
    """Inbox = what came in today + what still waits for you. History = everything, with Period and Sort."""
    names = {"inbox": f":material/inbox: {inbox_label} ({n_inbox})",
             "history": f":material/history: {history_label} ({n_all})"}
    if extra:  # a third view, e.g. ("sent", ":material/send: Sent Messages (2)")
        names[extra[0]] = extra[1]
    if st.session_state.get(f"{key}_view") not in names:
        st.session_state[f"{key}_view"] = "inbox"
    with st.container(key=f"vm_ihsw_{key}"):
        view = st.segmented_control("Show", list(names), format_func=names.get, key=f"{key}_view",
                                    label_visibility="collapsed")
    return view or "inbox"


def history_filters(c1, c2, key):
    return (c1.selectbox("Period", PERIODS, index=3, key=f"{key}_period"),
            c2.selectbox("Sort by", ORDERS, key=f"{key}_order"))


def apply_history(view, col, period, order):
    """Keeps the rows of the chosen period (by the date in `col`) and sorts them by that date."""
    start = {"Today": date.today(), "This week": date.today() - timedelta(days=date.today().weekday()),
             "This month": date.today().replace(day=1)}.get(period)
    if start is not None and len(view):
        view = view[view[col].astype(str).str[:10] >= start.isoformat()]
    return view.sort_values(col, ascending=order == "Oldest first", key=lambda x: x.astype(str))


def _start(period):
    t = date.today()
    return {"Today": t, "This week": t - timedelta(days=t.weekday()), "This month": t.replace(day=1)}.get(period)


def in_period(when, period):
    """For lists of dicts (Student panel): is this date inside the chosen period?"""
    start = _start(period)
    return start is None or str(when or "")[:10] >= start.isoformat()


def sort_rows(rows, field, order):
    return sorted(rows, key=lambda r: str(r.get(field) or ""), reverse=order == "Newest first")
