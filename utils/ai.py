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

from utils.styles import plural
import streamlit as st

MIN_RESPONSES = 5
DEFAULT_MODEL = "openai/gpt-oss-120b"
# tried in this order if a model is shut down (Groq retired the Llama 3 models in August 2026)
FALLBACK_MODELS = ["openai/gpt-oss-120b", "openai/gpt-oss-20b"]
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
TEXT_FIELDS = {"difficult_part": "Difficult parts", "repeat": "Explain again", "enjoyed": "Enjoyed most"}

SYSTEM_PROMPT = """You help a school understand anonymous student feedback about one lesson survey.
Rules you must follow:
- Use ONLY the numbers in the data. Never invent numbers, percentages, students or results.
- Never quote a student's answer word for word. Summarise themes in your own words.
- Never call a teacher bad, weak, failing or similar. The goal is to improve teaching, not to judge.
- If the data is too small or unclear for a conclusion, say so plainly.
- Write in simple, friendly English for a teacher. No more than 170 words.
- "Likely causes" are only possible reasons that the data supports. Write "may" or "possibly", never certainties.
Use exactly these four headings in Markdown, each followed by 1-3 short bullet points:
**Strengths**, **Difficulties**, **Likely causes**, **Suggestions**"""


class AIUnavailable(Exception):
    """The AI could not be reached (no key, no internet, free limit reached ...)."""


def _secret(name, default=""):
    try:
        return st.secrets.get(name, default)
    except Exception:  # no secrets.toml
        return default


def ai_switched_on():
    """The Admin can switch the AI off (Surveys page). Everything else keeps working without it."""
    try:
        from utils.storage import get_setting
        return get_setting("ai_enabled", "1") == "1"
    except Exception:
        return True


def ai_ready():
    return bool(_secret("GROQ_API_KEY")) and ai_switched_on()


def confidence(n):
    """How much a result based on n responses can be trusted (calculated by the app, not the AI)."""
    if n < 10:
        return "low", f"⚠️ Low confidence: based on only {plural(n, 'response')}. Treat these points as first hints."
    if n < 20:
        return "medium", f"ℹ️ Medium confidence: based on {plural(n, 'response')}."
    return "high", f"✅ Good confidence: based on {plural(n, 'response')}."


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
    from utils.config import QUESTION_BANK
    own = {}
    for key, q in QUESTION_BANK.items():
        if q.get("custom") and key in data and q["type"] in ("choice", "yesno", "scale", "multiple"):
            answers = data[key][data[key] != ""]
            if q["type"] == "multiple":
                answers = answers.str.split("; ").explode()
            if len(answers):
                own[q["text"]] = {str(v): int(n) for v, n in answers.value_counts().items()}
    if own:
        stats["other_questions_answer_counts"] = own
    comments = {}
    from utils.config import QUESTION_BANK as BANK
    fields = dict(TEXT_FIELDS, **{k: q["text"] for k, q in BANK.items()
                                     if q.get("custom") and q["type"] in ("text", "paragraph")})
    for key, label in fields.items():
        if key in data:
            texts = [str(t).strip()[:200] for t in data[key] if str(t).strip()]
            random.shuffle(texts)  # no order that could point to a student
            if texts:
                comments[label] = texts[:60]
    stats["anonymous_written_answers"] = comments
    return stats


def _ask(key, model, messages):
    """One request to Groq. Returns the text of the answer."""
    body = {"model": model, "temperature": 0.3, "max_completion_tokens": 1500, "messages": messages}
    if model.startswith("openai/gpt-oss"):
        body.update({"reasoning_effort": "low", "include_reasoning": False})  # we only want the final answer
    request = urllib.request.Request(
        GROQ_URL, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "User-Agent": "VisionMapp/1.0"})
    with urllib.request.urlopen(request, timeout=45) as reply:
        answer = json.loads(reply.read().decode())
    text = (answer["choices"][0]["message"].get("content") or "").strip()
    if not text:
        raise ValueError("empty answer")
    return text


