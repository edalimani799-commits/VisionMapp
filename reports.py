import os

import pandas as pd
import plotly.express as px
import streamlit as st

from utils.styles import plural

PURPLE = "#7950D8"
GREEN = "#20B486"
RED = "#E45B65"
AMBER = "#F4A340"


DEMO_MODE = True  # set to False when real student data is used


def smart_summary(data):
    total = len(data)
    if total < 5:
        return "Not enough responses yet for a reliable summary (at least 5 needed)."

    yes_pct = round((data["understood"] == "Yes, completely").mean() * 100)
    no_pct = round((data["understood"] == "No").mean() * 100)
    clarity = round(pd.to_numeric(data["clarity"], errors="coerce").mean(), 1)
    example_pct = round((data["needs_example"] == "Yes").mean() * 100)

    if yes_pct >= 70:
        text = f"Most students understood the lesson (**{yes_pct}%**)."
    elif yes_pct >= 40:
        text = f"About half of the students understood the lesson (**{yes_pct}%**)."
    else:
        text = f"Many students had difficulty: only **{yes_pct}%** understood completely and **{no_pct}%** did not understand."

    hard = data[data["difficult_part"] != ""]["difficult_part"].value_counts()
    if not hard.empty:
        text += f" The most difficult topic was **{hard.index[0]}**."

    if pd.isna(clarity):
        pass  # this survey did not ask about clarity
    elif clarity >= 4:
        text += f" The explanation was rated very clear (**{clarity}/5**)."
    elif clarity >= 3:
        text += f" The explanation clarity was average (**{clarity}/5**)."
    else:
        text += f" The explanation was rated as not clear enough (**{clarity}/5**)."

    if example_pct >= 50:
        text += f" **{example_pct}%** of students want another example, so extra examples may help."

    return text + f" (Based on {plural(total, 'response')}.)"
def show_reports():
    from utils.config import RESPONSE_COLS, RESPONSES_FILE
    from utils.storage import load_data

    df = load_data(RESPONSES_FILE, RESPONSE_COLS)
    if df.empty:
        st.info("No responses yet.")
        return

    df["clarity"] = pd.to_numeric(df["clarity"], errors="coerce")
    df["date"] = df["timestamp"].str[:10]
    df["is_yes"] = (df["understood"] == "Yes, completely") * 100

    # ----- Filter -----
    subject = st.selectbox("Choose subject", ["All"] + sorted(df["subject"].unique()))
    data = df if subject == "All" else df[df["subject"] == subject]

    # ----- Key numbers -----
    understood_pct = round((data["understood"] == "Yes, completely").mean() * 100)
    not_understood_pct = round((data["understood"] == "No").mean() * 100)
    clarity_avg = round(data["clarity"].mean(), 1)
    if pd.isna(clarity_avg):
        clarity_avg = "–"
    example_pct = round((data["needs_example"] == "Yes").mean() * 100)

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Understood completely", f"{understood_pct}%")
    m2.metric("Did not understand", f"{not_understood_pct}%")
    m3.metric("Teacher clarity (1-5)", clarity_avg)
    m4.metric("Need another example", f"{example_pct}%")

    st.subheader("🧠 Smart Summary")
    st.info(smart_summary(data))

    st.divider()

    # ----- Chart 1 and 2 -----
    c1, c2 = st.columns(2)

    with c1:
        st.subheader("Did students understand?")
        counts = data["understood"].value_counts().rename_axis("answer").reset_index(name="count")
        fig1 = px.pie(
            counts, names="answer", values="count", hole=0.5,
            color="answer",
            color_discrete_map={"Yes, completely": GREEN, "Partly": AMBER, "No": RED},
        )
        st.plotly_chart(fig1)

    with c2:
        st.subheader("Most difficult topics")
        hard = data[data["difficult_part"] != ""]
        if hard.empty:
            st.info("No difficult topics reported.")
        else:
            topics = hard["difficult_part"].value_counts().head(5)
            topics = topics.rename_axis("topic").reset_index(name="count")
            topics = topics.sort_values("count")
            fig2 = px.bar(
                topics, x="count", y="topic", orientation="h",
                color_discrete_sequence=[PURPLE],
            )
            st.plotly_chart(fig2)

    st.divider()

    # ----- Chart 3: trend over days -----
    st.subheader("Understanding over time (% who understood completely)")
    daily = data.groupby(["date", "subject"], as_index=False)["is_yes"].mean()
    fig3 = px.line(
        daily, x="date", y="is_yes", color="subject", markers=True,
        color_discrete_sequence=[PURPLE, GREEN, AMBER],
        labels={"is_yes": "% understood", "date": "Date"},
    )
    st.plotly_chart(fig3)

    # ----- Chart 4: progress by SUBJECT (never by teacher: no teacher ranking, rules 82 and 90) -----
    st.subheader("Progress by subject (first 3 days vs last 3 days with answers)")
    dates = sorted(df["date"].unique())
    if len(dates) < 6:
        st.info("Not enough days with answers yet to compare (at least 6 needed).")
        return
    early = df[df["date"].isin(dates[:3])].groupby("subject")["is_yes"].agg(["mean", "count"])
    late = df[df["date"].isin(dates[-3:])].groupby("subject")["is_yes"].agg(["mean", "count"])
    both = early.join(late, lsuffix="_early", rsuffix="_late").dropna()
    both = both[(both["count_early"] >= 5) & (both["count_late"] >= 5)]
    if both.empty:
        st.info("Not enough responses yet to compare subjects.")
        return
    change = (both["mean_late"] - both["mean_early"]).round(1).reset_index()
    change.columns = ["subject", "change"]
    change["result"] = change["change"].apply(lambda x: "Improved" if x >= 0 else "Declined")
    fig4 = px.bar(
        change, x="subject", y="change", color="result", text="change",
        color_discrete_map={"Improved": GREEN, "Declined": RED},
        labels={"change": "Change (percentage points)", "subject": "Subject"},
    )
    st.plotly_chart(fig4)
    st.caption("Change in the share of students who understood completely. "
               "This shows how learning is going in each subject. It is not a rating of any teacher.")



