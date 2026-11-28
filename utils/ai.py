"""
VisionMapp AI analysis.

Provider: Groq (free plan, does not train on our data). The API key lives ONLY in
.streamlit/secrets.toml as GROQ_API_KEY and is never shown in the app or the code.

Privacy rules:
  - The app calculates all numbers itself. The AI only explains them.
  - The AI receives calculated statistics + anonymous free-text answers (no names,
    no classes of individual students), and only when there are at least 5 responses.
  - If the AI is not available, the rest of the app keeps working.
"""
import json
import random
import urllib.error
import urllib.request

import pandas as pd
import streamlit as st

MIN_RESPONSES = 5
DEFAULT_MODEL = "llama-3.3-70b-versatile"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TEXT_FIELDS = {"difficult_part": "Difficult parts", "repeat": "Explain again", "enjoyed": "Enjoyed most"}

SYSTEM_PROMPT = """You help a school understand anonymous student feedback about one lesson survey.
Rules you must follow:
- Use ONLY the numbers in the data. Never invent numbers, percentages, students or results.
- Never quote a student's answer word for word. Summarise themes in your own words.
- Never call a teacher bad, weak, failing or similar. The goal is to improve teaching, not to judge.
- If the data is too small or unclear for a conclusion, say so plainly.
- Write in simple, friendly English for a teacher. No more than 170 words.
Use exactly these four headings in Markdown, each followed by 1-3 short bullet points:
**Summary**, **What went well**, **Where students struggled**, **Suggestions for next lesson**"""


class AIUnavailable(Exception):
    """The AI could not be reached (no key, no internet, free limit reached ...)."""


def _secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:  # no secrets.toml
        return default


def ai_ready():
    return bool(_secret("GROQ_API_KEY"))


def model_name():
    return _secret("GROQ_MODEL", DEFAULT_MODEL)


def _pct(series, value):
    answered = series[series != ""]
    if len(answered) == 0:
        return None
    return {"percent": round((answered == value).mean() * 100), "count": int((answered == value).sum()),
            "out_of": len(answered)}


def build_stats(data, title, subject, topic):
    """The facts the AI is allowed to use. Everything here is calculated by the app."""
    stats = {"survey": title, "subject": subject, "lesson_topic": topic, "responses": len(data)}
    if "understood" in data:
        stats["understood_completely"] = _pct(data["understood"], "Yes, completely")
        stats["partly_understood"] = _pct(data["understood"], "Partly")
        stats["did_not_understand"] = _pct(data["understood"], "No")
    if "clarity" in data:
        clarity = pd.to_numeric(data["clarity"], errors="coerce").dropna()
        if len(clarity):
            stats["explanation_clarity_1_to_5"] = {"average": round(clarity.mean(), 1), "answers": len(clarity)}
    for key, label in [("needs_example", "want_another_example"), ("organised", "lesson_was_organised")]:
        if key in data and (data[key] != "").any():
            stats[label] = _pct(data[key], "Yes")
    comments = {}
    for key, label in TEXT_FIELDS.items():
        if key in data:
            texts = [str(t).strip()[:200] for t in data[key] if str(t).strip()]
            random.shuffle(texts)  # no order that could point to a student
            if texts:
                comments[label] = texts[:60]
    stats["anonymous_written_answers"] = comments
    return stats


def generate_insight(data, title, subject, topic):
    """Returns the AI's explanation as Markdown text, or raises AIUnavailable."""
    if len(data) < MIN_RESPONSES:
        raise AIUnavailable(f"At least {MIN_RESPONSES} responses are needed for an AI analysis "
                            "(this protects student privacy).")
    key = _secret("GROQ_API_KEY")
    if not key:
        raise AIUnavailable("AI is not set up yet (no GROQ_API_KEY in secrets.toml).")
    body = {
        "model": model_name(),
        "temperature": 0.3,
        "max_tokens": 500,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Survey data (JSON):\n" + json.dumps(build_stats(data, title, subject, topic))},
        ],
    }
    request = urllib.request.Request(
        GROQ_URL, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "VisionMapp/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            answer = json.loads(reply.read().decode())
        return answer["choices"][0]["message"]["content"].strip()
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise AIUnavailable("The free AI limit is reached for now. Please try again later.")
        if e.code in (401, 403):
            raise AIUnavailable("The AI key was not accepted. Please check GROQ_API_KEY in secrets.toml.")
        raise AIUnavailable(f"The AI service answered with an error ({e.code}).")
    except (urllib.error.URLError, TimeoutError, OSError):
        raise AIUnavailable("The AI service cannot be reached. Check the internet connection.")
    except (KeyError, IndexError, ValueError):
        raise AIUnavailable("The AI service sent an unexpected answer.")