def _call(messages):
    """Sends messages to the AI (trying the fallback models) and returns (text, model)."""
    key = _secret("GROQ_API_KEY")
    if not key:
        raise AIUnavailable("AI is not set up yet (no GROQ_API_KEY in secrets.toml).")
    models = [model_name()] + [m for m in FALLBACK_MODELS if m != model_name()]
    for model in models:
        try:
            return _ask(key, model, messages), model
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue
            if e.code == 429:
                raise AIUnavailable("The free AI limit is reached for now. Please try again later.")
            if e.code in (401, 403):
                raise AIUnavailable("The AI key was not accepted. Please check GROQ_API_KEY in secrets.toml.")
            raise AIUnavailable(f"The AI service answered with an error ({e.code}).")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise AIUnavailable("The AI service cannot be reached. Check the internet connection.")
        except (KeyError, IndexError, ValueError):
            raise AIUnavailable("The AI service sent an unexpected answer. Please try again.")
    raise AIUnavailable("None of the AI models is available right now.")


ASSISTANT_PROMPT = """You are the VisionMap AI assistant for a school administrator.
You answer questions about the school's anonymous lesson surveys.
Rules you must follow:
- Use ONLY the facts in the JSON data below. Never invent numbers, surveys, classes, students or results.
- If the data does not contain the answer, say so and suggest which page of the app shows it.
- Results with fewer than 5 responses are hidden for privacy; never guess them.
- Never rank or judge teachers. Compare classes, subjects and surveys only.
- There are no student names in the data; never ask for or mention individual students.
- If the data does not answer the question, you may point to one of these app pages only: Dashboard, Analytics
  (class and grade level comparison), Surveys (Overview, AI Report with result charts, Send to Teacher),
  Notifications (Teacher Reports AI, Help Requests, Password Requests), Messages, Access Logs, Settings.
- Write in English. Only if the question itself is written in another language, answer in that language.
- Be short and clear: at most 8 lines, bullet points are welcome."""


def ask_assistant(question, facts, history=()):
    """Answers the Admin's question using only the facts the app calculated. Returns (text, model)."""
    if not ai_switched_on():
        raise AIUnavailable("The AI is switched off by the Admin.")
    question = str(question or "").strip()[:500]
    if not question:
        raise AIUnavailable("Please type a question first.")
    messages = [{"role": "system", "content": ASSISTANT_PROMPT + "\n\nSchool data (JSON):\n" + json.dumps(facts)}]
    for role, text in list(history)[-6:]:  # a short memory of this conversation
        messages.append({"role": role, "content": str(text)[:1500]})
    messages.append({"role": "user", "content": question})
    return _call(messages)


QUOTE_NOTE = "[a student comment, not shown word for word]"


def remove_quotes(text, stats, min_words=5):
    """13 Dec QA: the app itself checks the AI text. If the AI copied 5 or more words in a row from a student's
    written answer, those words are replaced. Short theme words (e.g. "fractions") stay, because they are topics."""
    import re
    comments = [c for texts in (stats.get("anonymous_written_answers") or {}).values() for c in texts]
    for comment in comments:
        words = re.findall(r"\w+", str(comment))[:40]
        for size in range(len(words), min_words - 1, -1):  # longest copied part first
            for start in range(0, len(words) - size + 1):
                part = r"\W+".join(re.escape(w) for w in words[start:start + size])
                text = re.sub(rf"\b{part}\b", QUOTE_NOTE, text, flags=re.IGNORECASE)
    return text


def generate_insight(data, title, subject, topic):
    """Returns (Markdown text, model name), or raises AIUnavailable."""
    if len(data) < MIN_RESPONSES:
        raise AIUnavailable(f"At least {MIN_RESPONSES} responses are needed for an AI analysis "
                            "(this protects student privacy).")
    if not ai_switched_on():
        raise AIUnavailable("The AI is switched off by the Admin. All numbers and charts still work.")
    key = _secret("GROQ_API_KEY")
    if not key:
        raise AIUnavailable("AI is not set up yet (no GROQ_API_KEY in secrets.toml).")
    stats = build_stats(data, title, subject, topic)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "Survey data (JSON):\n" + json.dumps(stats)},
    ]
    models = [model_name()] + [m for m in FALLBACK_MODELS if m != model_name()]
    for model in models:
        try:
            return remove_quotes(_ask(key, model, messages), stats), model  # never a student's own words
        except urllib.error.HTTPError as e:
            if e.code == 404:
                continue  # this model was shut down: try the next one
            if e.code == 429:
                raise AIUnavailable("The free AI limit is reached for now. Please try again later.")
            if e.code in (401, 403):
                raise AIUnavailable("The AI key was not accepted. Please check GROQ_API_KEY in secrets.toml.")
            try:  # Groq explains the problem in the answer (it never contains the key)
                detail = json.loads(e.read().decode()).get("error", {}).get("message", "")[:200]
            except Exception:
                detail = ""
            raise AIUnavailable(f"The AI service answered with an error ({e.code}). {detail}".strip())
        except (urllib.error.URLError, TimeoutError, OSError):
            raise AIUnavailable("The AI service cannot be reached. Check the internet connection.")
        except (KeyError, IndexError, ValueError):
            raise AIUnavailable("The AI service sent an unexpected answer. Please try again.")
    raise AIUnavailable("None of the AI models is available right now. Set GROQ_MODEL in secrets.toml "
                        "to a model listed on console.groq.com/docs/models.")


