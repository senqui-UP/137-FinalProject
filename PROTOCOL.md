# Game Messages and Integration Guide

All messages are JSON with a `"type"` field, one per line (same `send_json` / `receive_json_messages` style as the class chat code).

## For Member 1 (server): how to use `Game`

`game_logic.py` has **no sockets**. Every method returns a list of **events**: `(nickname, message_dict)`. Your job is to send each message to that player's socket.

```python
from game_logic import Game

game = Game()                       # ONE game for the whole server

def send_events(events):
    for nickname, message in events:
        client = socket_of.get(nickname)          # your nickname -> socket lookup
        if client:
            send_json(client, message)

# 1. After the "register" message:
ok, reason, events = game.add_player(nickname)
if not ok:
    send_json(client, {"type": "error", "message": reason})
    client.close()
    return
send_events(events)

# 2. For every message a client sends afterwards:
for message in messages:
    send_events(game.handle_message(nickname, message))

# 3. When a client disconnects (in the finally block):
send_events(game.remove_player(nickname))
```

Rules of thumb:
- Don't validate numbers/answers yourself. `Game` already does, and replies with an `error` event.
- Do NOT call `Game` from outside `handle_message` / `add_player` / `remove_player`.
- `game.is_over()` tells you when to close the connections.

## Client -> Server

| type | fields | when |
|---|---|---|
| `register` | `nickname` | on connect (existing chat flow) |
| `set_number` | `number` (0-100) | after `game_start` |
| `answer` | `text` (1-200 chars) | after `question` |
| `guess` | `number` (0-100) | after `opponent_answer` |
| `skip_guess` | none | after `opponent_answer`, instead of guessing |

## Server -> Client

Every message also has a ready-to-print `"message"` string, so a command-line client can simply print it.

| type | fields | meaning |
|---|---|---|
| `waiting` | | you're the first player, waiting for an opponent |
| `game_start` | `opponent`, `min`, `max` | show the how-to, ask for a secret number |
| `number_accepted` | | your number is locked, waiting for opponent |
| `question` | `round`, `text`, `max_length` | show the question, ask for an answer |
| `answer_received` | | your answer is in, waiting for opponent |
| `opponent_answer` | `round`, `question`, `opponent`, `text` | show their answer, ask for a guess or skip |
| `guess_received` | | your guess is in, waiting for opponent |
| `round_result` | `round`, `your_guess`, `opponent_guess`, `hint` | nobody won. Guesses may be `null` (skipped). `hint` is `null` before round 4, otherwise `hot` / `warm` / `cold` / `freezing`. A new `question` follows immediately. |
| `game_over` | `result`, `your_number`, `opponent_number`, `your_guess`, `opponent_guess`, `rounds_played` | game finished. `result` is one of `win`, `lose`, `both_win`, `both_lose`, `forfeit_win` |
| `error` | `message`, `phase` | invalid input or wrong time. Re-prompt the player, the game did NOT advance |

## Flow

```
game_start -> set_number -> (number_accepted) -> question
question -> answer -> (answer_received) -> opponent_answer
opponent_answer -> guess / skip_guess -> (guess_received) -> round_result + next question
                                                        or -> game_over
```

## Settings (top of `game_logic.py`)

`HINT_START_ROUND` (4), hint distance limits, `MAX_ANSWER_LENGTH` (200). The number of rounds equals the number of questions in `questions.py`.
