# Run with:  python test_game_logic.py
# If everything is fine it prints "All tests passed."

import sys
from pathlib import Path

server_directory = Path(__file__).resolve().parent / "server"
sys.path.insert(0, str(server_directory))

from game_logic import Game, parse_number, parse_answer, hint_for  # type: ignore[import-not-found]

# ---------- helpers ----------
def new_game(questions=None):
    # Alice secretly picks 10, Bob secretly picks 20
    game = Game(questions=questions or [f"Q{i}" for i in range(1, 8)], seed=1)
    game.add_player("Alice")
    game.add_player("Bob")
    game.handle_message("Alice", {"type": "set_number", "number": 10})
    game.handle_message("Bob", {"type": "set_number", "number": 20})
    return game


def play_round(game, alice_guess, bob_guess):
    # Both answer, then both guess. Returns the events from the final guess.
    game.handle_message("Alice", {"type": "answer", "text": "my answer"})
    game.handle_message("Bob", {"type": "answer", "text": "bob answer"})
    game.handle_message("Alice", guess_message(alice_guess))
    return game.handle_message("Bob", guess_message(bob_guess))


def guess_message(guess):
    if guess is None:
        return {"type": "skip_guess"}
    return {"type": "guess", "number": guess}


def by_player(events, nickname):
    return [message for recipient, message in events if recipient == nickname]


def types(events):
    return [message["type"] for recipient, message in events]


# ---------- validation ----------
def test_validation():
    assert parse_number(0) == 0 and parse_number(100) == 100
    assert parse_number("59") == 59
    for bad in (-1, 101, 5.5, "abc", "", None, True, "-3"):
        assert parse_number(bad) is None, bad
    assert parse_answer("  hi ") == "hi"
    assert parse_answer("   ") is None
    assert parse_answer("x" * 200) == "x" * 200
    assert parse_answer("x" * 201) is None
    assert parse_answer(123) is None


# ---------- joining ----------
def test_joining():
    game = Game()
    ok, _, events = game.add_player("Alice")
    assert ok and types(events) == ["waiting"]

    ok, reason, _ = game.add_player("Alice")                # duplicate name
    assert not ok

    ok, _, events = game.add_player("Bob")
    assert ok and types(events) == ["game_start", "game_start"]

    ok, reason, _ = game.add_player("Carol")                # third player rejected
    assert not ok


# ---------- number selection ----------
def test_number_selection():
    game = Game(questions=["Q1", "Q2"], seed=1)
    game.add_player("Alice")
    game.add_player("Bob")

    events = game.handle_message("Alice", {"type": "set_number", "number": 500})
    assert types(events) == ["error"]                       # invalid -> re-prompt
    assert "Alice" not in game.numbers                      # state did not advance

    events = game.handle_message("Alice", {"type": "set_number", "number": 10})
    assert types(events) == ["number_accepted"]

    events = game.handle_message("Alice", {"type": "set_number", "number": 11})
    assert types(events) == ["error"] and game.numbers["Alice"] == 10   # can't change

    events = game.handle_message("Bob", {"type": "set_number", "number": 20})
    assert types(events) == ["question", "question"]        # both ready -> question 1


# ---------- answers ----------
def test_answer_exchange():
    game = new_game()
    assert types(game.handle_message("Alice", {"type": "answer", "text": ""})) == ["error"]
    assert types(game.handle_message("Alice", {"type": "guess", "number": 5})) == ["error"]  # too early

    events = game.handle_message("Alice", {"type": "answer", "text": "Easily!"})
    assert types(events) == ["answer_received"]
    assert types(game.handle_message("Alice", {"type": "answer", "text": "again"})) == ["error"]

    events = game.handle_message("Bob", {"type": "answer", "text": "Nope"})
    assert by_player(events, "Alice")[0]["text"] == "Nope"       # Alice sees Bob's answer
    assert by_player(events, "Bob")[0]["text"] == "Easily!"      # Bob sees Alice's answer


# ---------- winning ----------
def test_player1_wins():
    # Alice guesses Bob's number (20); Bob misses
    events = play_round(new_game(), 20, 99)
    assert by_player(events, "Alice")[0]["result"] == "win"
    assert by_player(events, "Bob")[0]["result"] == "lose"


def test_player2_wins():
    # Bob guesses Alice's number (10); Alice misses
    events = play_round(new_game(), 99, 10)
    assert by_player(events, "Bob")[0]["result"] == "win"
    assert by_player(events, "Alice")[0]["result"] == "lose"


def test_guess_compares_against_opponent_not_self():
    # Guessing your OWN number must not win
    game = new_game()
    events = play_round(game, 10, 20)
    assert "game_over" not in types(events)


def test_tie_both_win():
    events = play_round(new_game(), 20, 10)
    assert by_player(events, "Alice")[0]["result"] == "both_win"
    assert by_player(events, "Bob")[0]["result"] == "both_win"


def test_numbers_revealed_at_end():
    events = play_round(new_game(), 20, 99)
    over = by_player(events, "Alice")[0]
    assert over["your_number"] == 10 and over["opponent_number"] == 20


