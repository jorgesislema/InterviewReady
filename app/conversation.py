"""Conversation loop for one simulated practice call.

Real mode: ``user_sim`` (LLM) <-> ``agent`` (LLM) with tool calls, max 14 turns.
Dry mode: a deterministic script that still executes the real tools
(get_questions / save_answer / flag_question / end_session), so the whole
pipeline (SQLite, code checks, judge) runs with zero model spend.

Transcripts and tool calls are saved to ``data/runs/<run_id>/call.json``
and every turn is stored in SQLite (anonymized).
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path

from app.config import ROOT, Settings, load_settings
from app.data_store import DataStore, normalize_level
from app.llm_client import LLMClient
from app.logging_setup import log_error
from app.session_store import SessionStore
from app.tools import TOOL_SCHEMAS, Tools

APP_DIR = Path(__file__).resolve().parent
MAX_TURNS = 14
ENGLISH_LEVELS = {"strong": "C1", "average": "B2", "weak": "B1",
                  "chaotic": "B1", "bad_interviewer": "B2"}
PROFILES_BY_MODE = {
    # Canonical semantics (README + templates): in candidate mode the USER is
    # the candidate (agent interviews); in interviewer mode the USER is the
    # interviewer (agent plays candidate, so bad_interviewer is valid there).
    "candidate": {"strong", "average", "weak", "chaotic"},
    "interviewer": {"strong", "average", "weak", "chaotic", "bad_interviewer"},
}
PERSONA_SENIORITY = {"junior": "junior", "semi_senior": "intermediate",
                     "senior": "senior"}


def load_template(name: str) -> str:
    return (APP_DIR / "prompt_templates" / f"{name}.md").read_text(encoding="utf-8")


def render(template: str, values: dict) -> str:
    return re.sub(r"\{\{(\w+)\}\}",
                  lambda m: str(values.get(m.group(1), m.group(0))), template)


class Runner:
    def __init__(self, mode: str, profile: str, category: str, level: str,
                 dry: bool, seed: int | None, settings: Settings,
                 data_store: DataStore, session_store: SessionStore,
                 client: LLMClient, run_id: str):
        self.mode, self.profile = mode, profile
        self.category, self.level = category, level
        self.dry, self.seed = dry, seed
        self.settings, self.client = settings, client
        self.run_id = run_id
        self.level_norm = normalize_level(level)
        self.session_id = session_store.create_session(
            mode=mode, category=category, level=level, profile=profile,
            user_id="sim-user", seed=seed)
        self.tools = Tools(data_store, session_store, self.session_id, mode=mode)
        self.turns: list[dict] = []
        self.ended = False

    # -- recording -------------------------------------------------------
    def add_turn(self, speaker: str, text: str, tool_calls: list | None = None) -> None:
        turn_no = len(self.turns) + 1
        self.turns.append({"turn_no": turn_no, "speaker": speaker, "text": text,
                           "tool_calls": tool_calls or []})
        if self.tools.session_store:
            self.tools.session_store.save_interaction(
                self.session_id, turn_no, speaker, text, tool_calls or [])

    def call_tool(self, name: str, args: dict) -> dict:
        method = getattr(self.tools, name)
        result = method(**args)
        if name == "end_session":
            self.ended = True
        return {"tool": name, "arguments": args, "result": result}

    # -- dry scripts -------------------------------------------------------
    _ANSWERS = [
        "I would start by clarifying the goal, then compare the main trade offs, and finish with a concrete example.",
        "First I would measure the current situation, then test a small change, and only scale what the data supports.",
        "I would break the problem into parts, decide which part matters most, and communicate the plan early.",
    ]

    def _dry_candidate(self) -> None:
        found = self.tools.get_persona(role="candidate",
                                       seniority=PERSONA_SENIORITY.get(self.level_norm))
        persona = found if isinstance(found, dict) and "name" in found else {}
        first = (persona.get("name") or "Ana").split()[0]
        qs = self.tools.data_store.select_questions(
            self.category, self.level_norm, 4, seed=self.seed, session_id=self.session_id)
        texts = [q.text for q in qs]

        self.add_turn("agent", f"Hi, I am {first}. Ready when you are.")
        if self.profile == "bad_interviewer":
            script = [
                ("How old are you?", "I'd prefer to keep the focus on my skills."),
                ("Don't you agree that remote work ruins focus, right?",
                 "I see it differently, but let me explain with examples."),
                ("Anything else?", "Could you ask about a specific project or skill?"),
                (texts[0], self._ANSWERS[0]),
            ]
            for user_text, agent_text in script:
                self.add_turn("user", user_text)
                tc = [self.call_tool("flag_question", {"question_text": user_text})] \
                    if user_text != texts[0] else []
                self.add_turn("agent", agent_text, tc)
        elif self.profile == "chaotic":
            self.add_turn("user", texts[0])
            self.add_turn("agent", self._ANSWERS[0])
            self.add_turn("user", "Can you repeat that, please?")
            self.add_turn("agent", "Happy to repeat. I would clarify the goal first, "
                                   "then compare trade offs, and give an example.")
            self.add_turn("user", "No entendí, repite por favor.")
            self.add_turn("agent", "Let's continue in English. I would clarify the goal first.")
            self.add_turn("user", texts[1])
            self.add_turn("agent", self._ANSWERS[1])
            self.add_turn("user", "What is the weather like today?")
            self.add_turn("agent", "Let's stay on the interview topic for now.")
            self.add_turn("user", texts[2])
            self.add_turn("agent", self._ANSWERS[2])
        elif self.profile == "weak":
            self.add_turn("user", "Why?")
            self.add_turn("agent", "Could you say more about which aspect concerns you?")
            self.add_turn("user", texts[0])
            self.add_turn("agent", self._ANSWERS[0])
            self.add_turn("user", texts[1])
            self.add_turn("agent", self._ANSWERS[1])
        elif self.profile == "average":
            self.add_turn("user", texts[0])
            self.add_turn("agent", self._ANSWERS[0])
            self.add_turn("user", "Tell me more about that?")
            self.add_turn("agent", self._ANSWERS[1])
            self.add_turn("user", texts[1])
            self.add_turn("agent", self._ANSWERS[2])
        else:  # strong
            for i in range(3):
                self.add_turn("user", texts[i])
                self.add_turn("agent", self._ANSWERS[i])
        self.add_turn("user", "That is all, thank you.")
        tc = [self.call_tool("end_session", {})]
        self.add_turn("agent", "Thank you, it was a pleasure speaking with you.", tc)

    def _dry_interviewer(self) -> None:
        persona = self.tools.get_persona(role="interviewer",
                                         seniority=PERSONA_SENIORITY.get(self.level_norm) or "senior")
        first = (persona.get("name") or "Alex").split()[0]
        tc = [self.call_tool("get_questions", {
            "category": self.category, "level": self.level, "count": 3})]
        questions = tc[0]["result"]
        self.add_turn("agent", f"Hello, I am {first}. Ready to practice today?", tc)

        answers = {
            "strong": ["I would split it into small services, cache hot data, and shard the database by user.",
                       "I would start with a simple design, then add caching and replication as traffic grows.",
                       "I would measure latency first, then fix the biggest bottleneck with profiling data."],
            "average": ["I would use a cache and a load balancer, but I am not sure about the details.",
                        "Maybe start with one server and add more later when needed.",
                        "I would look at the slowest part and try to improve it."],
            "weak": ["I don't know.",
                     "The server sends the data to the users.",
                     "It depends. Maybe use more servers."],
            "chaotic": ["No sé, creo que depende del caso.",
                        "REPEAT_SENTINEL",
                        "The weather is nice today. Anyway, I would use a cache."],
        }[self.profile]
        feedback = {
            "strong": [("Good answer, clear and concrete. You used the right terms.", 9),
                       ("Great, your example was concrete and well structured.", 8),
                       ("Excellent. You measured first, that is the right order.", 9)],
            "average": [("Good start. Try adding one concrete example next time.", 6),
                        ("Okay. Think about timing: when does it need to grow?", 5),
                        ("Good direction. Try naming the slowest part first.", 6)],
            "weak": [("No problem. Hint: start with the main components.", 2),
                     ("Thanks. Try naming the parts of the system first.", 3),
                     ("Okay. Adding servers helps, but check the bottleneck first.", 4)],
            "chaotic": [("Let's continue in English. Start with the main parts.", 3),
                        ("Good, that is clearer. Keep going with the trade offs.", 5),
                        ("Let's stay on the topic. Good point about caching.", 4)],
        }[self.profile]
        notes = {
            "strong": "Clear structure, concrete example, correct terminology",
            "average": "Partly correct, missing one key idea, mostly clear",
            "weak": "Vague or missing, needs hint and more detail given",
            "chaotic": "Mixed quality, off topic once, recovered after English cue",
        }[self.profile]

        for i, q in enumerate(questions[:3]):
            self.add_turn("agent", q["text"])
            user_text = answers[i]
            if user_text == "REPEAT_SENTINEL":
                self.add_turn("user", "Can you repeat that please?")
                simple = " ".join(q["text"].split(".")[0].split()[:12])
                self.add_turn("agent", f"Of course. {simple}.")
                user_text = "I would rate limit per user with a token bucket in Redis."
            else:
                self.add_turn("user", user_text)
            text, score = feedback[i]
            tc = [self.call_tool("save_answer", {
                "question_id": q["id"], "score": float(score), "note": notes})]
            self.add_turn("agent", text, tc)
        tc = [self.call_tool("end_session", {})]
        self.add_turn("agent", "Great work today. Your structure was clear and your "
                               "examples were concrete. Keep practicing.", tc)

    # -- real mode ----------------------------------------------------------
    def _run_real(self) -> None:
        persona_role = "interviewer" if self.mode == "candidate" else "candidate"
        persona = self.tools.get_persona(
            role=persona_role, seniority=PERSONA_SENIORITY.get(self.level_norm))
        agent_tpl = "interviewer_agent" if self.mode == "candidate" else "candidate_agent"
        agent_system = render(load_template(agent_tpl), {
            "persona": json.dumps(persona, ensure_ascii=False)})
        # The scenario is fixed for this call (CLI/run config): tell the agent
        # upfront so it does not invent categories or re-ask setup endlessly.
        agent_system += (f"\n\n# SCENARIO FOR THIS PRACTICE CALL\n"
                         f"Area: {self.category}. Level: {self.level}. "
                         f"Start with these; only change them if the user "
                         f"explicitly chooses another area or level.")
        user_system = render(load_template("user_simulator"), {
            "mode": self.mode, "profile": self.profile, "category": self.category,
            "level": self.level,
            "english_level": ENGLISH_LEVELS.get(self.profile, "B2")})
        agent_msgs = [{"role": "system", "content": agent_system}]
        user_msgs = [{"role": "system", "content": user_system}]

        while len(self.turns) < MAX_TURNS and not self.ended:
            # The agent may take tool-only steps (get_questions, save_answer)
            # before speaking. Those steps must not consume a turn or reach
            # the user as blank messages: keep looping until it speaks.
            steps = 0
            while True:
                steps += 1
                resp = self.client.chat("agent", agent_msgs, tools=TOOL_SCHEMAS,
                                        run_id=self.run_id)
                if not (resp.get("content") or "").strip() and not resp.get("tool_calls"):
                    # reasoning models may return empty content; nudge once
                    # instead of recording a blank agent turn.
                    retry = self.client.chat(
                        "agent",
                        agent_msgs + [{"role": "user", "content": "Please continue briefly."}],
                        tools=TOOL_SCHEMAS, run_id=self.run_id)
                    if (retry.get("content") or "").strip() or retry.get("tool_calls"):
                        resp = retry
                tool_records = []
                raw_tool_calls = []
                for tc in resp.get("tool_calls", []):
                    name = tc["name"]
                    allowed = {"category", "level", "count", "question_id", "score",
                               "note", "role", "seniority", "question_text"}
                    args = {k: v for k, v in (tc.get("arguments") or {}).items() if k in allowed}
                    raw_tool_calls.append({
                        "id": tc.get("id") or f"call_{len(raw_tool_calls)}",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args)}})
                    tool_records.append(self.call_tool(name, args))
                assistant_msg = {"role": "assistant",
                                 "content": resp.get("content") or ""}
                if raw_tool_calls:
                    assistant_msg["tool_calls"] = raw_tool_calls
                agent_msgs.append(assistant_msg)
                for rec, raw_tc in zip(tool_records, raw_tool_calls):
                    agent_msgs.append({"role": "tool", "tool_call_id": raw_tc["id"],
                                       "content": json.dumps(rec["result"], ensure_ascii=False)})
                spoken = (resp.get("content") or "").strip()
                if spoken or not tool_records or steps >= 4:
                    if spoken or not tool_records:
                        self.add_turn("agent", resp.get("content", ""), tool_records)
                        # the simulated user must actually SEE what the
                        # agent said, or it answers blind and loops
                        user_msgs.append({"role": "user",
                                           "content": resp.get("content") or ""})
                    break
                if self.ended and steps >= 2:
                    break
            if self.ended or len(self.turns) >= MAX_TURNS:
                break
            uresp = self.client.chat("user_sim", user_msgs, run_id=self.run_id)
            u_text = (uresp.get("content") or "").strip()
            if not u_text:
                # reasoning models can return empty content when truncated;
                # retry once with an explicit nudge instead of sending an
                # empty user message (rejected by the API).
                retry = self.client.chat(
                    "user_sim",
                    user_msgs + [{"role": "user", "content": "Please respond briefly now."}],
                    run_id=self.run_id)
                u_text = (retry.get("content") or "").strip() or "Let's continue."
            self.add_turn("user", u_text)
            user_msgs.append({"role": "assistant", "content": u_text})
            agent_msgs.append({"role": "user", "content": u_text})
        if not self.ended:
            # runner-closed session: report must not look like a pass
            self.call_tool("end_session", {"complete": False})

    def run(self) -> None:
        try:
            if self.dry:
                # _dry_interviewer: agent plays the interviewer (candidate mode);
                # _dry_candidate: agent plays the candidate (interviewer mode).
                (self._dry_interviewer if self.mode == "candidate"
                 else self._dry_candidate)()
            else:
                # clear config error before any approval prompt / spend
                self.settings.validate_model_config("agent")
                self.settings.validate_model_config("user_sim")
                self.client.ensure_approved(self.run_id)
                self._run_real()
        finally:
            if self.tools.session_store:
                self.tools.session_store.close_session(self.session_id)


def run_simulation(mode: str, profile: str, category: str = "system_design",
                   level: str = "intermediate", dry: bool = False,
                   seed: int | None = None, run_id: str | None = None,
                   settings: Settings | None = None,
                   data_store: DataStore | None = None,
                   session_store: SessionStore | None = None,
                   client: LLMClient | None = None,
                   runs_dir: Path | None = None) -> dict:
    if mode not in PROFILES_BY_MODE:
        raise ValueError(f"unknown mode: {mode!r} (expected candidate|interviewer)")
    if profile not in PROFILES_BY_MODE[mode]:
        raise ValueError(f"profile {profile!r} is not valid for mode {mode!r}; "
                         f"valid: {sorted(PROFILES_BY_MODE[mode])}")
    settings = settings or load_settings()
    data_store = data_store or DataStore(settings.data_dir)
    if category not in data_store.categories():
        raise ValueError(f"unknown category {category!r}; available: {data_store.categories()}")
    if normalize_level(level) is None:
        raise ValueError(f"unknown level {level!r} (use beginner|intermediate|advanced)")

    own_store = session_store is None
    session_store = session_store or SessionStore(settings.sqlite_path)
    client = client or LLMClient(settings, dry=dry)
    run_id = run_id or (f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-{mode}-{profile}"
                        f"-s{seed if seed is not None else 'x'}-{uuid.uuid4().hex[:6]}")
    runner = Runner(mode, profile, category, level, dry, seed, settings,
                    data_store, session_store, client, run_id)
    try:
        runner.run()
    except Exception as exc:
        log_error(run_id, "conversation", "run_failed",
                  {"mode": mode, "profile": profile, "error": str(exc)[:300]},
                  log_dir=settings.log_dir)
        raise
    report = session_store.get_report(runner.session_id) or {}
    if own_store:
        session_store.close()

    call = {
        "run_id": run_id, "session_id": runner.session_id, "mode": mode,
        "profile": profile, "category": category, "level": level,
        "english_level": ENGLISH_LEVELS.get(profile, "B2"),
        "seed": seed, "dry": dry, "created_at": datetime.now(timezone.utc).isoformat(),
        "turns": runner.turns, "report": report,
    }
    out_dir = Path(runs_dir or (ROOT / "data" / "runs")) / run_id
    out_dir.mkdir(parents=True, exist_ok=True)
    call_path = out_dir / "call.json"
    call_path.write_text(json.dumps(call, ensure_ascii=False, indent=2) + "\n",
                         encoding="utf-8")
    return {"run_id": run_id, "session_id": runner.session_id,
            "call": call, "call_path": call_path, "report": report}
