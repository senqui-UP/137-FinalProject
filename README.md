# Network-Based Mind Reader

A two-player TCP socket game with a Streamlit browser interface. Python 3.10+ recommended.

## Run locally
Open a terminal in this project directory:

```bash
python -m pip install -r requirements.txt
python server/server.py
```

In a second terminal:

```bash
python -m streamlit run client/client.py
```

Open the Streamlit URL (usually http://localhost:8501) in two independent browser sessions, e.g. a regular and an incognito window. Use 127.0.0.1 and TCP port 5000 in both, with different nicknames.

## Run on two computers on the same LAN
Start the server on one computer. Find its LAN IPv4 address using `ipconfig` (Windows) or `ip addr` (Linux). On each computer run Streamlit locally as above, and enter the server computer's LAN IPv4 address and port 5000. Allow TCP port 5000 through the server's local firewall for the private network. Do not expose the server to the public internet.

Alternatively, serve Streamlit on the server computer using `python -m streamlit run client/client.py --server.address 0.0.0.0`. Both browsers can visit the server computer's port 8501; enter 127.0.0.1 as TCP server address because Streamlit's Python process runs on that computer.