# ---------- continuing ----------
def test_both_wrong_continues_and_shows_guesses():
    game = new_game()
    events = play_round(game, 1, 2)
    assert types(events).count("round_result") == 2
    assert types(events).count("question") == 2
    result = by_player(events, "Alice")[0]
    assert result["your_guess"] == 1 and result["opponent_guess"] == 2   # sees what the other guessed
    assert game.round_number == 2


def test_skipping():
    game = new_game()
    events = play_round(game, None, None)                   # both skip -> continue
    assert types(events).count("round_result") == 2
    assert by_player(events, "Alice")[0]["your_guess"] is None


def test_skip_while_other_guesses_right():
    events = play_round(new_game(), None, 10)               # Alice skips, Bob right
    assert by_player(events, "Bob")[0]["result"] == "win"


def test_invalid_guess_does_not_advance():
    game = new_game()
    game.handle_message("Alice", {"type": "answer", "text": "a"})
    game.handle_message("Bob", {"type": "answer", "text": "b"})
    assert types(game.handle_message("Alice", {"type": "guess", "number": 1000})) == ["error"]
    assert "Alice" not in game.guesses
    assert types(game.handle_message("Alice", {"type": "guess", "number": 5})) == ["guess_received"]
    assert types(game.handle_message("Alice", {"type": "guess", "number": 6})) == ["error"]  # only one per round


# ---------- hints ----------
# ---------- hints ----------
def test_hints_start_on_round_4():
    game = new_game()
    for round_number in (1, 2, 3):
        events = play_round(game, 0, 0)
        assert by_player(events, "Alice")[0]["hint"] is None, round_number

    events = play_round(game, 0, 100)                           # round 4
    assert by_player(events, "Alice")[0]["hint"] == "warm"      # |0 - Bob's 20| = 20 -> warm
    assert by_player(events, "Bob")[0]["hint"] == "freezing"    # |100 - Alice's 10| = 90 -> freezing

    events = play_round(game, None, 12)                         # round 5: a skipped guess gets no hint
    assert by_player(events, "Alice")[0]["hint"] is None
    assert by_player(events, "Bob")[0]["hint"] == "hot"         # |12 - 10| = 2 -> hot

    events = play_round(game, 60, 50)                           # round 6: cold for both
    assert by_player(events, "Alice")[0]["hint"] == "cold"      # |60 - Bob's 20| = 40 -> cold
    assert by_player(events, "Bob")[0]["hint"] == "cold"        # |50 - Alice's 10| = 40 -> cold


def test_hint_levels():
    assert hint_for(22, 20) == "hot"        # distance 2
    assert hint_for(30, 20) == "hot"        # distance 10, edge of hot
    assert hint_for(31, 20) == "warm"       # distance 11
    assert hint_for(45, 20) == "warm"       # distance 25, edge of warm
    assert hint_for(46, 20) == "cold"       # distance 26
    assert hint_for(70, 20) == "cold"       # distance 50, edge of cold
    assert hint_for(71, 20) == "freezing"   # distance 51
    assert hint_for(100, 20) == "freezing"  # distance 80


# ---------- running out of questions ----------
def test_last_question_still_gets_a_guess_then_both_lose():
    game = new_game(questions=["Q1", "Q2"])
    events = play_round(game, 1, 2)                         # round 1: continue
    assert "game_over" not in types(events)
    events = play_round(game, 1, 2)                         # round 2 (last): both wrong
    assert by_player(events, "Alice")[0]["result"] == "both_lose"
    assert by_player(events, "Bob")[0]["result"] == "both_lose"


def test_last_question_can_still_be_won():
    game = new_game(questions=["Q1", "Q2"])
    play_round(game, 1, 2)
    events = play_round(game, 20, 99)
    assert by_player(events, "Alice")[0]["result"] == "win"


def test_no_repeated_questions():
    bank = [f"Question {i}" for i in range(10)]
    game = Game(questions=bank, seed=3)
    assert sorted(game.questions) == sorted(bank) and len(set(game.questions)) == 10


# ---------- disconnects ----------
def test_disconnect_mid_game_is_forfeit_win():
    game = new_game()
    events = game.remove_player("Bob")
    assert types(events) == ["game_over"]
    assert events[0][0] == "Alice" and events[0][1]["result"] == "forfeit_win"
    assert game.is_over()


def test_disconnect_while_waiting():
    game = Game()
    game.add_player("Alice")
    assert game.remove_player("Alice") == []


def test_nothing_accepted_after_game_over():
    game = new_game()
    play_round(game, 20, 99)
    assert types(game.handle_message("Alice", {"type": "answer", "text": "hi"})) == ["error"]
    assert game.remove_player("Bob") == []                  # already over, no double result


# ---------- run everything ----------
if __name__ == "__main__":
    tests = [value for name, value in sorted(globals().items()) if name.startswith("test_")]
    for test in tests:
        test()
        print(f"passed: {test.__name__}")
    print("\nAll tests passed.")
