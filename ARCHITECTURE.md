# Architecture

```mermaid
flowchart LR
  Fan[Fan's browser<br>React] <-->|HTTPS and WebSocket| Caddy
  Caddy --> API1[API copy 1]
  Caddy --> API2[API copy 2]
  Sim[Simulator] -->|1. save ball| PG[(Postgres)]
  Sim -->|2. announce| Redis((Redis))
  Redis --> API1
  Redis --> API2
  API1 <--> PG
  API2 <--> PG
  Com[Commentary writer] <-->|balls in, lines out| PG
  Com -->|announce lines| Redis
  Com --> AI[Gemini / Groq]
  API1 --> AI
  API2 --> AI
```

Everything runs in Docker Compose on one server. The simulator, the commentary writer and the API are the same Python image started with different commands.

- **Postgres is the truth.** Redis only passes messages on. If Redis loses one, the ball is still in Postgres.
- **Only the simulator bowls.** A Postgres advisory lock makes sure there is one. An admin's `simulate` leaves it a note in Redis, because two writers would fight over the next `seq`.
- **A restart loses nothing.** The simulator rebuilds the game by replaying its stored balls.

## Data model

| Table | Key | Notes |
|---|---|---|
| `matches` | `id` | `demo` loops forever |
| `balls` | `(match_id, seq)` | Only ever added to. Also holds the score after each ball |
| `users` | `id`, unique `email` | bcrypt password hash, role `fan` or `admin` |
| `predictions` | `id` | Unique on `(match, game, innings, over, user)`: one per fan per over |
| `chat_messages` | `id` | Only messages that passed moderation |
| `commentary` | `(match_id, seq)` | The AI's line, kept apart from the ball |
| `innings_summaries` | `(match_id, game, innings)` | The AI's sentence and three highlights: one per innings |

`seq` never goes back, while `game` counts 1, 2, 3 as the demo match loops. The primary key on `balls` does two jobs: Postgres refuses a repeated `seq`, and "every ball after N" is a quick range read.

## How a reconnecting fan gets missed balls

The browser remembers the last `seq` it received and reconnects with `since=<seq>`. The server then:

1. Adds the fan to the live list first. New balls start collecting in that fan's own queue.
2. Reads every ball after `since` from Postgres and sends them in order.
3. Sends the queue, skipping any ball the replay already sent.

Joining before reading matters. The other way round, a ball bowled between the two steps would be in neither place. If a live ball ever jumps ahead (Redis was down, say), the server sees the gap in `seq` and fills it from Postgres.

Each fan's queue holds 256 messages. A fan who falls further behind is disconnected and catches up by reconnecting, so one slow phone can't fill the server's memory or delay anyone else.

## How predictions stay fair

The server decides when an over is locked, never the phone. Saving a prediction takes a shared lock on the match row, and saving a ball takes an exclusive one. No ball can slip in between "has this over started?" and "save the guess". Points are given in the same transaction as the over's last ball, so a crash can't leave an over unscored or score it twice.

## How the AI is kept honest

Telling a model not to invent numbers is only a request, so our code checks.

1. **Code does the sums.** Stored balls become short facts: "Dev Rane 12 from 13 balls". The model sees nothing else.
2. **The model names its facts.** An answer must list the facts it used, and fans can open them under the answer.
3. **Code checks the answer.** Every number and player name must appear in those facts. If not, the next model tries, and if none passes, we refuse.

This was needed: in a trial, a model read "4 sixes" and "1 six" and answered 10. The check rejects that answer. We also added ready-made match totals, so no model has to add.

It isn't enough for a number to be real: it must belong to the player it's given to. The code splits the answer into claims, ties each number to the player it's about, and looks for it in statements about that player. So "Rane made 17" is refused if 17 is Sathe's score.

Two gaps are left. The check can't judge a claim with no number or name in it, and it can't tell when a player's own number is used for the wrong thing, such as calling 12 balls 12 runs.

Commentary lines go through the same check, plus a list of things ball data can't know, such as "through the covers" or "a yorker". After each innings the same process writes a summary with three highlights. Each highlight names its facts, and one unsupported sentence refuses the whole summary.

**The AI never holds anything up.** Commentary is its own process, working from balls already saved. For every AI job there is a list of models: one that fails is rested for a while and the next is tried. When all fail, commentary falls back to plain descriptions, chat to a word list, and Ask says it is busy.

## Choices and what they cost

| Choice | Why | Cost |
|---|---|---|
| Save each ball before announcing it | A ball fans have seen can never vanish | A database write before every announcement |
| Redis pub/sub, not a durable queue | Postgres already keeps every ball, so replay covers any loss | A gap is only noticed when the next ball arrives |
| The browser works out the scorecard from balls | No extra request per fan per ball | The scoring rules exist in Python and in JavaScript, so both are tested |
| Several balls per commentary request, only while someone watches | Free plans allow hundreds of requests a day, and we bowl about 34,000 balls | A line usually arrives 5 to 10 seconds after its ball |
| Chat stays open when every AI is down | One outside service shouldn't take a feature away | Insults without a swear word could get through meanwhile |
| Tokens last 7 days and hold only the user id | Any API copy can check them, and roles are read fresh each time | One token can't be cancelled early |
| One server | Cheap and simple to run and explain | If it goes down, so does the site |

## Measured

50 fans on the live site, 5 of whom dropped out and came back, on 26 December 2026:

| Run from | Median delay | Slowest | Missed or repeated |
|---|---|---|---|
| The server itself | 14 ms | 481 ms | 0 |
| A laptop on a phone hotspot | 139 ms | 367 ms | 0 |

One earlier laptop run, with two other tests using the same hotspot, had a slowest ball of 1,004 ms.

## What breaks first at 100,000 fans

These are estimates. We have only tested 50.

1. **Sending.** A ball is about half a kilobyte, so each one means 50 MB going out at once, every 2.5 seconds, from two Python processes on one small server. This breaks first. The fix is more API copies on more machines, which works because each already gets every ball from Redis, then a smaller message.
2. **Everyone reconnecting together.** After a network blip, 100,000 replays would hit Postgres. Browsers already wait a random time before retrying. Next would be keeping the current game's balls in each API copy's memory.
3. **Ask and chat moderation.** These cost AI requests per fan, so they need a paid plan and shared answers to common questions. Commentary doesn't grow: one line serves everyone.
4. **Prediction rush.** Guesses arrive together just before an over locks. They would need to be queued and saved in batches.
