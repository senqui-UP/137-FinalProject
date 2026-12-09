"""Newline-delimited JSON over TCP. Shared by server and client."""
import json

MAX_FRAME = 16384


def send_json(sock, message):
    data = json.dumps(message, ensure_ascii=False).encode('utf-8') + b'\n'
    if len(data) > MAX_FRAME:
        raise ValueError('Message too large')
    sock.sendall(data)


def receive_json_messages(sock):
    """Yield complete messages, even when recv splits or combines frames."""
    buffer = bytearray()
    while True:
        chunk = sock.recv(4096)
        if not chunk:
            if buffer:
                raise ValueError('Incomplete message')
            return
        buffer.extend(chunk)
        while b'\n' in buffer:
            line, _, rest = buffer.partition(b'\n')
            buffer = bytearray(rest)
            if len(line) + 1 > MAX_FRAME:
                raise ValueError('Message too large')
            message = json.loads(line.decode('utf-8'))
            if not isinstance(message, dict) or not isinstance(message.get('type'), str):
                raise ValueError('Expected a JSON object with a type field')
            yield message
        if len(buffer) >= MAX_FRAME:
            raise ValueError('Message too large')