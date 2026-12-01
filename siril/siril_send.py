# Usage: python siril_send.py "<siril command | ping | status | log [N] | stop>"
# Connects only to 127.0.0.1. Port is 8765 unless SIRIL_BRIDGE_PORT is set
# to the same value the bridge was started with.
# Token file: %LOCALAPPDATA%\siril_bridge\token.txt
import sys, os, json, socket

HOST = "127.0.0.1"
DEFAULT_PORT = 8765
TOKEN_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "siril_bridge")
TOKEN_FILE = os.path.join(TOKEN_DIR, "token.txt")


def listen_port():
    raw = os.environ.get("SIRIL_BRIDGE_PORT", "").strip()
    if not raw:
        return DEFAULT_PORT
    try:
        port = int(raw)
    except ValueError:
        sys.exit(f"SIRIL_BRIDGE_PORT must be an integer, got {raw!r}")
    if port < 1 or port > 65535:
        sys.exit(f"SIRIL_BRIDGE_PORT must be between 1 and 65535, got {port}")
    return port


def main():
    cmd = " ".join(sys.argv[1:]).strip()
    if not cmd:
        sys.exit('usage: python siril_send.py "<siril command | ping | status | log [N] | stop>"')
    if not os.path.isfile(TOKEN_FILE):
        sys.exit(
            "token file not found: "
            + TOKEN_FILE
            + "\nStart siril_bridge.py inside Siril once so it can create the token."
        )
    with open(TOKEN_FILE, encoding="ascii") as f:
        tok = f.read().strip()
    if not tok:
        sys.exit("token file is empty: " + TOKEN_FILE)
    port = listen_port()
    try:
        conn = socket.create_connection((HOST, port), timeout=10)
    except OSError as e:
        sys.exit(f"cannot connect to {HOST}:{port} ({e}). Is siril_bridge.py running in Siril?")
    with conn:
        conn.settimeout(None)  # long Siril commands (platesolve, spcc) may take minutes
        conn.sendall((json.dumps({"token": tok, "cmd": cmd}) + "\n").encode("utf-8"))
        buf = b""
        while not buf.endswith(b"\n"):
            data = conn.recv(65536)
            if not data:
                break
            buf += data
    if not buf:
        sys.exit(f"no response from {HOST}:{port}")
    try:
        result = json.loads(buf.decode("utf-8"))
    except json.JSONDecodeError as e:
        sys.exit(f"invalid response from {HOST}:{port}: {e}")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    sys.exit(0 if result.get("success") else 1)


if __name__ == "__main__":
    main()
