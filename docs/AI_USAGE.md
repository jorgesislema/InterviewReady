# AI Usage

Short public summary. Detailed prompts, logs and traceability notes are kept private.

| Where | AI used | Purpose |
|---|---|---|
| Design and prompts | Kiro (AI assistant) | Planning, writing prompts, reviewing results |
| Code | A coding AI agent, reviewed by a separate verifier agent | Writing and testing scripts |
| Simulator: agent | SenseNova | Plays the interviewer or the candidate |
| Simulator: user | SenseNova | Plays a test user with different quality profiles |
| Simulator: judge | SenseNova | Grades each call; code checks verify counts and format |

What is NOT done by AI: question flagging for illegal topics uses fixed rules in code. Word counts, formats and scores are computed by code.
Data: questions come from a curated set. Raw source files are not published.
