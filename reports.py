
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

    hard = common_topics(data)
    if not hard.empty:
        text += f" The most difficult topic was **{hard.index[0].capitalize()}**."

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

    chart = table[table["Understood %"].apply(lambda x: isinstance(x, (int, float))).astype(bool)]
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
    hard = common_topics(data)
    if not hard.empty:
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

def clean(text):
    """PDF fonts cannot show emojis or ** marks, so we remove them."""
    text = str(text).replace("**", "").replace("–", "-")
    for tr, en in zip("şŞğĞıİ", "sSgGiI"):
        text = text.replace(tr, en)
    text = text.encode("latin-1", "ignore").decode("latin-1").strip()
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def common_topics(data, min_count=2):
    """13 Dec QA: difficult topics as a GROUP result only. A topic is shown only when at least 2 students wrote
    it, so one student's own words are never shown (same rule as the teacher tips)."""
    topics = data["difficult_part"].astype(str).str.strip().str.lower()
    counts = topics[topics != ""].value_counts()
    return counts[counts >= min_count]


def mind_map(data, subject):
    """Draws a mind map of the lesson from real answers: what went well, what was hard, what to do."""
    import plotly.graph_objects as go

    answered = data[data["understood"] != ""]
    yes_pct = round((answered["understood"] == "Yes, completely").mean() * 100) if len(answered) else 0
    partly_pct = round((answered["understood"] == "Partly").mean() * 100) if len(answered) else 0

    hard = common_topics(data).head(3)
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