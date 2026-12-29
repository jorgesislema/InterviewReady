# InterviewReady

Practice job interviews by phone call. Built for the Twilio Voice AI Hackathon.

Two modes, one voice agent:

- **Candidate mode:** the AI interviews you. You get short spoken feedback.
- **Interviewer mode:** the AI plays a candidate. You practice asking good, legal, unbiased questions.

Today the project ships a **text simulator** of the phone call (no Twilio yet):
a simulated user (AI) talks to the agent (AI) through the same tools, limits
and prompts the phone version will use. Every turn is checked by code
(word limits, format, tool order, leaks) and graded by a separate judge.
The Twilio voice adapter is phase 2, once the hackathon credit is granted.

## Quickstart — the simulator (3 commands)

```bash
pip install -r requirements.txt

# 1) One dry run (scripted, zero model spend):
python run_sim.py --mode candidate --profile weak --category system_design --level intermediate --dry --seed 1

# 2) Full dry suite: modes x valid profiles, one category:
python run_sim.py --suite --dry --category system_design --level intermediate --seed 1

# 3) All tests:
python -m pytest -q
```

Output per run lands in `data/runs/<run_id>/` (`call.json`, `code_checks.json`,
`judge.json`); the suite table is written to `runs/summary.md`. Sessions are
stored in SQLite (`data/runs/interviewready.sqlite`). Real model mode needs a
filled `.env` (copy `.env.example`) and typing `approved` before the run;
per-run and total call caps are enforced in code.

### Twilio adapter (phase 2, thin)

```bash
uvicorn app.twilio_adapter:app --port 8000
```

Endpoints: `GET /health`, `POST /voice` (Twilio webhook; answers 503 until
the hackathon credit/credentials are configured, then returns Conversation
Relay TwiML), `WS /twilio/relay` (stub until the credit lands), and
`POST /preview-call` (dry preview through the same conversation runner;
real model calls are refused here and must use the CLI approval flow).

### Web page

```bash
python -m app.server --dry   # http://127.0.0.1:8000
```

One page (English, mobile-first): big tap-to-call number, a dry browser
chat through the same conversation runner with short feedback, an optional
"Call me" outbound callback (off by default; strict per-number and daily
limits), and a browser-calling section (off by default) that mints a
10-minute Twilio Voice AccessToken server-side when enabled. Screenshots
at 360/768/1280 px live in `docs/screenshots/`.

Since P15 the page is a full redesign (design tokens, own Inter font and
SVG logo, auto light/dark, animated conversation mock-up from a real
session, selectable category cards, score bars, plans marked
"coming soon", strings in `app/static/i18n/en.json`). The team console at
`/lab` (only when `LAB_TOKEN` is set) runs the simulator with a Dry/Real
approval step, transcript + Tools/Code-checks/Judge tabs, suite runs,
history with side-by-side comparison, Markdown/JSON export and the
model-call budget meter. New screenshots: `docs/screenshots/p15-*.png`.

## Dry suite results (last verified run)

Category `system_design`, level `intermediate`, seed 1. Dry mode is scripted
and spends nothing; these numbers verify the pipeline, not model quality.

| Mode | Profile | Verdict | Code violations |
|---|---|---|---|
| candidate | strong | pass | 0 |
| candidate | average | pass | 0 |
| candidate | weak | pass | 0 |
| candidate | chaotic | pass | 0 |
| candidate | bad_interviewer | pass | 0 |
| interviewer | strong | pass | 0 |
| interviewer | average | pass | 0 |
| interviewer | weak | pass | 0 |
| interviewer | chaotic | pass | 0 |

**9/9 passed.** Flags on the hand-written test lists: 10/10 illegal phrases
caught, 10/10 normal phrases cleared. Question bank validation: 161/161
curated questions valid (12 categories; 44 junior, 53 semi-senior, 64 senior).

## First real run (2026-12-27)

One live candidate/weak run against SenseNova (`sensenova-6.8-flash-lite`)
was executed with the user's approval. The first attempt exposed an
inverted mode mapping in the runner code (both sides acted as candidates,
4 word-limit violations, judge returned empty content). After fixing the
mapping in code — prompt templates were not touched — a second approved
run completed with **judge verdict pass and 0 code violations**, although
the session itself stayed incomplete (the agent never got to ask a
question within 14 turns; the report honestly records
`complete: false`). Findings are logged for the prompt-tuning phase
(`docs/trazabilidad/T09_primera_corrida_real.md`, `T11_alineacion_modos.md`).
Dry suite: 9/9 pass.

After targeted prompt tuning (ask setup once, use scenario defaults,
stricter judge) and fixing the simulated user's history wiring, a further
approved live run completed a real Q&A flow — rate limiter, CDN and
SQL/NoSQL questions answered with honest scoring (4/5/6), one minor
25-word breach, judge **pass** after trimming its payload. The session
still hits the 14-turn cap (`complete: false`). See
`docs/trazabilidad/T12_afinar_prompts.md`.

## Data

See `data/database/README.md`. Questions are plain JSON files — no database
server needed. 161 curated bilingual (EN/ES) questions across 12 categories
(programming, statistics, data analysis, AI/ML, AI security, DevOps/SRE,
cloud, product management, system design, cybersecurity, frontend,
behavioral), plus 4,494 imported English questions pending translation.
Raw source files are not published (third-party licenses not yet reviewed).

## Honest limits

- Text simulator first; the Twilio webhook/relay adapter exists but live
  voice needs the hackathon credit (no number yet).
- `--dry` runs are scripted; quality numbers for the real model land with P09.
- Pronunciation is not scored: it cannot be measured from text.
- Legality of interview questions is decided by fixed code rules, never by the model.
- Real runs need the SenseNova endpoint/model names in `.env` plus explicit `approved`.

## How AI is used

See `docs/AI_USAGE.md`. In short: an agent plays the interviewer/candidate, a
second simulated user plays the human, a judge grades the agent, and plain
code verifies counts, formats, caps and legality.

## Team

Built by a Latin American developer. Work in progress, commits show the real history.
