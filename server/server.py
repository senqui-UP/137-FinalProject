"""Central TCP server: one thread per connection, one game at a time."""
import argparse
import socket
import threading
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from shared.protocol import send_json, receive_json_messages
from game_logic import Game


class GameServer:
    def __init__(self):
        self.game = Game()
        self.clients = {}
        # Serialize state changes AND delivery so events cannot arrive out of order.
        self.lock = threading.Lock()

    def send_events(self, events):
        for nickname, message in events:
            client = self.clients.get(nickname)
            if client is not None:
                try:
                    send_json(client, message)
                except OSError:
                    # Wake its handler, which performs disconnect cleanup.
                    self.close(client)

    @staticmethod
    def close(client):
        try:
            client.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        client.close()

    def finish_if_over(self):
        if self.game.is_over():
            for client in self.clients.values():
                self.close(client)
            self.clients.clear()
            self.game = Game()

    def handle_client(self, client, address):
        nickname = None
        try:
            # Limit how long an unregistered connection can occupy a thread.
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
                ok, reason, events = self.game.add_player(name)
                if not ok:
                    send_json(client, {'type': 'error', 'message': reason})
                    return
                nickname = name
                self.clients[name] = client
                print(f'{name} joined from {address}', flush=True)
                self.send_events(events)
            for message in messages:
                with self.lock:
                    # Ignore old handlers after the game has reset.
                    if self.clients.get(nickname) is not client:
                        break
                    self.send_events(self.game.handle_message(nickname, message))
                    self.finish_if_over()
        except (OSError, ValueError) as exc:
            print(f'Connection ended: {address}: {exc}', flush=True)
        finally:
            with self.lock:
                if nickname is not None and self.clients.get(nickname) is client:
                    del self.clients[nickname]
                    self.send_events(self.game.remove_player(nickname))
                    self.finish_if_over()
            self.close(client)

    def serve(self, host, port):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            listener.bind((host, port))
            listener.listen(8)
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