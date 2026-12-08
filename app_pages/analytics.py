"""
VisionMap AI – Admin Analytics.

Rules on this page:
  - Every number is calculated by the app from the database (no AI, nothing invented).
  - Classes and subjects are compared, NEVER teachers (no teacher ranking).
  - Every chart shows how many responses it is based on.
  - A group with fewer than 5 responses is hidden and named in a warning (student privacy).
"""
import html
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.express as px
import streamlit as st

from utils.config import COMPLETION_COLS, COMPLETIONS_FILE, RESPONSE_COLS, RESPONSES_FILE, SURVEY_COLS, SURVEYS_FILE
from utils.storage import class_sizes, load_data
from utils.styles import plural, GREEN, NAVY, ORANGE, RED, page_title, stat_cards

MIN = 5  # smallest group that may be shown
ANSWER_COLOURS = {"Yes, completely": GREEN, "Partly": ORANGE, "No": RED}
# 8 Dec: the standard question is shown everywhere with the same answers (the saved values stay the same)
LABEL_COLOURS = {"Fully understood": GREEN, "Partially understood": ORANGE, "Did not understand": RED}
LABEL = {"Yes, completely": "Fully understood", "Partly": "Partially understood", "No": "Did not understand"}
LEVEL_NAMES = {"1": "1st grade", "2": "2nd grade", "3": "3rd grade", "4": "4th grade"}


def _understood_bars(understood, group_col, counts, shown):
    """One horizontal bar per class (or grade level): % Fully / Partially / Did not understand."""
    part = understood[understood[group_col].isin(shown)]
    table = (part.groupby([group_col, "understood"]).size() / part.groupby(group_col).size() * 100).round(0)
    table = table.reset_index(name="percent")
    table["label"] = table[group_col] + "  (n=" + table[group_col].map(counts).astype(str) + ")"
    table["answer"] = table["understood"].map(lambda v: LABEL.get(v, v))
    fig = px.bar(table, x="percent", y="label", color="answer", orientation="h", text="percent",
                 color_discrete_map=LABEL_COLOURS, category_orders={"answer": list(LABEL_COLOURS)},
                 labels={"percent": "% of responses", "label": "", "answer": ""})
    fig.update_traces(texttemplate="%{text:.0f}%", textposition="inside")
    fig.update_xaxes(range=[0, 100])
    fig.update_yaxes(categoryorder="category descending")  # 1A / 1st grade at the top
    st.plotly_chart(_layout(fig, 90 + 48 * len(shown)), use_container_width=True)


def _small_warning(hidden, what):
    if hidden:
        st.warning(f"🔒 Not shown (fewer than {MIN} responses): {', '.join(hidden)}. "
                   f"Small {what} stay hidden to protect student privacy.")


def _layout(fig, height=340):
    fig.update_layout(height=height, margin=dict(l=10, r=10, t=10, b=10),
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
                      legend=dict(orientation="h", y=-0.22, title=None))
    return fig


def _chart_box(title, note):
    st.markdown(f"#### {title}")
    st.caption(note)


