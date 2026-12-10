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

# This module implements a simple TCP server that manages game matches. 
# Each match is represented by a Match object, which contains a unique ID, a Game instance, and a dictionary of connected clients. 
class Match:
    def __init__(self):
        self.id = uuid4().hex[:8]
        self.game = Game()
        self.clients = {}

# The GameServer class manages multiple matches and handles client connections. 
# It uses a lock to ensure thread safety when accessing shared resources. 
# The server listens for incoming connections, registers clients, and facilitates communication between clients and the game logic.
class GameServer:
    def __init__(self):
        self.matches = {}
        self.lock = threading.Lock()

    # The close method safely shuts down and closes a client socket, handling any potential OSError that may occur during shutdown.
    @staticmethod
    def close(client):
        try:
            client.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        client.close()

    # The send_events method sends game events to the appropriate clients in a match.
    def send_events(self, match, events):
        for nickname, message in events:
            client = match.clients.get(nickname)
            if client is not None:
                try:
                    send_json(client, {**message, 'match_id': match.id})
                except OSError:
                    self.close(client)

    # The cleanup method removes a match and its associated clients from the server.
    def cleanup(self, match):
        if match.game.is_over() or not match.clients:
            for client in match.clients.values():
                self.close(client)
            match.clients.clear()
            self.matches.pop(match.id, None)

    # The handle_client method manages the lifecycle of a client connection. It handles registration, message processing, and cleanup when the client disconnects or an error occurs.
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

    # The serve method starts the TCP server, listens for incoming connections, and spawns a new thread for each client connection to handle communication and game logic.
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


# The following code block allows the server to be run as a standalone script. It uses the argparse module to parse command-line arguments for the host and port on which the server should listen. The default host is set to '
if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', default='0.0.0.0')
    parser.add_argument('--port', type=int, default=5000)
    args = parser.parse_args()
    GameServer().serve(args.host, args.port)
