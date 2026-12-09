"""TCP matchmaking: one thread per connection, one independent Game per pair."""
import argparse
import socket
import threading
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared.protocol import send_json, receive_json_messages
from game_logic import Game, PHASE_WAITING


class Match:
    def __init__(self):
        self.id = uuid4().hex[:8]
        self.game = Game()
        self.clients = {}


class GameServer:
    def __init__(self):
        self.matches = {}
        self.lock = threading.Lock()

    @staticmethod
    def close(client):
        try:
            client.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        client.close()

    def send_events(self, match, events):
        for nickname, message in events:
            client = match.clients.get(nickname)
            if client is not None:
                try:
                    send_json(client, {**message, 'match_id': match.id})
                except OSError:
                    self.close(client)

    def cleanup(self, match):
        if match.game.is_over() or not match.clients:
            for client in match.clients.values():
                self.close(client)
            match.clients.clear()
            self.matches.pop(match.id, None)

    def handle_client(self, client, address):
        match = None
        nickname = None
        try:
            client.settimeout(15)
            messages = receive_json_messages(client)
            registration = next(messages, None)
            if registration is None:
                return
            name = registration.get('nickname')
            if registration['type'] != 'register' or not isinstance(name, str) or not 1 <= len(name.strip()) <= 32:
                send_json(client, {'type': 'error', 'message': 'Register with a nickname of 1–32 characters.'})
                return
            name = name.strip()
            client.settimeout(None)
            with self.lock:
                match = next((m for m in self.matches.values()
                              if m.game.phase == PHASE_WAITING and name not in m.clients), None)
                if match is None:
                    match = Match()
                    self.matches[match.id] = match
                ok, reason, events = match.game.add_player(name)
                if not ok:
                    send_json(client, {'type': 'error', 'message': reason})
                    return
                nickname = name
                match.clients[name] = client
                print(f'[{match.id}] {name} joined from {address}; active lobbies/matches: {len(self.matches)}', flush=True)
                self.send_events(match, events)
            for message in messages:
                with self.lock:
                    if match.clients.get(nickname) is not client:
                        break
                    self.send_events(match, match.game.handle_message(nickname, message))
                    self.cleanup(match)
        except (OSError, ValueError) as exc:
            print(f'Connection ended: {address}: {exc}', flush=True)
        finally:
            with self.lock:
                if match is not None and nickname is not None and match.clients.get(nickname) is client:
                    del match.clients[nickname]
                    self.send_events(match, match.game.remove_player(nickname))
                    self.cleanup(match)
            self.close(client)

    def serve(self, host, port):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((host, port))
            listener.listen(64)
            print(f'TCP server listening on {host}:{port}', flush=True)
            try:
                while True:
                    client, address = listener.accept()
                    threading.Thread(target=self.handle_client, args=(client, address), daemon=True).start()
            except KeyboardInterrupt:
                print('Server stopped.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=5000)
    args = parser.parse_args()
    GameServer().serve(args.host, args.port)
