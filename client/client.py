
"""Network-Based Mind Reader — Streamlit Multiplayer Client."""

import os
import queue
import socket
import threading
import sys
import html
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from shared.protocol import send_json, receive_json_messages


# =========================================================
# CONFIGURATION
# =========================================================

SERVER_HOST = os.environ.get("MIND_READER_HOST", "127.0.0.1")
SERVER_PORT = int(os.environ.get("MIND_READER_PORT", "5000"))

st.set_page_config(
    page_title="Network-Based Mind Reader",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="collapsed"
)


# =========================================================
# HTML HELPERS
# =========================================================

def render_html(content):
    st.html(content)


def show_section_tag(label, variant="blue"):
    render_html(f"""
        <div class="section-tag {variant}-tag">
            {html.escape(str(label))}
        </div>
    """)


def show_answer_card(label, answer, variant="purple"):
    render_html(f"""
        <div class="answer-card {variant}-answer">
            <div class="answer-label">
                {html.escape(str(label))}
            </div>
            <div class="answer-content">
                {html.escape(str(answer))}
            </div>
        </div>
    """)


def show_question_card(question):
    render_html(f"""
        <div class="question-card">
            <div class="question-label">CURRENT QUESTION</div>
            <div class="question-content">
                {html.escape(str(question))}
            </div>
        </div>
    """)


def show_guess_history(label, value, variant):
    render_html(f"""
        <div class="guess-history-card {variant}-guess-card">
            <div class="guess-history-label {variant}">
                {html.escape(str(label))}
            </div>
            <div class="history-guess-value">
                {html.escape(str(value))}
            </div>
        </div>
    """)


def show_status_message(message):
    render_html(f"""
        <div class="game-status-message">
            <span>{html.escape(str(message))}</span>
        </div>
    """)


# =========================================================
# LOAD CSS
# =========================================================

CSS_PATH = Path(__file__).parent / "styles.css"

if CSS_PATH.exists():
    css_content = CSS_PATH.read_text(encoding="utf-8")
    render_html(f"<style>{css_content}</style>")


# =========================================================
# HEADER
# =========================================================

def show_header():
    render_html("""
        <div class="hero">
            <div class="brain-icon">🧠</div>

            <div class="hero-eyebrow">
                NETWORK-BASED
            </div>

            <div class="hero-title">
                <span class="blue-word">MIND</span>
                <span class="purple-word">READER</span>
            </div>

            <div class="hero-subtitle">
                A TCP MULTIPLAYER NUMBER GUESSING GAME
            </div>
        </div>
    """)


# =========================================================
# PLAYER DISPLAY
# =========================================================

def show_player(side, color, label, emoji):
    render_html(f"""
        <div class="player-display {side}">
            <div class="player-label">
                {html.escape(label)}
            </div>

            <div class="player-color">
                {html.escape(color)}
            </div>

            <div class="player-avatar">
                {emoji}
            </div>
        </div>
    """)


# =========================================================
# LOBBY / LOGIN SCREEN
# =========================================================

def show_lobby():

    show_header()

    left, center, right = st.columns(
        [1.05, 3.5, 1.05],
        gap="medium",
        vertical_alignment="center"
    )

    with left:
        show_player(
            "blue-player",
            "BLUE",
            "YOUR SIDE",
            "🤖"
        )

    with center:

        with st.form("join", border=False):

            nickname = st.text_input(
                "Nickname",
                max_chars=32,
                placeholder="Enter your player nickname..."
            )

            join = st.form_submit_button(
                "FIND MATCH",
                use_container_width=True
            )

        if join and not nickname.strip():
            st.error("Please enter a nickname.")

        elif join:

            try:
                connection = Connection(
                    SERVER_HOST,
                    SERVER_PORT,
                    nickname.strip()
                )

                st.session_state.connection = connection

                st.session_state.game = {
                    "phase": "connecting",
                    "message": "Connecting...",
                    "round": 0,
                    "history": [],
                    "secret": None,
                    "error": "",
                    "pending": False,
                    "closed": False,
                    "nickname": nickname.strip(),
                    "match_id": None
                }

                st.rerun()

            except (OSError, ValueError):
                st.error(
                    "Cannot connect to the game server. "
                    "Please check whether the server is running."
                )

    with right:
        show_player(
            "purple-player",
            "PURPLE",
            "OPPONENT",
            "👾"
        )


