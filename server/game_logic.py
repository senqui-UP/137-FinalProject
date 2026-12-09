import random                       # Shuffles the questions
import threading                    # Lock, because each client runs in its own server thread

from questions import QUESTIONS     # The question bank


# =====================================================================
# GAME SETTINGS (change these to tweak the game, no other code needed)
# =====================================================================
MIN_NUMBER = 0                      # Lowest secret number allowed
MAX_NUMBER = 100                    # Highest secret number allowed
MAX_ANSWER_LENGTH = 200             # Longest written answer allowed
MAX_PLAYERS = 2                     # This is strictly a two-player game

HINT_START_ROUND = 1                # Hot/cold hints begin on this round (try 6 for a harder game)
HOT_LIMIT = 10                       # Guess is within 10 of the real number  -> "hot"
WARM_LIMIT = 25                     # Within 25                              -> "warm"
COLD_LIMIT = 50                     # Within 50                              -> "cold", otherwise "freezing"


# =====================================================================
# GAME PHASES
# =====================================================================
PHASE_WAITING = "waiting_for_players"   # Fewer than two players have joined
PHASE_PICK_NUMBER = "pick_number"       # Both players choose a secret number
PHASE_ANSWER = "answer"                 # Both players write an answer to the question
PHASE_GUESS = "guess"                   # Both players guess (or skip)
PHASE_GAME_OVER = "game_over"           # Finished, nothing more is accepted


# =====================================================================
# VALIDATION HELPERS (return the clean value, or None if invalid)
# =====================================================================
def parse_number(value):
    if isinstance(value, bool):                                     # True/False are technically ints in Python, reject them
        return None

    if isinstance(value, int):                                      # A real integer from JSON
        number = value

    elif isinstance(value, str) and value.strip().isdecimal():      # "59" typed in a text box is also accepted
        number = int(value.strip())

    else:                                                           # floats, None, letters, negatives, etc.
        return None

    if MIN_NUMBER <= number <= MAX_NUMBER:                          # checks the range
        return number

    return None


def parse_answer(value):
    if not isinstance(value, str):                                  # must be text
        return None

    text = value.strip()                                            # removes spaces at the start/end

    if not text or len(text) > MAX_ANSWER_LENGTH:                   # not empty, and not too long
        return None

    return text


def hint_for(guess, real_number):
    distance = abs(guess - real_number)                             # how far off the guess was

    if distance <= HOT_LIMIT:
        return "hot"
    if distance <= WARM_LIMIT:
        return "warm"
    if distance <= COLD_LIMIT:
        return "cold"
    return "freezing"


