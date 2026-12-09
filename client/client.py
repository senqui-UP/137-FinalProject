"""Streamlit UI. Each browser session owns a separate TCP connection."""
import queue
import socket
import threading
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared.protocol import send_json, receive_json_messages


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
st.caption('Two players • One secret number each • TCP multiplayer')

if 'connection' not in st.session_state:
    st.session_state.connection = None


def reset():
    if st.session_state.connection:
        st.session_state.connection.close()
    st.session_state.connection = None


if st.session_state.connection is None:
    with st.form('join'):
        host = st.text_input('TCP server IP address', '127.0.0.1')
        port = st.number_input('TCP port', 1, 65535, 5000)
        nickname = st.text_input('Nickname', max_chars=32)
        join = st.form_submit_button('Join game')
    if join:
        try:
            st.session_state.connection = Connection(host, int(port), nickname.strip())
            st.session_state.game = {'phase': 'connecting', 'message': 'Connecting...', 'round': 0, 'history': [], 'secret': None, 'error': '', 'pending': False, 'closed': False}
            st.rerun()
        except (OSError, ValueError) as exc:
            st.error(f'Cannot connect: {exc}')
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


@st.fragment(run_every=0.5)
def game_panel():
    game = st.session_state.game
    inbox = st.session_state.connection.inbox
    while True:
        try:
            process(inbox.get_nowait(), game)
        except queue.Empty:
            break
    phase = game['phase']
    if game.get('opponent'):
        st.caption(f"Opponent: {game['opponent']} | Round: {game['round']}")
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
        with st.form(f"answer_{game['round']}"):
            answer = st.text_area('Your answer', max_chars=game['max_length'])
            if st.form_submit_button('Send answer'):
                submit({'type': 'answer', 'text': answer})
    elif phase == 'opponent_answer':
        st.subheader(game['question'])
        st.caption('Opponent’s answer')
        st.write(game['opponent_answer'])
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
    if game['history']:
        with st.expander('Previous round results', expanded=True):
            for item in reversed(game['history']):
                st.write(f"Round {item['round']}: {item['message']}")


game_panel()