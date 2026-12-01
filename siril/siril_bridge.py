# STARTUP_CAPABLE
# siril_bridge - lets a local client drive this open Siril session.
# Start from Siril: Scripts menu -> siril_bridge, or the console command:
#   pyscript siril_bridge.py
# Stop with the client command "stop".
# Listens ONLY on 127.0.0.1 (port 8765, or SIRIL_BRIDGE_PORT). The host is fixed.
# Token file: %LOCALAPPDATA%\siril_bridge\token.txt (created on first run).

import os, sys, json, socket, secrets, shlex, time, traceback
import sirilpy as s

# Bind address stays loopback even when SIRIL_BRIDGE_PORT is set.
HOST = "127.0.0.1"
DEFAULT_PORT = 8765
TOKEN_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "siril_bridge")
TOKEN_FILE = os.path.join(TOKEN_DIR, "token.txt")
MAX_REQ = 64 * 1024

# Commands that exit Siril, run scripts, or external programs: refused.
BLOCKED = {"exit", "pyscript", "starnet"}
BLOCKED_SUBSTR = ("script", "python", "shell", "exec", "system")


def listen_port():
    raw = os.environ.get("SIRIL_BRIDGE_PORT", "").strip()
    if not raw:
        return DEFAULT_PORT
    try:
        port = int(raw)
    except ValueError:
        raise ValueError(f"SIRIL_BRIDGE_PORT must be an integer, got {raw!r}")
    if port < 1 or port > 65535:
        raise ValueError(f"SIRIL_BRIDGE_PORT must be between 1 and 65535, got {port}")
    return port


def load_token():
    os.makedirs(TOKEN_DIR, exist_ok=True)
    token = ""
    if os.path.exists(TOKEN_FILE):
        with open(TOKEN_FILE, encoding="ascii") as f:
            token = f.read().strip()
    if not token:
        token = secrets.token_hex(32)
        with open(TOKEN_FILE, "w", encoding="ascii") as f:
            f.write(token)
    return token


def check_command(line):
    if not line or "\n" in line or "\r" in line or "\x00" in line:
        return "empty or multi-line command"
    if line.lstrip().startswith(("@", "!")):
        return "script/shell prefixes are not allowed"
    try:
        toks = shlex.split(line, posix=False)
    except ValueError as e:
        return f"cannot parse: {e}"
    if not toks:
        return "empty command"
    name = toks[0].lower()
    if name in BLOCKED or any(b in name for b in BLOCKED_SUBSTR):
        return f"command '{name}' is blocked by the bridge"
    return None


def get_log(siril):
    try:
        return siril.get_siril_log() or ""
    except Exception:
        return None


def handle(siril, req, token):
    if not isinstance(req, dict) or not secrets.compare_digest(str(req.get("token", "")), token):
        return {"success": False, "error": "bad token"}, False
    line = str(req.get("cmd", "")).strip()
    low = line.lower()
    if low == "ping":
        return {"success": True, "result": "pong"}, False
    if low == "stop":
        return {"success": True, "result": "bridge stopping"}, True
    if low == "status":
        info = {}
        try:
            info["image_loaded"] = siril.is_image_loaded()
            info["filename"] = siril.get_image_filename() if info["image_loaded"] else None
            info["shape"] = siril.get_image_shape() if info["image_loaded"] else None
        except Exception as e:
            info["error"] = str(e)
        return {"success": True, "result": info}, False
    if low.startswith("log"):
        parts = low.split()
        n = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 40
        lg = get_log(siril) or ""
        return {"success": True, "log": "\n".join(lg.splitlines()[-n:])}, False
    err = check_command(line)
    if err:
        return {"success": False, "error": err}, False
    before = get_log(siril)
    t0 = time.time()
    resp = {"cmd": line}
    try:
        siril.log(f"[siril_bridge] > {line}")
        siril.cmd(line)  # whole line as one arg keeps Siril's own quoting
        resp["success"] = True
    except Exception as e:
        resp["success"] = False
        resp["error"] = str(e)
    resp["seconds"] = round(time.time() - t0, 2)
    after = get_log(siril)
    if before is not None and after is not None:
        resp["log"] = after[len(before):] if after.startswith(before[:200]) and len(after) >= len(before) else "\n".join(after.splitlines()[-30:])
    return resp, False


def recv_line(conn):
    buf = b""
    while b"\n" not in buf:
        chunk = conn.recv(4096)
        if not chunk:
            break
        buf += chunk
        if len(buf) > MAX_REQ:
            raise ValueError("request too large")
    return buf.split(b"\n", 1)[0].decode("utf-8")


def main():
    try:
        port = listen_port()
    except ValueError as e:
        print(f"[siril_bridge] {e}", file=sys.stderr)
        sys.exit(1)
    token = load_token()
    siril = s.SirilInterface()
    siril.connect()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.bind((HOST, port))  # no SO_REUSEADDR: fail if port already taken
    srv.listen(1)
    siril.log(
        f"[siril_bridge] listening on {HOST}:{port} - send 'stop' to end",
        s.LogColor.GREEN,
    )
    print(f"[siril_bridge] listening on {HOST}:{port}", flush=True)
    stop = False
    try:
        while not stop:
            conn, addr = srv.accept()
            with conn:
                if addr[0] != "127.0.0.1":
                    continue
                conn.settimeout(30)
                try:
                    req = json.loads(recv_line(conn))
                    conn.settimeout(None)
                    resp, stop = handle(siril, req, token)
                except Exception as e:
                    resp = {"success": False, "error": f"{type(e).__name__}: {e}"}
                try:
                    conn.sendall((json.dumps(resp, default=str) + "\n").encode("utf-8"))
                except OSError:
                    pass
    finally:
        srv.close()
        try:
            siril.log("[siril_bridge] bridge stopped", s.LogColor.GREEN)
            siril.disconnect()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        traceback.print_exc()
        sys.exit(1)