def analytics_section():
    page_title("Analytics", "📈")
    st.caption("All numbers are calculated by the app from the saved answers. Classes and subjects are compared, "
               "never teachers. Groups with fewer than 5 responses are hidden.")

    responses = load_data(RESPONSES_FILE, RESPONSE_COLS)
    completions = load_data(COMPLETIONS_FILE, COMPLETION_COLS)
    surveys = load_data(SURVEYS_FILE, SURVEY_COLS)
    if responses.empty:
        st.info("No responses yet. Charts appear here after students answer surveys.")
        return

    responses["date"] = pd.to_datetime(responses["timestamp"].str[:10], errors="coerce")
    responses = responses.dropna(subset=["date"])
    completions["date"] = pd.to_datetime(completions["timestamp"].str[:10], errors="coerce")

    # ---------------- filters ----------------
    first_day, last_day = responses["date"].min().date(), responses["date"].max().date()
    with st.container(border=True):
        st.markdown("**▽ Filters**")
        f1, f2, f3 = st.columns([1, 1.4, 1.2])
        subject = f1.selectbox("Subject", ["All subjects"] + sorted(s for s in responses["subject"].unique() if s),
                               key="an_subject")
        all_classes = sorted(c for c in responses["class"].unique() if c)
        classes = f2.multiselect("Classes", all_classes, default=all_classes, key="an_classes",
                                 placeholder="All classes")
        period = f3.date_input("Dates", value=(first_day, last_day), min_value=first_day - timedelta(days=365),
                               max_value=max(last_day, date.today()), key="an_dates")
    start, end = (period if isinstance(period, (tuple, list)) and len(period) == 2 else (first_day, last_day))
    classes = classes or all_classes

    def pick(df, class_col="class"):
        out = df[(df["date"] >= pd.Timestamp(start)) & (df["date"] <= pd.Timestamp(end))]
        out = out[out[class_col].isin(classes)]
        return out if subject == "All subjects" else out[out["subject"] == subject]

    data = pick(responses)
    done = pick(completions.dropna(subset=["date"]))

    # ---------------- participation (expected answers) ----------------
    sizes = class_sizes()
    surveys = surveys[surveys["status"].isin(["published", "archived"])].copy()
    surveys["date"] = pd.to_datetime(surveys["created"].str[:10], errors="coerce")
    surveys = surveys[(surveys["date"] >= pd.Timestamp(start)) & (surveys["date"] <= pd.Timestamp(end))]
    if subject != "All subjects":
        surveys = surveys[surveys["subject"] == subject]
    expected = {c: 0 for c in classes}
    for _, s in surveys.iterrows():
        for c in str(s["classes"]).split(","):
            if c in expected:
                expected[c] += sizes.get(c, 0)
    answered = done["class"].value_counts().to_dict()
    total_expected = sum(expected.values())
    total_answered = sum(answered.get(c, 0) for c in classes)

    understood = data[data["understood"] != ""]
    yes_pct = round((understood["understood"] == "Yes, completely").mean() * 100) if len(understood) >= MIN else None
    stat_cards([
        (len(data), "RESPONSES", "navy", "💬", f"{start:%d %b} – {end:%d %b %Y}"),
        (data["survey_id"].nunique(), "SURVEYS", "purple", "📝", subject),
        (f"{yes_pct}%" if yes_pct is not None else "–", "UNDERSTOOD COMPLETELY", "green", "✅",
         f"based on {plural(len(understood), 'response')}" if yes_pct is not None else "not enough responses"),
        (f"{round(total_answered / total_expected * 100)}%" if total_expected else "–", "PARTICIPATION", "orange", "👥",
         f"{total_answered} of {total_expected} expected answers"),
    ])
    if len(data) < MIN:
        st.warning(f"🔒 Only {plural(len(data), 'response')} match these filters. At least {MIN} are needed for charts.")
        return

    # ---------------- 1. class comparison ----------------
    _chart_box(":material/apartment: Class comparison", "How well each class understood the lessons. The number after each class is "
               "how many responses it is based on.")
    counts = understood["class"].value_counts()
    shown = sorted(c for c, n in counts.items() if n >= MIN)
    hidden = sorted(c for c, n in counts.items() if n < MIN)
    if shown:
        _understood_bars(understood, "class", counts, shown)
    else:
        st.info("No class has enough responses yet.")
    _small_warning(hidden, "classes")

    # ---------------- 1b. grade level comparison (8 Dec) ----------------
    _chart_box(":material/stairs: Grade level comparison",
               "The same standard question and answers for every class, grouped by grade (1st–4th): for example "
               "1st grade = 1A + 1B. Grades and classes are compared, never teachers.")
    levels = understood.assign(level=understood["class"].str[:-1].map(LEVEL_NAMES))
    levels = levels[levels["level"].notna()]
    l_counts = levels["level"].value_counts()
    l_shown = sorted(c for c, n in l_counts.items() if n >= MIN)
    if l_shown:
        _understood_bars(levels, "level", l_counts, l_shown)
    else:
        st.info("No grade level has enough responses yet.")
    _small_warning(sorted(c for c, n in l_counts.items() if n < MIN), "grade levels")

    # ---------------- 2. trend ----------------
    _chart_box(":material/trending_up: Trend over time", "Share of students who understood completely, week by week. "
               "Hover over a point to see how many responses it is based on.")
    trend = understood.copy()
    trend["week"] = trend["date"] - pd.to_timedelta(trend["date"].dt.weekday, unit="D")
    trend["yes"] = (trend["understood"] == "Yes, completely") * 100
    weekly = trend.groupby(["week", "subject"]).agg(percent=("yes", "mean"), n=("yes", "size")).reset_index()
    too_small = weekly[weekly["n"] < MIN]
    weekly = weekly[weekly["n"] >= MIN]
    if weekly.empty:
        st.info("Not enough responses per week yet.")
    else:
        weekly["percent"] = weekly["percent"].round(0)
        fig = px.line(weekly, x="week", y="percent", color="subject", markers=True, hover_data={"n": True},
                      labels={"week": "Week starting", "percent": "% understood completely", "n": "responses",
                              "subject": ""})
        fig.update_yaxes(range=[0, 100])
        st.plotly_chart(_layout(fig), use_container_width=True)
        st.caption(f"Based on {plural(int(weekly['n'].sum()), 'response')}.")
    _small_warning([f"{r['subject']} (week of {r['week']:%d %b})" for _, r in too_small.iterrows()], "weeks")

    # ---------------- 3. participation ----------------
    _chart_box(":material/group: Participation rate", "How many of the expected answers arrived: students in the class × surveys "
               "sent to that class in this period.")
    rows = [{"class": c, "answered": answered.get(c, 0), "expected": expected[c]} for c in classes if expected[c]]
    if not rows:
        st.info("No surveys were sent to these classes in this period.")
    else:
        part = pd.DataFrame(rows)
        part["rate"] = (part["answered"] / part["expected"] * 100).clip(upper=100).round(0)
        part["text"] = part["rate"].astype(int).astype(str) + "%  (" + part["answered"].astype(str) + "/" \
            + part["expected"].astype(str) + ")"
        part["level"] = part["rate"].apply(lambda r: "70% or more" if r >= 70 else "50–69%" if r >= 50 else "below 50%")
        fig = px.bar(part, x="class", y="rate", text="text", color="level",
                     color_discrete_map={"70% or more": GREEN, "50–69%": ORANGE, "below 50%": RED},
                     category_orders={"level": ["70% or more", "50–69%", "below 50%"]},
                     labels={"rate": "% participation", "class": "", "level": ""})
        fig.update_yaxes(range=[0, 110])
        fig.update_traces(textposition="outside")
        st.plotly_chart(_layout(fig), use_container_width=True)
        low = part[part["rate"] < 50]["class"].tolist()
        if low:
            st.warning(f"📣 Low participation in {', '.join(low)}. A reminder to these classes may help.")

    # ---------------- 4. response counts ----------------
    _chart_box(":material/table_chart: Responses per subject and class", "The number of responses behind the results. "
               f"Cells below {MIN} are too small to show results.")
    grid = data.pivot_table(index="subject", columns="class", values="survey_id", aggfunc="count", fill_value=0)
    cols = list(grid.columns)

    def cell(v):
        kind = "low" if v < MIN else "ok"
        return f"<td><span class='vm-num {kind}'>{int(v)}</span></td>"

    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in cols)
    body = "".join(
        f"<tr><td><b>{html.escape(str(subject))}</b></td>{''.join(cell(row[c]) for c in cols)}"
        f"<td><span class='vm-num total'>{int(row.sum())}</span></td></tr>" for subject, row in grid.iterrows())
    totals = "".join(f"<td><span class='vm-num total'>{int(grid[c].sum())}</span></td>" for c in cols)
    st.markdown(f"""<style>
.vm-gridt {{ width:100%; border-collapse:separate; border-spacing:0; background:#fff; border-radius:14px; overflow:hidden;
  box-shadow:0 2px 10px rgba(15,37,87,.06); font-size:.88rem; }}
.vm-gridt th {{ background:{NAVY}; color:#fff; padding:11px 12px; font-size:.72rem; letter-spacing:.6px;
  text-transform:uppercase; text-align:center; }}
.vm-gridt th:first-child, .vm-gridt td:first-child {{ text-align:left; }}
.vm-gridt td {{ padding:10px 12px; border-top:1px solid #EEF1F7; text-align:center; }}
.vm-gridt tr:hover td {{ background:#F7F8FC; }}
.vm-gridt tfoot td {{ background:#F3F5FA; font-weight:700; }}
.vm-num {{ display:inline-block; min-width:34px; padding:3px 9px; border-radius:20px; font-weight:700; font-size:.8rem; }}
.vm-num.ok {{ background:#E3F6E8; color:#1C8A3B; }} .vm-num.low {{ background:#FDE7E7; color:{RED}; }}
.vm-num.total {{ background:#EFE7FD; color:#5B2DB8; }}
</style><table class="vm-gridt"><thead><tr><th>Subject</th>{head}<th>Total</th></tr></thead><tbody>{body}</tbody>
<tfoot><tr><td>Total</td>{totals}<td><span class="vm-num total">{int(grid.values.sum())}</span></td></tr></tfoot></table>""",
                unsafe_allow_html=True)
    st.caption(f"Green: enough responses to show results. Red: fewer than {MIN} responses (hidden for privacy). "
               f"Last updated {datetime.now():%d %b %Y, %H:%M}.")
