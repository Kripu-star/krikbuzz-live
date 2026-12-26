# Krikbuzz Live

A real-time cricket match centre. Follow a match ball by ball, predict the next over, chat with other fans, and ask questions that are answered only from the match's own data.

**Live:** https://13-127-169-119.sslip.io (the `demo` match never stops: a ball every 2.5 seconds)

[ARCHITECTURE.md](ARCHITECTURE.md) explains how it works and why. [AI_USAGE.md](AI_USAGE.md) says how AI was used to build it.

## What works

| Feature | Status | Where to look |
|---|---|---|
| Sign-up, login, fan and admin roles checked on the server | Done | `backend/app/auth.py`, `security.py` |
| Every ball stored; score, overs and run rate worked out from the balls | Done | `backend/app/scoring.py` |
| Live feed, with every missed ball replayed in order after a reconnect | Done | `backend/app/routes_live.py`, `live.py` |
| Two API copies kept in step through Redis | Done | `backend/app/live.py`, `compose.yaml` |
| Predict the next over; locked by the server; live leaderboard | Done | `backend/app/predictions.py` |
| Fan chat: 5 messages per 10 seconds, moderation returns 422 | Done | `backend/app/routes_chat.py`, `moderation.py` |
| One line of AI commentary per ball | Done | `backend/app/commentary.py` |
| Ask the match, with sources, refusing what the data can't answer | Done | `backend/app/ask.py`, `grounding.py` |
| AI summary of each innings, with three highlights | Done | `backend/app/summary.py` |
| Mobile layout, keyboard and screen reader basics, loading and error states | Done | `frontend/src` |
| Push notifications, offline scorecard, voice questions | Not built | |

### Known limits

- The AI runs on free plans. Commentary gets about 500 requests a day, roughly 80 minutes with someone watching. After that a backup model is tried, and if it is busy, fans see the plain description of each ball.
- The grounding check looks at numbers and player names. A wrong claim that contains neither could still get through. So could a player's own number used for the wrong thing, such as calling 12 balls 12 runs.
- Moderation can be wrong. In a 16-message test, one model blocked a harmless message because a name in it is also a Hindi insult.
- Everything runs on one small server. See "What breaks first" in ARCHITECTURE.md.

## Test logins

| Role | Email | Password |
|---|---|---|
| Fan | `fan@krikbuzz.test` | `5d65cffda551d40e` |
| Admin | `admin@krikbuzz.test` | `c592c4679433f6a0` |

These are demo accounts, shared on purpose. You can also create your own fan account on the site. An admin can bowl balls early:

```bash
curl -X POST https://13-127-169-119.sslip.io/api/matches/demo/simulate \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"balls": 6}'
```

## Run it yourself

You need Docker. This starts everything: the database, Redis, the simulator, the commentary writer, two API copies and the website.

```bash
cp .env.example .env    # then fill it in; each variable is explained in the file
docker compose up -d --build --wait
```

Open https://localhost. Your browser will warn you about the certificate, because Caddy makes its own for `localhost`. The two AI keys are optional: without them you get plain descriptions of each ball, chat uses only its word list, and Ask says it is busy.

To work on the website alone, against the live API:

```bash
cd frontend && npm install && npm run dev
```

## Tests

```bash
cd backend && ./run-tests.sh     # needs uv and a local Postgres install; uses a throwaway database
cd frontend && npm test
```

The backend tests run the real migrations on a real Postgres. AI models are replaced by pretend ones, so tests are free and repeatable.

To check a running site with 50 fans, a tenth of whom drop out and come back:

```bash
cd backend && uv run python scripts/load_test.py https://13-127-169-119.sslip.io
```

It fails if any fan misses a ball, gets one twice, or waits more than a second.

## API

| Method and path | Login | What it does |
|---|---|---|
| `GET /api/health` | | `{"status": "ok"}` |
| `POST /api/auth/signup`, `POST /api/auth/login` | | Returns `{token, user}` |
| `GET /api/auth/me` | Fan | Who the token belongs to |
| `GET /api/matches`, `GET /api/matches/:id` | | Scorecards |
| `GET /api/matches/:id/balls?since=<seq>` | | Every ball after `seq`, up to 5,000 at a time; `hasMore` says if there are more. `since=0` means a new fan, who gets the current game from its first ball |
| `WS /ws?matchId=<id>&since=<seq>` | | Missed balls, then live ones |
| `POST /api/matches/:id/predictions` | Fan | `{innings, over, bucket}`; bucket is `0-5`, `6-10` or `11+` |
| `GET /api/matches/:id/predictions` | Fan | Your own predictions |
| `GET /api/matches/:id/leaderboard` | | Top fans |
| `POST /api/matches/:id/chat` | Fan | `{text}` |
| `GET /api/matches/:id/chat` | | Recent messages |
| `GET /api/matches/:id/commentary` | | AI lines for the current game |
| `GET /api/matches/:id/summary` | | AI summary of the last finished innings |
| `POST /api/matches/:id/ask` | | `{question}` returns `{answer, answerable, sources}` |
| `POST /api/matches/:id/simulate` | Admin | Bowl 1 to 12 balls now |

## Deploy

One Ubuntu server with Docker. `deploy/server-setup.sh` prepares it once, and `deploy/deploy.sh` pulls the latest `main` and restarts what changed. Secrets live only in `.env` on the server.