def class_breakdown(data):
    """Compares the classes of one teacher. Classes with fewer than 5 answers are hidden."""
    rows = []
    for cls in sorted(data["class"].unique()):
        part = data[data["class"] == cls]
        answered = part[part["understood"] != ""]
        if len(part) < 5:
            rows.append({"Class": cls, "Responses": len(part),
                         "Understood %": "🔒 hidden", "Clarity (1-5)": "🔒 hidden",
                         "Need example %": "🔒 hidden"})
            continue
        understood = round((answered["understood"] == "Yes, completely").mean() * 100) if len(answered) else "–"
        clarity = part["clarity"].mean()
        rows.append({
            "Class": cls,
            "Responses": len(part),
            "Understood %": understood,
            "Clarity (1-5)": "–" if pd.isna(clarity) else round(clarity, 1),
            "Need example %": round((part["needs_example"] == "Yes").mean() * 100),
        })
    table = pd.DataFrame(rows)

    st.subheader("🏫 Results by class")
    st.dataframe(table.astype(str), hide_index=True)
    st.caption("🔒 Classes with fewer than 5 responses are hidden to protect student privacy.")

    chart = table[table["Understood %"].apply(lambda x: isinstance(x, (int, float)))]
    if chart.empty:
        st.info("Not enough responses yet to compare classes.")
        return
    chart = chart.astype({"Understood %": int})
    fig = px.bar(chart, x="Class", y="Understood %", text="Understood %",
                 color_discrete_sequence=[PURPLE], range_y=[0, 100])
    st.plotly_chart(fig)

def ai_conclusion(data):
    """Turns the real numbers into short advice for the teacher."""
    tips = []

    # 1) compare classes (only classes with at least 5 answers)
    scores = {}
    for cls in sorted(data["class"].unique()):
        part = data[(data["class"] == cls) & (data["understood"] != "")]
        if len(part) >= 5:
            scores[cls] = round((part["understood"] == "Yes, completely").mean() * 100)
    if len(scores) >= 2:
        best = max(scores, key=scores.get)
        worst = min(scores, key=scores.get)
        gap = scores[best] - scores[worst]
        if gap >= 15:
            tips.append(f"📊 **{best}** understood the lesson best ({scores[best]}%), "
                        f"**{worst}** had the most difficulty ({scores[worst]}%). "
                        f"The method that worked in {best} could be tried in {worst}.")
        else:
            tips.append(f"📊 All classes have similar results (difference: {gap} points).")

    # 2) the topic mentioned most often as difficult
    topics = data["difficult_part"].str.strip().str.lower()
    hard = topics[topics != ""].value_counts()
    if not hard.empty and hard.iloc[0] >= 2:
        tips.append(f"🧩 **{hard.index[0].capitalize()}** was mentioned most often as difficult "
                    f"({plural(hard.iloc[0], 'time')}). A short revision of this topic is recommended.")

    # 3) do students want more examples?
    asked = data[data["needs_example"] != ""]
    if len(asked) >= 5:
        example_pct = round((asked["needs_example"] == "Yes").mean() * 100)
        if example_pct >= 50:
            tips.append(f"✏️ {example_pct}% of students want another example. "
                        "Step-by-step worked examples may help.")

    # 4) was the explanation clear?
    clarity = data["clarity"].mean()
    if not pd.isna(clarity) and clarity < 3:
        tips.append(f"🗣️ Explanation clarity is {round(clarity, 1)}/5. Simpler language and "
                    "short check questions during the lesson may help.")

    if not tips:
        tips.append("✅ No major problems found. The current teaching method is working well.")
    return tips