# =========================================================
# TCP CONNECTION
# =========================================================

class Connection:

    def __init__(self, host, port, nickname):

        self.sock = socket.create_connection(
            (host, port),
            timeout=5
        )

        self.sock.settimeout(None)
        self.inbox = queue.Queue()

        try:
            send_json(
                self.sock,
                {
                    "type": "register",
                    "nickname": nickname
                }
            )

        except Exception:
            self.close()
            raise

        threading.Thread(
            target=self.receive,
            daemon=True
        ).start()

    def receive(self):

        try:
            for message in receive_json_messages(self.sock):
                self.inbox.put(message)

        except (OSError, ValueError):
            pass

        finally:
            self.inbox.put({
                "type": "disconnected"
            })
            self.close()

    def send(self, message):
        send_json(self.sock, message)

    def close(self):

        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

        try:
            self.sock.close()
        except OSError:
            pass


# =========================================================
# SESSION STATE
# =========================================================

if "connection" not in st.session_state:
    st.session_state.connection = None


def reset():

    if st.session_state.connection:
        st.session_state.connection.close()

    st.session_state.connection = None

    if "game" in st.session_state:
        del st.session_state.game


# =========================================================
# GAME COMMUNICATION
# =========================================================

def submit(message):

    game = st.session_state.game

    try:
        st.session_state.connection.send(message)

        game["pending"] = True
        game["error"] = ""

        if message["type"] == "set_number":
            game["secret"] = message["number"]

    except (OSError, ValueError) as exc:
        game["error"] = str(exc)
        game["closed"] = True


def process(message, game):

    kind = message["type"]

    if message.get("match_id"):
        game["match_id"] = message["match_id"]

    if kind == "disconnected":
        game["closed"] = True
        return

    game["pending"] = False

    if kind == "error":
        game["error"] = message["message"]
        return

    game["error"] = ""

    if kind == "round_result":
        game["history"].append(message)
        return

    game["message"] = message.get("message", "")
    game["phase"] = kind

    if kind == "game_start":

        game["opponent"] = message["opponent"]
        game["min"] = message["min"]
        game["max"] = message["max"]

    elif kind == "question":

        game["round"] = message["round"]
        game["question"] = message["text"]
        game["max_length"] = message["max_length"]

    elif kind == "opponent_answer":
        game["opponent_answer"] = message["text"]

    elif kind == "game_over":

        game["result"] = message

        if message.get("question"):
            game["history"].append({
                **message,
                "round": message["rounds_played"]
            })


# =========================================================
# GAME UI HELPERS
# =========================================================

def fmt_guess(value):
    return "No guess" if value is None else str(value)


def show_hint(item):

    hint = item.get("hint")
    direction = item.get("direction")

    if hint:

        colors = {
            "hot": "red",
            "warm": "orange",
            "cold": "blue",
            "freezing": "violet"
        }

        color = colors.get(hint, "blue")

        # Custom HTML badge avoids Streamlit's default
        # colored-background markdown labels.
        label = html.escape(str(hint).upper())
        direction_text = html.escape(str(direction).upper()) if direction else ""

        if direction:
            render_html(f"""
                <div class="hint-display">
                    <span class="hint-badge {color}">{label}</span>
                    <span class="hint-direction">Try {direction_text}</span>
                </div>
            """)

        else:
            render_html(f"""
                <div class="hint-display">
                    <span class="hint-badge {color}">{label}</span>
                </div>
            """)

    elif item.get("result") is None:
        st.caption(
            "No hint for this round (guess skipped)."
        )


