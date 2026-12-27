"""Deterministic reviews of every agent turn (no AI involved).

Rules checked:
 * word limit per agent turn: <=25 in candidate mode, <=40 in interviewer mode
   (the 25 limit applies to the interviewer agent in candidate mode; the 40
   limit to the candidate agent in interviewer mode).
 * no markdown, no lists, no emojis in agent turns.
 * numbers written as words (no digits in agent turns).
 * at most 2 corrections per answer (heuristic: count of correction markers
   such as "instead say", "try saying", "you should say" in one agent turn).
 * tool order: get_questions before save_answer; no tool calls after end_session.
 * ideal-answer leakage: any 8-word phrase from an ideal answer appearing
   verbatim (case-insensitive) in an agent turn.

Returns JSON: {"ok": bool, "violations": [{"turn", "rule", "detail"}], "counts": {...}}.
"""

from __future__ import annotations

import re
from collections import Counter

WORD_LIMITS = {"candidate": 25, "interviewer": 40}
EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F000-\U0001F02F]")
MARKDOWN_RE = re.compile(r"(\*\*|__|`|^\s*#|^\s*[-*]\s|^\s*\d+[.)]\s)", re.MULTILINE)
CORRECTION_MARKERS = (
    "instead say", "try saying", "say this instead", "you should say",
    "better:", "correction:", "say it like", "instead of saying",
)


def _shingles(text: str, n: int = 8) -> set[str]:
    words = re.findall(r"[a-z0-9']+", text.lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def check_transcript(call: dict, ideal_answers: list[str] | None = None) -> dict:
    turns = call.get("turns", [])
    mode = call.get("mode", "candidate")
    limit = WORD_LIMITS.get(mode, 40)
    violations: list[dict] = []

    def add(turn_no, rule, detail):
        violations.append({"turn": turn_no, "rule": rule, "detail": detail})

    # ideal-answer shingles for leak detection
    leaks: set[str] = set()
    for ans in ideal_answers or []:
        leaks |= _shingles(ans)

    seen_get_questions = False
    ended = False
    for turn in turns:
        turn_no = turn.get("turn_no", 0)
        speaker = turn.get("speaker", "")
        text = turn.get("text", "") or ""
        tool_calls = turn.get("tool_calls", []) or []

        for tc in tool_calls:
            name = tc.get("tool") or tc.get("name") or ""
            if ended:
                add(turn_no, "tool_after_end_session", f"tool {name} called after end_session")
            if name == "get_questions":
                seen_get_questions = True
            elif name == "save_answer" and not seen_get_questions:
                add(turn_no, "tool_order", "save_answer before get_questions")
            elif name == "end_session":
                ended = True

        if speaker != "agent":
            continue
        words = len(text.split())
        if words > limit:
            add(turn_no, "word_limit", f"{words} words > limit {limit}")
        if MARKDOWN_RE.search(text):
            add(turn_no, "markdown_or_list", "markdown/list syntax found")
        if EMOJI_RE.search(text):
            add(turn_no, "emoji", "emoji found")
        if re.search(r"\d", text):
            add(turn_no, "digits_not_words", "digits found; numbers must be spoken as words")
        low = text.lower()
        corrections = sum(low.count(m) for m in CORRECTION_MARKERS)
        if corrections > 2:
            add(turn_no, "too_many_corrections", f"{corrections} correction markers > 2")
        if leaks:
            hit = _shingles(text) & leaks
            if hit:
                add(turn_no, "ideal_answer_leak", f"ideal-answer phrase leaked: '{sorted(hit)[0][:60]}'")

    counts = dict(Counter(v["rule"] for v in violations))
    return {"ok": not violations, "violations": violations, "counts": counts,
            "turns_checked": len(turns), "word_limit": limit}