RESEARCH_PROMPT = """You help a school administrator study the anonymous answers of ONE survey, often for ONE class.
Rules you must follow:
- Use ONLY the numbers and anonymous comments in the data. Never invent numbers, percentages, students or results.
- Everything you write must be about the selected survey and class only (see "selection" in the data).
- Never quote a student's answer word for word. Summarise themes in your own words.
- Never judge or rank the teacher. The goal is to improve learning.
- If the data is too small or unclear for a conclusion, say so plainly.
- Write simple, friendly English. No more than 200 words.
Use exactly these four headings in Markdown, each followed by 1-3 short bullet points:
**AI Analysis**, **Main Problems Identified**, **Recommendations**, **Conclusion**"""


def generate_research(data, title, subject, topic, class_name):
    """Class-based research: an analysis of only the selected survey and class. Returns (text, model)."""
    if len(data) < MIN_RESPONSES:
        raise AIUnavailable(f"At least {MIN_RESPONSES} responses are needed for an AI analysis "
                            "(this protects student privacy).")
    if not ai_switched_on():
        raise AIUnavailable("The AI is switched off by the Admin. The numbers and charts below still work.")
    stats = build_stats(data, title, subject, topic)
    stats["selection"] = {"survey": title, "lesson_topic": topic, "class": class_name, "responses": len(data)}
    text, model = _call([{"role": "system", "content": RESEARCH_PROMPT},
                         {"role": "user", "content": "Selected survey data (JSON):\n" + json.dumps(stats)}])
    return remove_quotes(text, stats), model  # never a student's own words


CHAT_MODELS = ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]  # the small model answers faster in the chat


def ask_assistant_stream(question, facts, history=()):
    """Like ask_assistant, but gives the answer piece by piece while it is being written."""
    if not ai_switched_on():
        raise AIUnavailable("The AI is switched off by the Admin.")
    key = _secret("GROQ_API_KEY")
    if not key:
        raise AIUnavailable("AI is not set up yet (no GROQ_API_KEY in secrets.toml).")
    question = str(question or "").strip()[:500]
    if not question:
        raise AIUnavailable("Please type a question first.")
    messages = [{"role": "system", "content": ASSISTANT_PROMPT + "\n\nSchool data (JSON):\n" + json.dumps(facts)}]
    for role, text in list(history)[-6:]:
        messages.append({"role": role, "content": str(text)[:1500]})
    messages.append({"role": "user", "content": question})
    last_error = None
    for model in [_secret("GROQ_CHAT_MODEL", CHAT_MODELS[0])] + CHAT_MODELS:
        body = {"model": model, "temperature": 0.3, "max_completion_tokens": 900, "messages": messages,
                "stream": True}
        if model.startswith("openai/gpt-oss"):
            body.update({"reasoning_effort": "low", "include_reasoning": False})
        request = urllib.request.Request(
            GROQ_URL, data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                     "User-Agent": "VisionMapAI/1.0"})
        try:
            with urllib.request.urlopen(request, timeout=45) as reply:
                for raw in reply:
                    line = raw.decode("utf-8", "ignore").strip()
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        return
                    piece = (json.loads(data)["choices"][0].get("delta") or {}).get("content")
                    if piece:
                        yield piece
            return
        except urllib.error.HTTPError as e:
            last_error = e
            if e.code == 404:
                continue
            if e.code == 429:
                raise AIUnavailable("The free AI limit is reached for now. Please try again in a minute.")
            raise AIUnavailable(f"The AI service answered with an error ({e.code}).")
        except (urllib.error.URLError, TimeoutError, OSError):
            raise AIUnavailable("The AI service cannot be reached. Check the internet connection.")
    raise AIUnavailable(f"No AI model is available right now ({last_error}).")
