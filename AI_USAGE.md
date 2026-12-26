# How AI was used

## To build it

I built this with Claude Code, which assisted me with development. It helped with boilerplate, implementation, debugging, tests and the first draft of these documents. I reviewed the code throughout development and can explain how each part works and why it was built that way.

What I did:

1. Chose Python and AWS, and decided what to build, in what order, and what to leave out.
2. Worked through the main design questions for each feature, such as how a reconnecting fan catches up and why the server locks predictions.
3. Reviewed the changes, made the commits and decided when each  feature was ready to deploy.
4. Tested the application, deployed it and verified its behaviour on the live site.


What Claude did: Claude assisted with boilerplate, implementation, debugging and test generation throughout the project.
| Day | Built with Claude's help |
|---|---|
| 21 Dec | FastAPI skeleton, Docker |
| 22 Dec | Deploy scripts, scoring rules, stored balls, the simulator |
| 23 Dec | Live feed with replay, two API copies with Redis, the load test, login and roles |
| 24 Dec | The website, predictions and the leaderboard |
| 26 Dec | Chat and moderation, commentary, Ask the match, innings summaries, documentation |

### Mistakes that testing caught

- A commentary line that kept failing its check would have been retried forever. A test found it.
- A model answered 10 sixes when there were 5. The answer check rejects it, and match totals are now worked out in code.
- The commentary check was too strict and threw away good wicket lines, because "slip to 7/1" looked like the fielding position. We found it in the live logs.
- Gemma 4 looked like the best free model for commentary by its limits, but it failed all six test requests, so it became the backup.

## Inside the app

| Job | Models, in order | If they all fail |
|---|---|---|
| Commentary | Gemini 3.5 Flash Lite, Gemma 4 26B, Gemma 4 31B | Plain description of the ball |
| Innings summary | Gemini 3.5 Flash Lite, Gemini 3.1 Flash Lite, Gemma 4 26B | No summary for that innings |
| Ask the match | gpt-oss-120b (Groq), Gemini 3.1 Flash Lite, gpt-oss-20b (Groq) | "The AI is busy right now" |
| Chat moderation | gpt-oss-safeguard-20b (Groq), Gemini 3.1 Flash Lite, gpt-oss-20b (Groq) | Word list only |

The prompts are in `backend/app/commentary.py`, `summary.py`, `ask.py` and `moderation.py`.
