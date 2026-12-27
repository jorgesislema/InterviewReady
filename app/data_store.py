"""Load and validate the curated question bank (JSON files in DATA_DIR).

The PROMPTS.md spec assumed fields ``text``, ``keywords``, ``ideal_answer``
and levels beginner/intermediate/advanced. The real files differ
(``en.question``, ``en.answer``, ``en.key_points``, levels
junior/semi_senior/senior). Per instructions the files are NOT changed;
this module adapts to the real schema and documents the mapping:

    text          <- en.question
    ideal_answer  <- en.answer
    keywords      <- en.key_points
    difficulty    <- level (junior|semi_senior|senior)

Level aliases accepted on input: beginner=junior, intermediate=semi_senior,
advanced=senior.
"""

from __future__ import annotations

import json
import random
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

LEVELS = {"junior", "semi_senior", "senior"}
LEVEL_ALIASES = {
    "beginner": "junior",
    "intermediate": "semi_senior",
    "advanced": "senior",
    "junior": "junior",
    "semi_senior": "semi_senior",
    "semi-senior": "semi_senior",
    "senior": "senior",
}


def normalize_level(level: str | None) -> str | None:
    if level is None:
        return None
    return LEVEL_ALIASES.get(level.strip().lower())


@dataclass
class Question:
    id: str
    slug: str
    category: str
    level: str | None
    text: str
    ideal_answer: str | None
    keywords: list[str] = field(default_factory=list)
    companies: list[str] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)
    lang: dict | None = None  # 'es' block when present (curated files)
    source: str = ""

    @property
    def difficulty(self) -> str | None:
        return self.level

    def to_tool_dict(self) -> dict:
        return {
            "id": self.id,
            "text": self.text,
            "keywords": self.keywords,
            "ideal_answer": self.ideal_answer,
            "difficulty": self.difficulty,
        }


def _adapt(raw: dict) -> Question:
    en = raw.get("en") or {}
    return Question(
        id=raw.get("id", ""),
        slug=raw.get("slug", ""),
        category=raw.get("category", ""),
        level=raw.get("level"),
        text=(en.get("question") or "").strip(),
        ideal_answer=(en.get("answer") or "").strip() or None,
        keywords=list(en.get("key_points") or []),
        companies=list(raw.get("companies") or []),
        tags=list(raw.get("tags") or []),
        lang=raw.get("es"),
        source=raw.get("source", ""),
    )


def validate_question(q: Question) -> list[str]:
    """Return a list of validation issues (empty = valid)."""
    issues = []
    if not q.text:
        issues.append("missing_text")
    if q.level not in LEVELS:
        issues.append(f"invalid_level:{q.level}")
    if len(q.keywords) < 3:
        issues.append(f"keywords_lt_3:{len(q.keywords)}")
    if not q.ideal_answer or len(q.ideal_answer.split()) < 20:
        issues.append("ideal_answer_lt_20_words")
    if not q.id:
        issues.append("missing_id")
    if not q.category:
        issues.append("missing_category")
    return issues


class DataStore:
    """All curated questions loaded once into memory."""

    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.questions: list[Question] = []
        self._by_id: dict[str, Question] = {}
        self._used_by_session: dict[str, set[str]] = {}
        self.load()

    def load(self) -> None:
        self.questions = []
        for path in sorted(self.data_dir.glob("*.json")):
            for raw in json.loads(path.read_text(encoding="utf-8")):
                q = _adapt(raw)
                self.questions.append(q)
                if q.id:
                    self._by_id[q.id] = q

    # -- queries ---------------------------------------------------------
    def __len__(self) -> int:
        return len(self.questions)

    def get_by_id(self, qid: str) -> Question | None:
        return self._by_id.get(qid)

    def categories(self) -> list[str]:
        return sorted({q.category for q in self.questions})

    def filter_questions(self, category: str | None = None,
                         level: str | None = None) -> list[Question]:
        lvl = normalize_level(level)
        cat = category.strip().lower().replace(" ", "_").replace("-", "_") \
            if category else None
        return [q for q in self.questions
                if (cat is None or q.category == cat)
                and (lvl is None or q.level == lvl)]

    def select_questions(self, category: str | None = None,
                         level: str | None = None, count: int = 5,
                         seed: int | None = None,
                         session_id: str | None = None) -> list[Question]:
        """Filter, shuffle (optional seed) and draw N without repeating
        within the same session."""
        pool = self.filter_questions(category, level)
        used = self._used_by_session.setdefault(session_id or "", set())
        fresh = [q for q in pool if q.id not in used]
        if len(fresh) < count:  # allow repeats only when pool is exhausted
            fresh = pool
        rng = random.Random(seed)
        rng.shuffle(fresh)
        chosen = fresh[:count]
        used.update(q.id for q in chosen)
        return chosen

    def reset_session(self, session_id: str) -> None:
        self._used_by_session.pop(session_id, None)

    # -- reporting -------------------------------------------------------
    def validation_report(self) -> dict:
        issues: Counter[str] = Counter()
        invalid = 0
        seen_texts: Counter[str] = Counter()
        for q in self.questions:
            seen_texts[q.text.strip().lower()] += 1
            q_issues = validate_question(q)
            if q_issues:
                invalid += 1
                issues.update(q_issues)
        duplicates = sum(1 for t, c in seen_texts.items() if t and c > 1)
        return {
            "total": len(self.questions),
            "by_category": dict(Counter(q.category for q in self.questions)),
            "by_level": dict(Counter(str(q.level) for q in self.questions)),
            "validation": {
                "valid": len(self.questions) - invalid,
                "invalid": invalid,
                "issues": dict(issues),
                "exact_duplicate_texts": duplicates,
            },
        }

    def write_data_report(self, path: Path) -> dict:
        report = self.validation_report()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        return report
