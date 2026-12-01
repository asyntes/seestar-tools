# Seestar tools (read-only logger and local sync)

GET-only ASCOM Alpaca logger for a ZWO Seestar on the local network. It never sends PUT, POST, PATCH, or DELETE, and it never connects, slews, or starts an exposure.

## Configuration

The default Seestar address is a LAN IP you can override. Do not commit machine-specific paths or hostnames.

| Setting | CLI | Environment | Default |
| --- | --- | --- | --- |
| Seestar host | `--host` | `SEESTAR_HOST` | `192.168.1.39` |
| Alpaca URL | `--base` | `SEESTAR_ALPACA_URL` | `http://<host>:32323` |
| Local media root | `--sync-dest` / `--dest` | `SEESTAR_DEST` | `D:\Seestar S50 Pro` |
| Log directory | `--log-dir` | `SEESTAR_LOG_DIR` | `<dest>\logs` |

Example:

```
set SEESTAR_HOST=192.168.1.39
python seestar_logger.py --host 192.168.1.39
python seestar_logger.py --base http://192.168.1.39:32323
python smb_copy_once.py --host 192.168.1.39 --dest "D:\Seestar S50 Pro"
```

## Files

- `seestar_logger.py` — Alpaca logger (Python 3.12, standard library only)
- `seestar_paths.py` — local folder mapping (configurable aliases and suffixes)
- `smb_copy_once.py` — optional userspace SMB guest copy when Windows blocks guest shares
- [`siril/`](siril/README.md) — local Siril command bridge (`siril_bridge`)
- CSV/JSON logs default to `<dest>\logs\`
- Photos and videos default to `<dest>\<Object>\Photos\` and `...\Videos\`

## Local folder layout

There is no local `MyWorks` folder. Each object gets one folder directly under the destination root, with photos in `Photos` and videos in `Videos`.

| Seestar folder (under MyWorks) | Local folder |
| --- | --- |
| `Solar_photo`, `Solar` (images) | `Sun\Photos\` |
| `Solar_video` (videos) | `Sun\Videos\` |
| `Lunar_photo`, `Lunar` (images) | `Moon\Photos\` |
| `Lunar_video` (videos) | `Moon\Videos\` |
| `M 45`, `M45` (images) | `M45\Photos\` |
| `M 45_sub` | `M45\subs\` |

Rules (see `OBJECT_ALIASES` and `FOLDER_SUFFIXES` in `seestar_paths.py`):

- Strip trailing `_photo`, `_video`, and `_sub` / `_subs` from the Seestar folder name.
- Map `Solar` → `Sun` and `Lunar` → `Moon`. Add more names in `OBJECT_ALIASES`.
- Other targets keep their name, with spaces removed (`M 45` → `M45`).
- Files go in `<Object>\Photos\` (`.jpg`, `.jpeg`, `.fit`, `.fits`) or `<Object>\Videos\` (`.mp4`, `.mov`, `.avi`).
- Raw frames from `*_sub` folders stay in `<Object>\subs\` (not under Photos/Videos).

## Run a one-shot poll

```
python seestar_logger.py
```

Useful flags:

```
python seestar_logger.py --host 192.168.1.39
python seestar_logger.py --log-dir "D:\Seestar S50 Pro\logs"
python seestar_logger.py --timeout 5
```

Enable Alpaca first in the official app: Me → Device Management → Assistive Features → Seestar Alpaca.

## Optional media sync (disabled by default)

`--sync` copies new photos (`.jpg`, `.jpeg`), FITS (`.fit`, `.fits`), and videos (`.mp4`, `.mov`, `.avi`) from a source folder you already have access to (a mounted SMB path, or a USB drive letter) into `<dest>\<Object>\Photos\` or `...\Videos\`. Seestar thumbnail files named `*_thn.jpg` are skipped. It is copy-only: it never deletes, renames, or writes on the source. Files that already exist locally with the same size are skipped. Files modified in the last 5 seconds are skipped so a still-growing file is not copied mid-write.

```
python seestar_logger.py --sync --sync-source "E:\MyWorks"
python seestar_logger.py --sync --sync-source "\\192.168.1.39\EMMC Images\MyWorks"
```

If Windows blocks guest SMB access, do not change SMB/guest/signing policies from this tool. Use `smb_copy_once.py` (userspace guest client), a USB cable, or the official app instead.

Install optional SMB helpers with:

```
pip install -r requirements.txt
```

`smb_copy_once.py` will also look for a local `lib\` folder next to the script if you vendor packages there. That folder is gitignored and must not be committed.

## Siril bridge

[`siril/siril_bridge.py`](siril/siril_bridge.py) runs inside an open Siril session and accepts commands from a client on this PC. Install, usage, and security notes are in [siril/README.md](siril/README.md).

## Notes

- This is unofficial logging of ZWO's official Alpaca HTTP API.
- A non-zero exit code means at least one property returned an error or the request failed. The CSV still lists every result.