# =====================================================================
# THE GAME
# =====================================================================
# HOW THE SERVER USES THIS CLASS:
#   - It never touches sockets. It only RETURNS "events".
#   - An event is a tuple: (nickname_to_send_to, message_dictionary)
#   - The server loops over the events and sends each message to that player.
class Game:
    def __init__(self, questions=None, seed=None):
        pool = list(questions if questions is not None else QUESTIONS)  # copies the list so the original isn't changed
        random.Random(seed).shuffle(pool)                               # random order (seed makes tests repeatable)

        self.questions = pool               # shuffled questions; each is used once, in order
        self.players = []                   # nicknames in join order
        self.phase = PHASE_WAITING          # current phase
        self.round_number = 0               # 0 until the first question is sent

        self.numbers = {}                   # {nickname: secret number}  (never sent to the opponent until the end)
        self.answers = {}                   # {nickname: written answer}  (this round only)
        self.guesses = {}                   # {nickname: guess or None}   (this round only, None = skipped)

        self.lock = threading.Lock()        # protects the game from two threads changing it at once

    # -----------------------------------------------------------------
    # SMALL HELPERS
    # -----------------------------------------------------------------
    def _opponent(self, nickname):
        return self.players[1] if nickname == self.players[0] else self.players[0]

    def _error(self, nickname, text):
        return [(nickname, {"type": "error", "message": text, "phase": self.phase})]

    def _to_both(self, message):
        return [(player, dict(message)) for player in self.players]

    def is_over(self):
        return self.phase == PHASE_GAME_OVER

    # -----------------------------------------------------------------
    # PLAYERS JOINING / LEAVING
    # -----------------------------------------------------------------
    # Returns (ok, reason, events). If ok is False, the server should send
    # `reason` to that connection and close it.
    def add_player(self, nickname):
        with self.lock:
            if not isinstance(nickname, str) or not nickname.strip():
                return False, "Nickname cannot be empty.", []

            nickname = nickname.strip()

            if nickname in self.players:
                return False, "Nickname is already in use.", []

            if len(self.players) >= MAX_PLAYERS or self.phase != PHASE_WAITING:
                return False, "The game is full. Only 2 players can play.", []

            self.players.append(nickname)

            if len(self.players) < MAX_PLAYERS:                     # first player: wait for an opponent
                return True, "", [(nickname, {
                    "type": "waiting",
                    "message": "Waiting for an opponent to join..."
                })]

            self.phase = PHASE_PICK_NUMBER                          # second player: the game begins

            events = []
            for player in self.players:
                events.append((player, {
                    "type": "game_start",
                    "opponent": self._opponent(player),
                    "min": MIN_NUMBER,
                    "max": MAX_NUMBER,
                    "message": f"Game start! You are playing against {self._opponent(player)}. "
                               f"Choose a secret number from {MIN_NUMBER} to {MAX_NUMBER}. "
                               "You cannot change it later."
                }))
            return True, "", events

    # Call this when a player's connection drops.
    def remove_player(self, nickname):
        with self.lock:
            if nickname not in self.players:
                return []

            if self.phase == PHASE_WAITING:                         # nobody to forfeit to, just leave
                self.players.remove(nickname)
                return []

            if self.phase == PHASE_GAME_OVER:                       # game already finished, nothing to do
                return []

            winner = self._opponent(nickname)                       # forfeit win for whoever stayed
            self.phase = PHASE_GAME_OVER

            return [(winner, self._game_over_message(
                winner, "forfeit_win",
                f"{nickname} disconnected. You win by forfeit!"
            ))]

    # -----------------------------------------------------------------
    # MAIN ENTRY POINT: the server passes every incoming game message here
    # -----------------------------------------------------------------
    def handle_message(self, nickname, message):
        with self.lock:
            if nickname not in self.players:
                return []

            if not isinstance(message, dict):
                return self._error(nickname, "Invalid message.")

            if self.phase == PHASE_GAME_OVER:
                return self._error(nickname, "The game is already over.")

            message_type = message.get("type")

            if message_type == "set_number":
                return self._set_number(nickname, message.get("number"))

            if message_type == "answer":
                return self._submit_answer(nickname, message.get("text"))

            if message_type == "guess":
                return self._submit_guess(nickname, message.get("number"), skipped=False)

            if message_type == "skip_guess":
                return self._submit_guess(nickname, None, skipped=True)

            return self._error(nickname, "Unknown message type.")

    # -----------------------------------------------------------------
    # PHASE 1: SECRET NUMBERS
    # -----------------------------------------------------------------
    def _set_number(self, nickname, raw_number):
        if self.phase != PHASE_PICK_NUMBER:
            return self._error(nickname, "You can't choose a number right now.")

        if nickname in self.numbers:                                # numbers are locked once chosen
            return self._error(nickname, "Your number is already locked in. It can't be changed.")

        number = parse_number(raw_number)

        if number is None:                                          # invalid -> re-prompt, nothing advances
            return self._error(nickname, f"Please enter a whole number from {MIN_NUMBER} to {MAX_NUMBER}.")

        self.numbers[nickname] = number

        if len(self.numbers) < MAX_PLAYERS:                         # still waiting on the other player
            return [(nickname, {
                "type": "number_accepted",
                "message": "Number locked in. Waiting for your opponent to choose..."
            })]

        return self._start_round()                                  # both ready -> first question

    # -----------------------------------------------------------------
    # PHASE 2: QUESTION + WRITTEN ANSWERS
    # -----------------------------------------------------------------
    def _start_round(self):
        self.round_number += 1
        self.phase = PHASE_ANSWER
        self.answers = {}                                           # clears last round's data
        self.guesses = {}

        question = self.questions[self.round_number - 1]            # next unused question

        return self._to_both({
            "type": "question",
            "round": self.round_number,
            "text": question,
            "max_length": MAX_ANSWER_LENGTH,
            "message": f"Round {self.round_number}: {question}\n"
                       "Answer based on YOUR secret number."
        })

    def _submit_answer(self, nickname, raw_text):
        if self.phase != PHASE_ANSWER:
            return self._error(nickname, "You can't answer right now.")

        if nickname in self.answers:
            return self._error(nickname, "You already answered this question.")

        text = parse_answer(raw_text)

        if text is None:
            return self._error(nickname, f"Your answer must not be empty and can be at most {MAX_ANSWER_LENGTH} characters.")

        self.answers[nickname] = text

        if len(self.answers) < MAX_PLAYERS:
            return [(nickname, {
                "type": "answer_received",
                "message": "Answer sent. Waiting for your opponent..."
            })]

        # Both answered -> swap answers and open the guessing phase
        self.phase = PHASE_GUESS
        question = self.questions[self.round_number - 1]

        events = []
        for player in self.players:
            opponent = self._opponent(player)
            events.append((player, {
                "type": "opponent_answer",
                "round": self.round_number,
                "question": question,
                "opponent": opponent,
                "text": self.answers[opponent],
                "message": f"{opponent} answered: \"{self.answers[opponent]}\"\n"
                           f"Guess their number ({MIN_NUMBER}-{MAX_NUMBER}), or skip."
            }))
        return events

    # -----------------------------------------------------------------
    # PHASE 3: GUESSING (skipping is allowed)
    # -----------------------------------------------------------------
    def _submit_guess(self, nickname, raw_number, skipped):
        if self.phase != PHASE_GUESS:
            return self._error(nickname, "You can't guess right now.")

        if nickname in self.guesses:
            return self._error(nickname, "You already submitted your guess for this round.")

        if skipped:
            guess = None
        else:
            guess = parse_number(raw_number)

            if guess is None:                                       # invalid -> re-prompt, nothing advances
                return self._error(nickname, f"Please guess a whole number from {MIN_NUMBER} to {MAX_NUMBER}, or skip.")

        self.guesses[nickname] = guess

        if len(self.guesses) < MAX_PLAYERS:
            return [(nickname, {
                "type": "guess_received",
                "message": "Guess locked in. Waiting for your opponent..."
            })]

        return self._finish_round()

    # -----------------------------------------------------------------
    # END OF ROUND: decide win / tie / continue / out of questions
    # -----------------------------------------------------------------
    def _finish_round(self):
        first, second = self.players

        # Each player's guess is checked against the OPPONENT's number
        first_correct = self.guesses[first] is not None and self.guesses[first] == self.numbers[second]
        second_correct = self.guesses[second] is not None and self.guesses[second] == self.numbers[first]

        if first_correct and second_correct:                        # both right in the same round
            return self._end_game({first: "both_win", second: "both_win"},
                                  "You both guessed right in the same round. You both win!")

        if first_correct or second_correct:
            winner = first if first_correct else second
            loser = second if first_correct else first
            return self._end_game({winner: "win", loser: "lose"}, None)

        if self.round_number >= len(self.questions):                # that was the last question, nobody got it
            return self._end_game({first: "both_lose", second: "both_lose"},
                                  "Out of questions and nobody guessed right. You both lose!")

        # Nobody won: show what each player guessed, plus a hint if it's late enough, then ask the next question
        events = []
        for player in self.players:
            opponent = self._opponent(player)
            my_guess = self.guesses[player]
            their_guess = self.guesses[opponent]

            hint = None
            if self.round_number >= HINT_START_ROUND and my_guess is not None:
                hint = hint_for(my_guess, self.numbers[opponent])

            text = f"Nobody got it. You guessed {my_guess if my_guess is not None else 'nothing (skipped)'}; " \
                   f"{opponent} guessed {their_guess if their_guess is not None else 'nothing (skipped)'}."
            direction = None if my_guess is None or hint is None else ("higher" if my_guess < self.numbers[opponent] else "lower")
            if hint:
                text += f" Your guess was {hint.upper()}. Try {direction}."

            events.append((player, {
                "type": "round_result",
                "round": self.round_number,
                "your_guess": my_guess,
                "opponent_guess": their_guess,
                "hint": hint,
                "direction": direction,
                "question": self.questions[self.round_number - 1],
                "your_answer": self.answers.get(player),
                "opponent_answer": self.answers.get(opponent),
                "message": text
            }))

        return events + self._start_round()

    # -----------------------------------------------------------------
    # END OF GAME
    # -----------------------------------------------------------------
    def _end_game(self, results, custom_text):
        self.phase = PHASE_GAME_OVER

        events = []
        for player in self.players:
            result = results[player]

            if custom_text:
                text = custom_text
            elif result == "win":
                text = "You guessed right. You win!"
            else:
                text = f"{self._opponent(player)} guessed your number. You lose!"

            events.append((player, self._game_over_message(player, result, text)))
        return events

    def _game_over_message(self, nickname, result, text):
        opponent = self._opponent(nickname)
        return {
            "type": "game_over",
            "result": result,                                       # win / lose / both_win / both_lose / forfeit_win
            "your_number": self.numbers.get(nickname),              # numbers are revealed at the end
            "opponent_number": self.numbers.get(opponent),
            "your_guess": self.guesses.get(nickname),
            "opponent_guess": self.guesses.get(opponent),
            "rounds_played": self.round_number,
            "question": self.questions[self.round_number - 1] if self.round_number else None,
            "your_answer": self.answers.get(nickname),
            "opponent_answer": self.answers.get(opponent) if len(self.answers) == 2 else None,
            "message": f"{text}\nYour number: {self.numbers.get(nickname)} | "
                       f"{opponent}'s number: {self.numbers.get(opponent)}"
        }
