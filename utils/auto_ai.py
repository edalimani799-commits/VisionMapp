"""
VisionMap AI – automatic AI analysis of surveys (8 Dec).

The Admin no longer has to start every analysis by hand. A survey is analysed again automatically when:
  - it has at least 5 responses (privacy rule),
  - its answers changed since the last analysis (fingerprint of the answers = cache: same data, no new analysis),
  - the last answer arrived at least 2 minutes ago (debounce: a class answering together gives one analysis),
  - the AI is switched on.
A closed survey gets one last analysis the same way (its answers stop changing).

It runs in a background thread when an Admin page is opened, so the page never waits for the AI.
If the AI is off or fails, everything else keeps working; the reason is kept and shown on the survey's AI tab.
"""
import threading
from datetime import datetime, timedelta

from utils.database import get_conn

DEBOUNCE = timedelta(minutes=2)
_lock = threading.Lock()
_running = {"busy": False, "current": None}
_errors = {}   # survey_id -> (time, message): the last problem, shown to the Admin


def _candidates():
    """Surveys whose analysis is out of date and whose answers have settled."""
    from utils.storage import survey_data_hash
    now = datetime.now()
    conn = get_conn()
    try:
        rows = conn.execute(
            "SELECT s.id, s.title, COALESCE(s.topic, '') AS topic, COALESCE(sb.name, '') AS subject, "
            "(SELECT COUNT(*) FROM responses r WHERE r.survey_id = s.id) AS n, "
            "(SELECT MAX(submitted_at) FROM completions c WHERE c.survey_id = s.id) AS last_answer, "
            "(SELECT data_hash FROM ai_insights a WHERE a.survey_id = s.id ORDER BY a.id DESC LIMIT 1) AS done_hash "
            "FROM surveys s LEFT JOIN subjects sb ON sb.id = s.subject_id "
            "WHERE s.status = 'published'").fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        if r["n"] < 5:
            continue
        if r["last_answer"] and now - datetime.strptime(r["last_answer"][:19], "%Y-%m-%d %H:%M:%S") < DEBOUNCE:
            continue  # answers are still coming in: wait until they settle
        current = survey_data_hash(r["id"])
        if r["done_hash"] is None and _has_insight(r["id"]):
            _mark_current(r["id"], current)  # analyses made before 8 Dec count as up to date (no flood of new calls)
            continue
        if current == r["done_hash"]:
            continue  # same data as the last analysis (cache)
        out.append(dict(r))
    return out


def _has_insight(survey_id):
    conn = get_conn()
    try:
        return conn.execute("SELECT 1 FROM ai_insights WHERE survey_id = ?", (survey_id,)).fetchone() is not None
    finally:
        conn.close()


def _mark_current(survey_id, data_hash):
    conn = get_conn()
    try:
        with conn:
            conn.execute("UPDATE ai_insights SET data_hash = ? WHERE id = (SELECT MAX(id) FROM ai_insights "
                         "WHERE survey_id = ?)", (data_hash, survey_id))
    finally:
        conn.close()


def status(survey_id):
    """('analysing' | 'waiting' | 'error' | 'up_to_date' | 'not_analysed', text) for the survey's AI tab."""
    from utils.storage import survey_data_hash
    if _running["current"] == survey_id:
        return "analysing", "The AI is analysing the newest answers right now…"
    conn = get_conn()
    try:
        last = conn.execute("SELECT MAX(submitted_at) AS t FROM completions WHERE survey_id = ?", (survey_id,)).fetchone()["t"]
        done = conn.execute("SELECT data_hash, created_at FROM ai_insights WHERE survey_id = ? ORDER BY id DESC LIMIT 1",
                            (survey_id,)).fetchone()
    finally:
        conn.close()
    if done and done["data_hash"] == survey_data_hash(survey_id):
        return "up_to_date", f"Up to date (last updated {done['created_at'][:16]})."
    if survey_id in _errors:
        when, text = _errors[survey_id]
        return "error", f"The last automatic analysis failed ({when:%H:%M}): {text}"
    if last and datetime.now() - datetime.strptime(last[:19], "%Y-%m-%d %H:%M:%S") < DEBOUNCE:
        return "waiting", "New answers are arriving. The analysis updates automatically about 2 minutes after the last one."
    return ("waiting" if done else "not_analysed"), "An updated analysis will be made automatically in a moment."


def _work():
    from utils.ai import AIUnavailable, ai_ready, generate_insight
    from utils.storage import save_insight, survey_data_hash, survey_responses
    try:
        if not ai_ready():
            return
        for r in _candidates():
            _running["current"] = r["id"]
            try:
                data_hash = survey_data_hash(r["id"])
                text, model = generate_insight(survey_responses(r["id"]), r["title"], r["subject"], r["topic"])
                save_insight(r["id"], model, text, actor="auto", data_hash=data_hash)
                _errors.pop(r["id"], None)
            except AIUnavailable as problem:
                _errors[r["id"]] = (datetime.now(), str(problem))
                break  # the AI is not reachable now: try again at the next page view
            except Exception as problem:  # never break the app
                _errors[r["id"]] = (datetime.now(), f"unexpected error ({problem})")
    finally:
        _running["current"] = None
        _running["busy"] = False


def kick():
    """Called on Admin page views. Starts one background worker if none is running."""
    with _lock:
        if _running["busy"]:
            return
        _running["busy"] = True
    threading.Thread(target=_work, daemon=True, name="visionmap-auto-ai").start()