def weekly_progress(data):
    """Shows how understanding changed week by week. Weeks with fewer than 5 answers are skipped."""
    st.subheader("📈 My Progress (week by week)")

    data = data[data["understood"] != ""].copy()
    data["week"] = pd.to_datetime(data["timestamp"]).dt.to_period("W").dt.start_time
    weeks = data.groupby("week").agg(
        responses=("understood", "size"),
        understood=("understood", lambda x: round((x == "Yes, completely").mean() * 100)),
    ).reset_index()
    weeks = weeks[weeks["responses"] >= 5]

    if weeks.empty:
        st.info("Not enough responses yet to show weekly progress.")
        return

    weeks["Week"] = weeks["week"].dt.strftime("Week of %d %b")
    if len(weeks) >= 2:
        this_week = weeks.iloc[-1]["understood"]
        last_week = weeks.iloc[-2]["understood"]
        st.metric("Understood completely (latest week)", f"{this_week}%",
                  delta=f"{this_week - last_week} points vs previous week")
    else:
        st.caption("Only one week of data so far. The comparison will appear next week.")

    fig = px.line(weeks, x="Week", y="understood", markers=True, text="understood",
                  color_discrete_sequence=[GREEN], range_y=[0, 100],
                  labels={"understood": "% understood"})
    fig.update_traces(textposition="top center")
    st.plotly_chart(fig)

def clean(text):
    """PDF fonts cannot show emojis or ** marks, so we remove them."""
    text = str(text).replace("**", "").replace("–", "-")
    for tr, en in zip("şŞğĞıİ", "sSgGiI"):
        text = text.replace(tr, en)
    text = text.encode("latin-1", "ignore").decode("latin-1").strip()
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def teacher_pdf(teacher, subject, class_name, data, ai_insights=None):
    """Builds the teacher's PDF report and returns it as bytes."""
    from io import BytesIO
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.graphics.shapes import Drawing, Rect, String

    styles = getSampleStyleSheet()
    purple = colors.HexColor(PURPLE)
    story = []

    # ---- title ----
    story.append(Paragraph(f'<font color="{PURPLE}">VisionMap AI - Teacher Report</font>', styles["Title"]))
    story.append(Paragraph(clean(f"Teacher: {teacher}  |  Subject: {subject}  |  Classes: {class_name}"), styles["Normal"]))
    story.append(Paragraph(clean(f"Created: {pd.Timestamp.now():%d %B %Y}  |  Responses: {len(data)}"), styles["Normal"]))
    story.append(Spacer(1, 14))

    # ---- understanding bar (green / amber / red) ----
    answered = data[data["understood"] != ""]
    parts = [("Understood", "Yes, completely", GREEN), ("Partly", "Partly", AMBER), ("Not understood", "No", RED)]
    story.append(Paragraph("Lesson understanding", styles["Heading2"]))
    bar = Drawing(480, 50)
    x = 0
    for n, (label, value, color) in enumerate(parts):
        pct = round((answered["understood"] == value).mean() * 100) if len(answered) else 0
        width = 480 * pct / 100
        if width > 0:
            bar.add(Rect(x, 22, width, 22, fillColor=colors.HexColor(color), strokeColor=None))
        bar.add(String(n * 160, 6, f"{label}: {pct}%", fontSize=9,
                       fontName="Helvetica", fillColor=colors.HexColor(color)))
        x += width
    story.append(bar)
    story.append(Spacer(1, 10))

    # ---- summary and AI conclusion ----
    story.append(Paragraph("Smart Summary", styles["Heading2"]))
    story.append(Paragraph(clean(smart_summary(data)), styles["Normal"]))
    story.append(Paragraph("Smart Tips (calculated by the app)", styles["Heading2"]))
    for tip in ai_conclusion(data):
        story.append(Paragraph("- " + clean(tip), styles["Normal"]))

    # ---- saved AI insights (A4) ----
    if ai_insights:
        story.append(Paragraph("AI Insights", styles["Heading2"]))
        for title, info in ai_insights:
            story.append(Paragraph(clean(f"Survey: {title} ({info['created_at'][:10]})"), styles["Heading4"]))
            for line in str(info["text"]).splitlines():
                if line.strip():
                    story.append(Paragraph(clean(line), styles["Normal"]))
        story.append(Paragraph("Numbers are calculated by the app. The AI only explains them and can make mistakes.",
                               styles["Italic"]))

    # ---- results by class (small classes hidden) ----
    story.append(Paragraph("Results by class", styles["Heading2"]))
    rows = [["Class", "Responses", "Understood %"]]
    for cls in sorted(data["class"].unique()):
        part = data[(data["class"] == cls) & (data["understood"] != "")]
        if len(part) < 5:
            rows.append([cls, len(part), "hidden (fewer than 5)"])
        else:
            rows.append([cls, len(part), f"{round((part['understood'] == 'Yes, completely').mean() * 100)}%"])
    table = Table(rows, colWidths=[100, 100, 180])
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), purple),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.lightgrey),
    ]))
    story.append(table)

    # ---- difficult topics ----
    story.append(Paragraph("Topics students found difficult", styles["Heading2"]))
    topics = data["difficult_part"].str.strip().str.lower()
    hard = topics[topics != ""].value_counts().head(5)
    if hard.empty or len(data) < 5:
        story.append(Paragraph("Not enough data.", styles["Normal"]))
    for topic, count in hard.items():
        story.append(Paragraph(clean(f"- {topic.capitalize()}: {plural(count, 'student')}"), styles["Normal"]))

    if DEMO_MODE:
        story.append(Spacer(1, 12))
        story.append(Paragraph('<font color="#EF4444">DEMO DATA: this report uses sample data '
                               'created for the competition prototype.</font>', styles["Normal"]))
        story.append(Spacer(1, 20))
        story.append(Paragraph("Student names are never included in this report. "
                           "All numbers are calculated from real survey answers.", styles["Italic"]))

    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title="VisionMap AI Teacher Report").build(story)
    return buffer.getvalue()

