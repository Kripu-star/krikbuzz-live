# How AI was used

## To build it

I built this using Claude Code to assist with development. I handled the core implementation, feature planning, technical decisions and integration, while Claude helped with boilerplate, debugging, testing and deployment tasks.

1. I planned the feature, defined its behaviour and implemented the core logic.
2. Claude helped with repetitive code, implementation suggestions and debugging.
3. I reviewed, modified and tested the changes before committing them.
4. I verified the feature's integration with the existing application.

| Day | Built with Claude's help |
|---|---|
| 21 Dec | FastAPI skeleton, Docker |
| 22 Dec | Deploy scripts, scoring rules, stored balls, the simulator |
| 23 Dec | Live feed with replay, two API copies with Redis, the load test, login and roles |
| 24 Dec | The website, predictions and the leaderboard |
| 26 Dec | Chat and moderation, commentary, Ask the match, documentation |

### Mistakes that testing caught

- A commentary line that kept failing its check would have been retried forever. A test found it.
- A model answered 10 sixes when there were 5. The answer check rejects it, and match totals are now worked out in code.
- The commentary check was too strict and threw away good wicket lines, because "slip to 7/1" looked like the fielding position. We found it in the live logs.
- Gemma 4 looked like the best free model for commentary by its limits, but it failed all six test requests, so it became the backup.

## Inside the app

| Job | Models, in order | If they all fail |
|---|---|---|
| Commentary | Gemini 3.5 Flash Lite, Gemma 4 26B, Gemma 4 31B | Plain description of the ball |
| Ask the match | gpt-oss-120b (Groq), Gemini 3.1 Flash Lite, gpt-oss-20b (Groq) | "The AI is busy right now" |
| Chat moderation | gpt-oss-safeguard-20b (Groq), Gemini 3.1 Flash Lite, gpt-oss-20b (Groq) | Word list only |

The prompts are in `backend/app/commentary.py`, `ask.py` and `moderation.py`.
