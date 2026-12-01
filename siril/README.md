# siril_bridge

Local TCP bridge that lets a program on the same PC send commands to an open Siril session. A Python script started inside Siril listens on `127.0.0.1` and runs the commands it receives. Written for Siril 1.4.5 on Windows. The startup marker needs Siril 1.4.3 or newer.

The bridge executes Siril commands in that session. Keep it on this computer. Do not forward the port.

## What it does

`siril_bridge.py` runs under Siril's Python (`pyscript`). It opens a TCP server, checks a shared token, and passes allowed commands to `siril.cmd`. A small client, `siril_send.py`, sends one command and prints the JSON response. `send.ps1` launches that client with the Python from Siril's virtual environment.

Built-in client commands (handled by the bridge, not sent to Siril):

| Command | Result |
| --- | --- |
| `ping` | `pong` |
| `status` | whether an image is loaded, plus filename and shape |
| `log` or `log N` | last N Siril log lines (default 40) |
| `stop` | shut the bridge down |

Any other single-line command is checked, then passed to Siril as one string so Siril keeps its own quoting.

## Install

1. Copy `siril_bridge.py` into a folder listed under **Siril Preferences → Scripts → Script Storage Directories**.
2. Refresh the scripts list (Scripts menu, or the refresh control next to the directory list).

Copy only the bridge script into that folder. Leave `siril_send.py` and `send.ps1` in the folder you run them from (they sit next to each other). `sirilpy` comes with Siril's venv. It is not a dependency of this repository.

The first time the bridge runs it creates the token file. That file is not in git.

## Start

In the Siril console:

```
pyscript siril_bridge.py
```

Or choose **siril_bridge** from the Scripts menu.

Leave it running. Stop it with the client command `stop`, or by quitting Siril.

The listen port is **8765**. To use another port, set `SIRIL_BRIDGE_PORT` for the Siril process and for the client to the same integer (1–65535). The bind address stays `127.0.0.1`. On Windows, a user environment variable is visible to Siril only after Siril is restarted.

## Client

From the folder that contains `send.ps1` (PowerShell):

```powershell
.\send.ps1 "ping"
.\send.ps1 "status"
.\send.ps1 "log 40"
.\send.ps1 "load image.fit"
.\send.ps1 "stop"
```

`send.ps1` runs:

`%LOCALAPPDATA%\siril\venv\Scripts\python.exe`

against `siril_send.py` in the same directory. The client uses only the Python standard library, so another Python 3 works too:

```text
python siril_send.py ping
python siril_send.py status
python siril_send.py "log 40"
python siril_send.py "load image.fit"
python siril_send.py stop
```

Long Siril commands (platesolve, SPCC) can take minutes. The client waits until Siril responds. The process exit code is 0 when the response has `"success": true`, and 1 otherwise.

## Protocol

Each request is one UTF-8 JSON object followed by a newline. Each response is one JSON object followed by a newline.

Request:

```json
{"token": "<token from the token file>", "cmd": "ping"}
```

Response:

```json
{"success": true, "result": "pong"}
```

A Siril command response includes `cmd`, `success`, `seconds`, and when the log could be read, the new log text. Failures include `success: false` and `error`.

## Security

- The server binds **127.0.0.1** only. `SIRIL_BRIDGE_PORT` changes the port and does not change the host. `SO_REUSEADDR` is not set, so a second bridge fails if the port is already taken.
- After `accept`, a peer address other than `127.0.0.1` is ignored.
- The token is compared with `secrets.compare_digest`. On first run the bridge writes a fresh token (64 hex characters) to `%LOCALAPPDATA%\siril_bridge\token.txt`. If `LOCALAPPDATA` is unset, that directory is created under your home directory. The client reads the same file. Do not commit the file, paste the token into a chat, or copy it to another machine.
- The bridge **runs Siril commands** in the open session. Do not expose the port: no port forwarding, no firewall exception, no listen address other than loopback.
- Requests larger than 64 KiB are rejected. Commands must be a single line (no newline, carriage return, or NUL).
- Refused before they reach Siril:
  - command names `exit`, `pyscript`, and `starnet`
  - command names containing `script`, `python`, `shell`, `exec`, or `system`
  - lines whose first non-space character is `@` or `!`
- A bad token gets `{"success": false, "error": "bad token"}` and the command is not run.

## Autostart

Siril 1.4.3 and later can run Python scripts at startup when the file begins with a contiguous block of comment lines that includes `# STARTUP_CAPABLE`, before any code or docstring (merge request !1001). `siril_bridge.py` starts with that marker, so Siril is allowed to treat it as startup-capable.

The **Startup** checkbox in the Scripts UI is documented for scripts installed from the online scripts repository. Those selections are stored in the `gui.startup_scripts` preference (a list of script names).

For a script that only lives in a local Script Storage directory, this was not tested: whether that checkbox is offered, and whether putting the script name into `gui.startup_scripts` actually launches the bridge when Siril opens. If it does not start on launch, run `pyscript siril_bridge.py` from the console or the Scripts menu after Siril is open.
