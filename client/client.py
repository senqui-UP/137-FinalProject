"""Streamlit UI. Each browser session owns a separate TCP connection."""
import os
import queue
import socket
import threading
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared.protocol import send_json, receive_json_messages


# Deployment settings: controlled by the application administrator, not players.
SERVER_HOST = os.environ.get('MIND_READER_HOST', '127.0.0.1')
SERVER_PORT = int(os.environ.get('MIND_READER_PORT', '5000'))


class Connection:
    def __init__(self, host, port, nickname):
        self.sock = socket.create_connection((host, port), timeout=5)
        self.sock.settimeout(None)
        self.inbox = queue.Queue()
        try:
            send_json(self.sock, {'type': 'register', 'nickname': nickname})
        except Exception:
            self.close()
            raise
        threading.Thread(target=self.receive, daemon=True).start()

    def receive(self):
        # Background thread never accesses Streamlit or session_state.
        try:
            for message in receive_json_messages(self.sock):
                self.inbox.put(message)
        except (OSError, ValueError):
            pass
        finally:
            self.inbox.put({'type': 'disconnected'})
            self.close()

    def send(self, message):
        send_json(self.sock, message)

    def close(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


st.set_page_config(page_title='Network-Based Mind Reader', page_icon='🧠')
st.title('Network-Based Mind Reader')
st.caption('YOUR INPUT = Blue  |  OPPONENT = Purple')
st.caption('Two players • One secret number each • TCP multiplayer')

if 'connection' not in st.session_state:
    st.session_state.connection = None


def reset():
    if st.session_state.connection:
        st.session_state.connection.close()
    st.session_state.connection = None


if st.session_state.connection is None:
    with st.form('join'):
        st.caption('You will be automatically paired with an available opponent.')
        nickname = st.text_input('Nickname', max_chars=32)
        join = st.form_submit_button('Find match')
    if join and not nickname.strip():
        st.error('Please enter a nickname.')
    elif join:
        try:
            st.session_state.connection = Connection(SERVER_HOST, SERVER_PORT, nickname.strip())
            st.session_state.game = {'phase': 'connecting', 'message': 'Connecting...', 'round': 0, 'history': [], 'secret': None, 'error': '', 'pending': False, 'closed': False, 'nickname': nickname.strip(), 'match_id': None}
            st.rerun()
        except (OSError, ValueError) as exc:
            st.error('Cannot connect to the game server. Please try again or contact the host.')
    st.stop()

if st.sidebar.button('Leave / return to lobby'):
    reset()
    st.rerun()


def submit(message):
    game = st.session_state.game
    try:
        st.session_state.connection.send(message)
        game['pending'] = True
        game['error'] = ''
        if message['type'] == 'set_number':
            game['secret'] = message['number']
    except (OSError, ValueError) as exc:
        game['error'] = str(exc)
        game['closed'] = True


def process(message, game):
    kind = message['type']
    if message.get('match_id'):
        game['match_id'] = message['match_id']
    if kind == 'disconnected':
        game['closed'] = True
        return
    game['pending'] = False
    if kind == 'error':
        game['error'] = message['message']
        # Validation errors leave the current input phase unchanged.
        return
    game['error'] = ''
    if kind == 'round_result':
        game['history'].append(message)
        return
    game['message'] = message.get('message', '')
    game['phase'] = kind
    if kind == 'game_start':
        game['opponent'] = message['opponent']
        game['min'] = message['min']
        game['max'] = message['max']
    elif kind == 'question':
        game['round'] = message['round']
        game['question'] = message['text']
        game['max_length'] = message['max_length']
    elif kind == 'opponent_answer':
        game['opponent_answer'] = message['text']
    elif kind == 'game_over':
        game['result'] = message
        if message.get('question'):
            game['history'].append({**message, 'round': message['rounds_played']})


def fmt_guess(value):
    return 'No guess' if value is None else str(value)


def show_hint(item):
    hint = item.get('hint')
    direction = item.get('direction')
    if hint:
        colors = {'hot': 'red', 'warm': 'orange', 'cold': 'blue', 'freezing': 'violet'}
        color = colors[hint]
        st.markdown(f':{color}-background[{hint.upper()}]  **Try {direction.upper()}**' if direction else f':{color}-background[{hint.upper()}]')
    elif item.get('result') is None:
        st.caption('No hint for this round (guess skipped).')


@st.fragment(run_every=0.5)
def game_panel():
    connection = st.session_state.get('connection')
    game = st.session_state.get('game')
    if connection is None or game is None:
        return
    inbox = connection.inbox
    while True:
        try:
            process(inbox.get_nowait(), game)
        except queue.Empty:
            break
    phase = game['phase']
    if game.get('opponent'):
        left, right = st.columns(2)
        with left:
            st.info(f"YOU: {game['nickname']}")
        with right:
            st.markdown(':violet-background[OPPONENT]')
            st.write(game['opponent'])
        st.caption(f"Match {game['match_id']} | Round {game['round']}")
    if game['history'] and phase != 'game_over':
        st.caption(f"Hint from Round {game['history'][-1]['round']}")
        show_hint(game['history'][-1])
    if game['secret'] is not None and phase not in ('game_start', 'connecting'):
        st.metric('Your secret number', game['secret'])
    if game['error']:
        st.error(game['error'])
    if phase == 'game_over':
        result = game['result']
        labels = {'win': 'You win!', 'lose': 'You lose', 'both_win': 'Tie: both win!', 'both_lose': 'Both lose', 'forfeit_win': 'You win by forfeit!'}
        st.subheader(labels.get(result['result'], 'Game over'))
        st.write(result['message'])
        st.write('Rounds played:', result['rounds_played'])
    elif game['closed']:
        st.warning('Connection closed. Return to the lobby to reconnect.')
    elif game['pending']:
        st.info('Sending to server...')
    elif phase == 'game_start':
        st.write(game['message'])
        with st.form('secret_form'):
            number = st.number_input('Your secret number', game['min'], game['max'], game['min'])
            if st.form_submit_button('Lock number'):
                submit({'type': 'set_number', 'number': int(number)})
    elif phase == 'question':
        st.subheader(game['question'])
        st.caption('Answer based on your own secret number without revealing it directly.')
        st.markdown(':blue-background[YOUR ANSWER]')
        with st.form(f"answer_{game['round']}"):
            answer = st.text_area('Your answer', max_chars=game['max_length'])
            if st.form_submit_button('Send answer'):
                submit({'type': 'answer', 'text': answer})
    elif phase == 'opponent_answer':
        st.subheader(game['question'])
        st.markdown(':violet-background[OPPONENT’S ANSWER]')
        st.write(game['opponent_answer'])
        st.markdown(':blue-background[YOUR GUESS]')
        with st.form(f"guess_{game['round']}"):
            guess = st.number_input('Guess their number', game['min'], game['max'], game['min'])
            guess_clicked = st.form_submit_button('Submit guess')
            skip_clicked = st.form_submit_button('Skip this round')
            if guess_clicked:
                submit({'type': 'guess', 'number': int(guess)})
            elif skip_clicked:
                submit({'type': 'skip_guess'})
    else:
        st.info(game['message'])
        if phase in ('answer_received', 'guess_received'):
            st.write(game.get('question', ''))
    if game['history']:
        with st.expander('Question and answer history', expanded=True):
            for item in reversed(game['history']):
                st.markdown(f"**Round {item['round']}**")
                st.write(item.get('question', ''))
                # Row 1: each player's response about their own secret number.
                a, b = st.columns(2)
                with a:
                    with st.container(border=True):
                        st.markdown(':blue-background[YOUR PROMPT]')
                        st.text(item.get('your_answer') or 'Not submitted')
                with b:
                    with st.container(border=True):
                        st.markdown(':violet-background[OPPONENT’S PROMPT]')
                        st.text(item.get('opponent_answer') or 'Not submitted')

                # Row 2: guesses are placed beneath the response they target.
                a, b = st.columns(2)
                with a:
                    with st.container(border=True):
                        st.markdown(':violet-background[OPPONENT’S GUESS]')
                        st.subheader(fmt_guess(item.get('opponent_guess')))
                with b:
                    with st.container(border=True):
                        st.markdown(':blue-background[YOUR GUESS]')
                        st.subheader(fmt_guess(item.get('your_guess')))
                        # Only your own hint is supplied by the server.
                        if item.get('hint'):
                            st.caption('Your hint')
                            show_hint(item)
                        elif item.get('result') in ('win', 'both_win'):
                            st.markdown(':green-background[CORRECT]')
                        elif item.get('your_guess') is None:
                            st.caption('No hint (no guess submitted).')
                st.divider()


game_panel()