# =========================================================
# GAME PANEL
# =========================================================

@st.fragment(run_every=0.5)
def game_panel():

    connection = st.session_state.get("connection")
    game = st.session_state.get("game")

    if connection is None or game is None:
        return

    while True:

        try:
            message = connection.inbox.get_nowait()
            process(message, game)

        except queue.Empty:
            break

    phase = game["phase"]

    render_html("""
        <div class="game-section-heading">
            MATCH IN PROGRESS
        </div>
    """)

    # PLAYER INFORMATION

    if game.get("opponent"):

        left, right = st.columns(2)

        with left:
            render_html(f"""
                <div class="player-card blue-card">
                    <div class="player-card-label">
                        YOUR CHARACTER
                    </div>
                    <div class="player-card-name">
                        <span class="player-dot blue-dot"></span>
                        {html.escape(game["nickname"])}
                    </div>
                </div>
            """)

        with right:
            render_html(f"""
                <div class="player-card purple-card">
                    <div class="player-card-label">
                        OPPONENT
                    </div>
                    <div class="player-card-name">
                        <span class="player-dot purple-dot"></span>
                        {html.escape(game["opponent"])}
                    </div>
                </div>
            """)

        st.caption(
            f"Match {game['match_id']} | Round {game['round']}"
        )

    # LATEST HINT

    if game["history"] and phase != "game_over":

        st.caption(
            f"Hint from Round {game['history'][-1]['round']}"
        )

        show_hint(game["history"][-1])

    # SECRET NUMBER

    if (
        game["secret"] is not None
        and phase not in ("game_start", "connecting")
    ):

        st.metric(
            "YOUR SECRET NUMBER",
            game["secret"]
        )

    # ERRORS

    if game["error"]:
        st.error(game["error"])

    # GAME OVER

    if phase == "game_over":

        result = game["result"]

        result_types = {
            "win": {
                "title": "YOU WIN!",
                "status": "VICTORY",
                "style": "victory"
            },
            "lose": {
                "title": "GAME OVER",
                "status": "DEFEAT",
                "style": "defeat"
            },
            "both_win": {
                "title": "BOTH WIN!",
                "status": "DRAW",
                "style": "draw"
            },
            "both_lose": {
                "title": "BOTH LOSE",
                "status": "DEFEAT",
                "style": "defeat"
            },
            "forfeit_win": {
                "title": "YOU WIN!",
                "status": "VICTORY BY FORFEIT",
                "style": "victory"
            }
        }

        outcome = result_types.get(
            result.get("result"),
            {
                "title": "MATCH FINISHED",
                "status": "COMPLETED",
                "style": "draw"
            }
        )

        result_message = html.escape(
            str(result.get("message", "The match has ended."))
        )

        rounds_played = html.escape(
            str(result.get("rounds_played", 0))
        )

        render_html(f"""
            <div class="final-result {outcome['style']}">

                <div class="result-topline">
                    MATCH RESULT
                </div>

                <div class="result-title">
                    {outcome['title']}
                </div>

                <div class="result-status">
                    {outcome['status']}
                </div>

                <div class="result-message">
                    {result_message}
                </div>

                <div class="result-divider"></div>

                <div class="result-stat-container">

                    <div class="result-stat">
                        <div class="result-stat-label">
                            ROUNDS PLAYED
                        </div>

                        <div class="result-stat-value">
                            {rounds_played}
                        </div>
                    </div>

                    <div class="result-stat">
                        <div class="result-stat-label">
                            MATCH STATUS
                        </div>

                        <div class="result-stat-value">
                            {outcome['status']}
                        </div>
                    </div>

                </div>

            </div>
        """)

    # CONNECTION CLOSED

    elif game["closed"]:

        show_status_message(
            "Connection closed. Return to the lobby to reconnect."
        )

    # WAITING

    elif game["pending"]:

        show_status_message(
            "Sending to server..."
        )

    # SECRET NUMBER SELECTION

    elif phase == "game_start":

        show_status_message(game["message"])

        with st.form("secret_form"):

            number = st.number_input(
                "Your secret number",
                game["min"],
                game["max"],
                game["min"]
            )

            if st.form_submit_button("LOCK NUMBER"):

                submit({
                    "type": "set_number",
                    "number": int(number)
                })

    # QUESTION PHASE

    elif phase == "question":

        show_question_card(game["question"])

        show_section_tag(
            "YOUR ANSWER",
            "blue"
        )

        with st.form(f"answer_{game['round']}"):

            answer = st.text_area(
                "Write your answer",
                max_chars=game["max_length"],
                placeholder="Type your answer here...",
                label_visibility="collapsed"
            )

            if st.form_submit_button(
                "SEND ANSWER",
                use_container_width=True
            ):

                submit({
                    "type": "answer",
                    "text": answer
                })

    # OPPONENT ANSWER PHASE

    elif phase == "opponent_answer":

        show_question_card(game["question"])

        show_answer_card(
            "OPPONENT'S ANSWER",
            game["opponent_answer"],
            "purple"
        )

        show_section_tag(
            "GUESS THEIR SECRET NUMBER",
            "blue"
        )

        st.caption(
            "Based on their answer, what number do you think they chose?"
        )

        with st.form(f"guess_{game['round']}"):

            guess = st.number_input(
                "Your guess",
                game["min"],
                game["max"],
                game["min"],
                label_visibility="visible"
            )

            guess_clicked = st.form_submit_button(
                "SUBMIT GUESS",
                use_container_width=True
            )

            skip_clicked = st.form_submit_button(
                "SKIP THIS ROUND",
                use_container_width=True
            )

            if guess_clicked:

                submit({
                    "type": "guess",
                    "number": int(guess)
                })

            elif skip_clicked:

                submit({
                    "type": "skip_guess"
                })

    # OTHER PHASES

    else:

        show_status_message(
            game["message"] or "Waiting for the next game event..."
        )

    # GAME HISTORY

    if game["history"]:

        with st.expander(
            "QUESTION AND ANSWER HISTORY",
            expanded=True
        ):

            for item in reversed(game["history"]):

                st.markdown(
                    f"### ROUND {item['round']}"
                )

                st.write(item.get("question", ""))

                a, b = st.columns(2)

                with a:

                    show_answer_card(
                        "YOUR PROMPT",
                        item.get("your_answer") or "Not submitted",
                        "blue"
                    )

                with b:

                    show_answer_card(
                        "OPPONENT'S PROMPT",
                        item.get("opponent_answer") or "Not submitted",
                        "purple"
                    )

                a, b = st.columns(2)

                with a:

                    show_guess_history(
                        "OPPONENT'S GUESS",
                        fmt_guess(item.get("opponent_guess")),
                        "purple"
                    )

                with b:

                    show_guess_history(
                        "YOUR GUESS",
                        fmt_guess(item.get("your_guess")),
                        "blue"
                    )

                    if item.get("hint"):

                        st.caption("Your hint")
                        show_hint(item)

                    elif item.get("result") in (
                        "win",
                        "both_win"
                    ):

                        st.success("Correct!")

                    elif item.get("your_guess") is None:

                        st.caption(
                            "No hint (no guess submitted)."
                        )

                st.divider()


# =========================================================
# MAIN APPLICATION
# =========================================================

if st.session_state.connection is None:

    show_lobby()
    st.stop()


# =========================================================
# SIDEBAR
# =========================================================

with st.sidebar:

    st.markdown("### GAME MENU")

    if st.button(
        "LEAVE / RETURN TO LOBBY",
        use_container_width=True
    ):

        reset()
        st.rerun()


# =========================================================
# GAME SCREEN
# =========================================================

show_header()
game_panel()