def mind_map(data, subject):
    """Draws a mind map of the lesson from real answers: what went well, what was hard, what to do."""
    import plotly.graph_objects as go

    answered = data[data["understood"] != ""]
    yes_pct = round((answered["understood"] == "Yes, completely").mean() * 100) if len(answered) else 0
    partly_pct = round((answered["understood"] == "Partly").mean() * 100) if len(answered) else 0

    topics = data["difficult_part"].str.strip().str.lower()
    hard = topics[topics != ""].value_counts().head(3)
    hard_list = [t.capitalize()[:25] for t in hard.index] or ["No difficult topics"]

    ideas = []
    if len(hard):
        ideas.append(f"Revise: {hard.index[0].capitalize()[:20]}")
    asked = data[data["needs_example"] != ""]
    if len(asked) and (asked["needs_example"] == "Yes").mean() >= 0.5:
        ideas.append("Add more examples")
    clarity = data["clarity"].mean()
    if not pd.isna(clarity) and clarity < 3.5:
        ideas.append("Simpler explanations")
    if yes_pct < 50:
        ideas.append("Short check questions")
    if not ideas:
        ideas.append("Keep the current method")

    fig = go.Figure()

    def box(x, y, text, color, size=13):
        fig.add_annotation(x=x, y=y, text=text, showarrow=False, font=dict(size=size, color="white"),
                           bgcolor=color, bordercolor=color, borderwidth=2, borderpad=8)

    def line(x0, y0, x1, y1, color):
        fig.add_shape(type="line", x0=x0, y0=y0, x1=x1, y1=y1, line=dict(color=color, width=2), layer="below")

    branches = [
        (-2, 1.2, f"Well understood<br><b>{yes_pct}%</b>", GREEN, []),
        (2, 1.2, f"Partly understood<br><b>{partly_pct}%</b>", AMBER, []),
        (-2, -1.2, "Difficult topics", RED, hard_list),
        (2, -1.2, "Recommended<br>improvements", PURPLE, ideas[:3]),
    ]
    for bx, by, text, color, leaves in branches:
        line(0, 0, bx, by, color)
        box(bx, by, text, color)
        side = -1 if bx < 0 else 1
        for i, leaf in enumerate(leaves):
            ly = by - 0.9 + i * 0.9 if len(leaves) > 1 else by
            line(bx, by, bx + side * 2, ly, color)
            fig.add_annotation(x=bx + side * 2, y=ly, text=leaf, showarrow=False,
                               font=dict(size=12, color=color), bgcolor="white",
                               bordercolor=color, borderwidth=1.5, borderpad=6)

    box(0, 0, f"<b>{subject}</b>", PURPLE, size=16)
    fig.update_xaxes(visible=False, range=[-5.2, 5.2])
    fig.update_yaxes(visible=False, range=[-2.6, 2.4])
    fig.update_layout(height=430, margin=dict(l=10, r=10, t=10, b=10),
                      plot_bgcolor="white", paper_bgcolor="white", showlegend=False)

    st.subheader("🗺️ Lesson Mind Map")
    st.plotly_chart(fig)
    st.caption("Built from real student answers. Green = going well, red = needs attention.")