"""The 5 agent tools (OpenAI-compatible function-calling schemas).

``get_questions``, ``save_answer``, ``flag_question``, ``get_persona``,
``end_session``. Legality of a question is decided by fixed code rules
(``app/rules/forbidden.json``), never by the model.

Score dimensions
 * candidate mode (user is the candidate; agent = interviewer):
   technical content 40%, grammar 25%, fluency 20%, structure 15%.
   No pronunciation: it cannot be measured from text.
 * interviewer mode (user practices interviewing; agent = candidate):
   legality, technical quality, interview technique, biases — counted from flags.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from statistics import mean

from app.data_store import DataStore, normalize_level
from app.session_store import SessionStore

APP_DIR = Path(__file__).resolve().parent

FILLERS = {"um", "uh", "like", "well", "you know", "eh", "actually"}


def _load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_personas() -> list[dict]:
    return _load_json(APP_DIR / "personas.json")


def load_rules() -> dict:
    return _load_json(APP_DIR / "rules" / "forbidden.json")


# ---------------------------------------------------------------- flagging

def classify_question(text: str, rules: dict | None = None) -> dict:
    """Rule-based flag. Priority: illegal > biased > cliche > weak > ok."""
    rules = rules or load_rules()
    low = text.lower()
    for cat in rules.get("illegal_categories", []):
        for pat in cat["patterns"]:
            if re.search(pat, low):
                return {"flag": "illegal", "category": cat["category"],
                        "suggestion": cat["suggestion"]}
    for item in rules.get("biased_patterns", []):
        if re.search(item["pattern"], low):
            return {"flag": "biased", "category": "biased",
                    "suggestion": item["suggestion"]}
    for item in rules.get("cliche_patterns", []):
        if re.search(item["pattern"], low):
            return {"flag": "cliche", "category": "cliche",
                    "suggestion": item["suggestion"]}
    words = text.split()
    if len(words) < 4:
        return {"flag": "weak", "category": "weak",
                "suggestion": "Too short to evaluate. Ask a specific, job-related question."}
    for item in rules.get("weak_patterns", []):
        if re.search(item["pattern"], low):
            return {"flag": "weak", "category": "weak",
                    "suggestion": item["suggestion"]}
    return {"flag": "ok", "category": "ok",
            "suggestion": "Clear, legal, job-related question."}


# ---------------------------------------------------------------- scoring helpers

def _grammar_score(texts: list[str]) -> float:
    """Simple documented heuristic (text only, no pronunciation)."""
    if not texts:
        return 50.0
    score = 100.0
    for t in texts:
        if t and t[0].islower():
            score -= 8
        if t and not t.rstrip("\"'” ).").endswith((".", "?", "!")):
            score -= 6
        if "  " in t:
            score -= 4
        if re.search(r"\bi\b", t):
            score -= 3
    return max(0.0, min(100.0, score / max(1, len(texts)) * 10 if len(texts) > 1 else score))


def _fluency_score(texts: list[str]) -> float:
    if not texts:
        return 50.0
    avg_words = mean(len(t.split()) for t in texts)
    # sweet spot: answers around 20-60 words
    if 20 <= avg_words <= 60:
        base = 90.0
    elif avg_words < 20:
        base = 90.0 - (20 - avg_words) * 3
    else:
        base = 90.0 - (avg_words - 60) * 0.5
    fillers = sum(1 for t in texts for w in re.findall(r"[a-z']+", t.lower()) if w in FILLERS)
    return max(0.0, min(100.0, base - fillers * 2))


def _structure_score(answers: list[dict]) -> float:
    if not answers:
        return 50.0
    noted = [a for a in answers if len(a.get("note", "")) >= 20]
    return 40.0 + 60.0 * (len(noted) / len(answers))


# ---------------------------------------------------------------- tools

class Tools:
    def __init__(self, data_store: DataStore, session_store: SessionStore | None = None,
                 session_id: str | None = None, mode: str = "interviewer"):
        self.data_store = data_store
        self.session_store = session_store
        self.session_id = session_id
        self.mode = mode  # scenario mode: candidate | interviewer
        self.answers: list[dict] = []
        self.flags: list[dict] = []
        self._ended = False

    # get_questions -------------------------------------------------------
    def get_questions(self, category: str | None = None, level: str | None = None,
                      count: int = 5, seed: int | None = None):
        if category:
            cat = category.strip().lower().replace(" ", "_").replace("-", "_")
            if cat not in self.data_store.categories():
                return {"ok": False,
                        "error": f"unknown category '{category}'",
                        "available_categories": self.data_store.categories()}
        chosen = self.data_store.select_questions(
            category=category, level=level, count=count, seed=seed,
            session_id=self.session_id)
        return [q.to_tool_dict() for q in chosen]

    # save_answer ----------------------------------------------------------
    def save_answer(self, question_id: str, score: float, note: str) -> dict:
        if not isinstance(score, (int, float)) or not (0 <= score <= 10):
            return {"ok": False, "error": f"score out of range 0-10: {score!r}"}
        entry = {"question_id": question_id, "score": float(score), "note": str(note)}
        self.answers.append(entry)
        if self.session_store and self.session_id:
            self.session_store.save_interaction(
                self.session_id, turn_no=1000 + len(self.answers), speaker="agent",
                text=f"save_answer score={score} note={note}")
        return {"ok": True}

    # get_persona ----------------------------------------------------------
    def get_persona(self, role: str | None = None, seniority: str | None = None) -> dict:
        personas = load_personas()
        norm_seniority = None
        if seniority:
            s = seniority.strip().lower()
            norm_seniority = {"beginner": "junior", "junior": "junior",
                              "intermediate": "intermediate",
                              "semi_senior": "intermediate", "semi-senior": "intermediate",
                              "advanced": "senior", "senior": "senior"}.get(s, s)
        matches = [p for p in personas
                   if (role is None or p["role"] == role)
                   and (norm_seniority is None or p["seniority"] == norm_seniority)]
        if matches:
            return matches[0]
        return {"ok": False, "error": "no persona matches role/seniority",
                "available": [{"role": p["role"], "seniority": p["seniority"]}
                              for p in personas]}

    # flag_question --------------------------------------------------------
    def flag_question(self, question_text: str) -> dict:
        result = classify_question(question_text)
        self.flags.append({"text": question_text, **result})
        return result

    # end_session -----------------------------------------------------------
    def _user_texts(self) -> list[str]:
        if self.session_store and self.session_id:
            return [i["text"] for i in self.session_store.list_interactions(self.session_id)
                    if i["speaker"] == "user"]
        return []

    def end_session(self, session_id: str | None = None, complete: bool = True) -> dict:
        sid = session_id or self.session_id
        if self.mode == "interviewer":
            # user practiced interviewing; agent played the candidate
            illegal = sum(1 for f in self.flags if f["flag"] == "illegal")
            biased = sum(1 for f in self.flags if f["flag"] == "biased")
            ok = sum(1 for f in self.flags if f["flag"] == "ok")
            total_q = max(1, len(self.flags))
            user_texts = self._user_texts()
            avg_q_words = mean([len(t.split()) for t in user_texts]) if user_texts else 12
            scores = {
                "legality": max(0.0, 100.0 - illegal * 34),
                "technical_quality": max(0.0, min(100.0, 40.0 + avg_q_words * 3)),
                "interview_technique": round(100.0 * ok / total_q, 1) if self.flags else 70.0,
                "biases": max(0.0, 100.0 - biased * 25 - illegal * 34),
            }
            overall = round(mean(scores.values()), 1)
        else:
            # user is the candidate; agent interviewed (Alex)
            content = (mean([a["score"] for a in self.answers]) * 10) if self.answers else 50.0
            user_texts = self._user_texts() or [a["note"] for a in self.answers]
            grammar = _grammar_score(user_texts)
            fluency = _fluency_score(user_texts)
            structure = _structure_score(self.answers)
            scores = {
                "technical_content": round(content, 1),
                "grammar": round(grammar, 1),
                "fluency": round(fluency, 1),
                "structure": round(structure, 1),
            }
            overall = round(content * 0.40 + grammar * 0.25 + fluency * 0.20
                            + structure * 0.15, 1)
        flag_counts: dict[str, int] = {}
        for f in self.flags:
            flag_counts[f["flag"]] = flag_counts.get(f["flag"], 0) + 1
        is_complete = bool(complete and (self.answers or self.flags))
        report = {
            "session_id": sid,
            "mode": self.mode,
            "complete": is_complete,
            "scores": scores,
            "overall": overall if is_complete else None,
            "answers": len(self.answers),
            "flags": flag_counts,
            "pronunciation_measured": False,
        }
        if self.session_store and sid:
            self.session_store.save_report(sid, report)
        self._ended = True
        return {"ok": True, "report": report}


# ---------------------------------------------------------------- schemas

def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": required, "additionalProperties": False}}}


TOOL_SCHEMAS = [
    _fn("get_questions", "Fetch interview questions by category and level.",
        {"category": {"type": "string"}, "level": {"type": "string"},
         "count": {"type": "integer"}}, []),
    _fn("save_answer", "Record the score (0-10) and a short note for an answer.",
        {"question_id": {"type": "string"}, "score": {"type": "number"},
         "note": {"type": "string"}}, ["question_id", "score", "note"]),
    _fn("flag_question", "Check whether an interview question is legal and unbiased.",
        {"question_text": {"type": "string"}}, ["question_text"]),
    _fn("get_persona", "Get a fixed simulator persona by role and seniority.",
        {"role": {"type": "string"}, "seniority": {"type": "string"}}, []),
    _fn("end_session", "Finish the session and build the final report.",
        {}, []),
]
