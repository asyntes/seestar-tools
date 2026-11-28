#!/usr/bin/env python3
"""Read-only ASCOM Alpaca logger for a ZWO Seestar on the local LAN.

Uses HTTP GET only. Never PUTs/POSTs, never connects, slews, exposes,
or otherwise changes device state. Optional --sync copies new JPG/FIT
files from a local or already-mounted source into a destination folder;
it never writes to the source.
"""

from __future__ import annotations

import argparse
import os
import csv
import json
import shutil
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from seestar_paths import local_relative_path

DEFAULT_HOST = os.environ.get("SEESTAR_HOST", "192.168.1.39")
DEFAULT_DEST = os.environ.get("SEESTAR_DEST", r"D:\Seestar S50 Pro")
DEFAULT_BASE = os.environ.get("SEESTAR_ALPACA_URL", f"http://{DEFAULT_HOST}:32323")
DEFAULT_LOG_DIR = os.environ.get("SEESTAR_LOG_DIR", str(Path(DEFAULT_DEST) / "logs"))
DEFAULT_SYNC_DEST = os.environ.get("SEESTAR_SYNC_DEST", DEFAULT_DEST)
CLIENT_ID = 1
USER_AGENT = "seestar-logger/1.0 (read-only GET)"
MEDIA_EXTS = {".jpg", ".jpeg", ".fit", ".fits", ".mp4", ".mov", ".avi"}

# Curated GET properties. imagearray and other bulky/parameterized
# "do work" endpoints are intentionally omitted.
COMMON_PROPERTIES = [
    "connected",
    "name",
    "description",
    "driverinfo",
    "driverversion",
    "interfaceversion",
    "supportedactions",
]

DEVICE_PROPERTIES = {
    "telescope": [
        "alignmentmode",
        "altitude",
        "aperturearea",
        "aperturediameter",
        "athome",
        "atpark",
        "azimuth",
        "canfindhome",
        "canpark",
        "canpulseguide",
        "cansetdeclinationrate",
        "cansetguiderates",
        "cansetpark",
        "cansetpier",
        "cansetrightascensionrate",
        "cansettracking",
        "canslew",
        "canslewaltaz",
        "canslewaltazasync",
        "canslewasync",
        "cansync",
        "cansyncaltaz",
        "canunpark",
        "declination",
        "declinationrate",
        "doesrefraction",
        "equatorialsystem",
        "focallength",
        "guideratedeclination",
        "guideraterightascension",
        "ispulseguiding",
        "rightascension",
        "rightascensionrate",
        "sideofpier",
        "siderealtime",
        "siteelevation",
        "sitelatitude",
        "sitelongitude",
        "slewsettletime",
        "slewing",
        "tracking",
        "trackingrate",
        "trackingrates",
        "utcdate",
    ],
    "camera": [
        "bayeroffsetx",
        "bayeroffsety",
        "binx",
        "biny",
        "camerastate",
        "cameraxsize",
        "cameraysize",
        "canabortexposure",
        "canasymmetricbin",
        "canfastreadout",
        "cangetcoolerpower",
        "canpulseguide",
        "cansetccdtemperature",
        "cansetgain",
        "cansetoffset",
        "canstopexposure",
        "ccdtemperature",
        "cooleron",
        "coolerpower",
        "electronsperadu",
        "exposuremax",
        "exposuremin",
        "exposureresolution",
        "fullwellcapacity",
        "gain",
        "gainmax",
        "gainmin",
        "gains",
        "hasshutter",
        "heatsinktemperature",
        "imageready",
        "ispulseguiding",
        "lastexposureduration",
        "lastexposurestarttime",
        "maxadu",
        "maxbinx",
        "maxbiny",
        "numx",
        "numy",
        "offset",
        "offsetmax",
        "offsetmin",
        "offsets",
        "percentcompleted",
        "pixelsizex",
        "pixelsizey",
        "readoutmode",
        "readoutmodes",
        "sensorname",
        "sensortype",
        "setccdtemperature",
        "startx",
        "starty",
        "subexposureduration",
    ],
    "focuser": [
        "absolute",
        "ismoving",
        "maxincrement",
        "maxstep",
        "position",
        "stepsize",
        "tempcomp",
        "tempcompavailable",
        "temperature",
    ],
    "filterwheel": [
        "focusoffsets",
        "names",
        "position",
    ],
    "switch": [
        "maxswitch",
    ],
    "covercalibrator": [
        "brightness",
        "calibratorchanging",
        "calibratorstate",
        "covermoving",
        "coverstate",
        "maxbrightness",
    ],
    "rotator": [
        "canreverse",
        "isomoving",
        "mechanicalposition",
        "position",
        "reverse",
        "stepsize",
        "targetposition",
    ],
    "observingconditions": [
        "averageperiod",
        "cloudcover",
        "dewpoint",
        "humidity",
        "pressure",
        "rainrate",
        "skybrightness",
        "skyquality",
        "skytemperature",
        "starfwhm",
        "temperature",
        "winddirection",
        "windgust",
        "windspeed",
    ],
}

SWITCH_ITEM_PROPERTIES = [
    "canwrite",
    "getswitch",
    "getswitchdescription",
    "getswitchname",
    "getswitchvalue",
    "minswitchvalue",
    "maxswitchvalue",
    "switchstep",
]


def json_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


class AlpacaClient:
    def __init__(self, base: str, timeout: float) -> None:
        self.base = base.rstrip("/")
        self.timeout = timeout
        self._tx = 0

    def next_tx(self) -> int:
        self._tx += 1
        return self._tx

    def get(self, path: str, extra: dict[str, Any] | None = None) -> dict[str, Any]:
        params = {
            "ClientID": CLIENT_ID,
            "ClientTransactionID": self.next_tx(),
        }
        if extra:
            params.update(extra)
        url = self.base + path
        if params:
            url = url + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(
            url,
            method="GET",
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        )
        t0 = time.perf_counter()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8", "replace")
                elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
                try:
                    body = json.loads(raw) if raw else {}
                except json.JSONDecodeError as exc:
                    return {
                        "ok": False,
                        "url": url,
                        "http_status": getattr(resp, "status", 200),
                        "error_number": "",
                        "error_message": "invalid JSON: " + str(exc),
                        "value": "",
                        "raw": raw[:2000],
                        "elapsed_ms": elapsed_ms,
                    }
                err_n = body.get("ErrorNumber", 0)
                err_m = body.get("ErrorMessage", "") or ""
                return {
                    "ok": err_n == 0,
                    "url": url,
                    "http_status": getattr(resp, "status", 200),
                    "error_number": err_n,
                    "error_message": err_m,
                    "value": body.get("Value", ""),
                    "raw": body,
                    "elapsed_ms": elapsed_ms,
                }
        except urllib.error.HTTPError as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            raw = ""
            try:
                raw = exc.read().decode("utf-8", "replace")
            except Exception:
                raw = str(exc)
            return {
                "ok": False,
                "url": url,
                "http_status": exc.code,
                "error_number": "",
                "error_message": "HTTP " + str(exc.code) + " " + (exc.reason or ""),
                "value": "",
                "raw": raw[:2000],
                "elapsed_ms": elapsed_ms,
            }
        except Exception as exc:
            elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
            return {
                "ok": False,
                "url": url,
                "http_status": "",
                "error_number": "",
                "error_message": type(exc).__name__ + ": " + str(exc),
                "value": "",
                "raw": "",
                "elapsed_ms": elapsed_ms,
            }


def row(
    kind: str,
    device_type: str,
    device_number: Any,
    device_name: str,
    prop: str,
    result: dict[str, Any],
) -> dict[str, Any]:
    now_utc = datetime.now(timezone.utc)
    now_local = datetime.now().astimezone()
    return {
        "timestamp_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z",
        "timestamp_local": now_local.isoformat(timespec="milliseconds"),
        "kind": kind,
        "device_type": device_type,
        "device_number": device_number if device_number != "" else "",
        "device_name": device_name,
        "property": prop,
        "http_status": result.get("http_status", ""),
        "error_number": result.get("error_number", ""),
        "error_message": result.get("error_message", ""),
        "value": json_value(result.get("value", "")),
        "elapsed_ms": result.get("elapsed_ms", ""),
        "url": result.get("url", ""),
        "ok": "1" if result.get("ok") else "0",
    }


def poll(client: AlpacaClient) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []

    def record(item: dict[str, Any]) -> None:
        rows.append(item)
        if item["ok"] != "1":
            errors.append(item)

    for path, prop in (
        ("/management/v1/apiversions", "apiversions"),
        ("/management/v1/description", "description"),
        ("/management/v1/configureddevices", "configureddevices"),
    ):
        result = client.get(path)
        record(row("management", "", "", "", prop, result))

    devices = []
    cfg = rows[-1]
    if cfg["ok"] == "1" and cfg["value"]:
        try:
            devices = json.loads(cfg["value"]) if isinstance(cfg["value"], str) else cfg["value"]
        except json.JSONDecodeError:
            devices = []
    if not isinstance(devices, list):
        devices = []

    if not devices:
        # Fall back to the usual Seestar set if management did not list any.
        devices = [
            {"DeviceType": "Telescope", "DeviceNumber": 0, "DeviceName": "Telescope"},
            {"DeviceType": "Camera", "DeviceNumber": 0, "DeviceName": "Camera"},
            {"DeviceType": "Focuser", "DeviceNumber": 0, "DeviceName": "Focuser"},
            {"DeviceType": "FilterWheel", "DeviceNumber": 0, "DeviceName": "FilterWheel"},
            {"DeviceType": "Switch", "DeviceNumber": 0, "DeviceName": "Switch"},
        ]

    for dev in devices:
        dtype = str(dev.get("DeviceType", "") or "")
        dnum = dev.get("DeviceNumber", 0)
        dname = str(dev.get("DeviceName", "") or "")
        key = dtype.lower()
        props = list(COMMON_PROPERTIES) + list(DEVICE_PROPERTIES.get(key, []))
        for prop in props:
            path = f"/api/v1/{key}/{dnum}/{prop}"
            result = client.get(path)
            record(row("device", dtype, dnum, dname, prop, result))

        if key == "switch":
            max_result = None
            for item in reversed(rows):
                if (
                    item["device_type"] == dtype
                    and str(item["device_number"]) == str(dnum)
                    and item["property"] == "maxswitch"
                ):
                    max_result = item
                    break
            max_n = 0
            if max_result and max_result["ok"] == "1":
                try:
                    max_n = int(json.loads(max_result["value"]) if isinstance(max_result["value"], str) and max_result["value"].startswith("[") else max_result["value"])
                except (TypeError, ValueError, json.JSONDecodeError):
                    try:
                        max_n = int(max_result["value"])
                    except (TypeError, ValueError):
                        max_n = 0
            for idx in range(max_n):
                for prop in SWITCH_ITEM_PROPERTIES:
                    path = f"/api/v1/{key}/{dnum}/{prop}"
                    result = client.get(path, extra={"Id": idx})
                    record(
                        row(
                            "device",
                            dtype,
                            dnum,
                            dname,
                            f"{prop}[{idx}]",
                            result,
                        )
                    )

    return rows, errors


def write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "timestamp_utc",
        "timestamp_local",
        "kind",
        "device_type",
        "device_number",
        "device_name",
        "property",
        "http_status",
        "error_number",
        "error_message",
        "value",
        "elapsed_ms",
        "url",
        "ok",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")



def is_sync_candidate(path: Path) -> bool:
    """Copy photos, FITS, and videos; skip Seestar *_thn.jpg thumbnails."""
    name = path.name.lower()
    if name.endswith("_thn.jpg") or name.endswith("_thn.jpeg"):
        return False
    return path.suffix.lower() in MEDIA_EXTS


def sync_images(source: Path, dest: Path) -> dict[str, int]:
    if not source.exists():
        raise FileNotFoundError(f"sync source not found: {source}")
    dest.mkdir(parents=True, exist_ok=True)
    copied = skipped = errors = 0
    for src_file in source.rglob("*"):
        if not src_file.is_file():
            continue
        if not is_sync_candidate(src_file):
            continue
        try:
            rel = src_file.relative_to(source)
        except ValueError:
            rel = Path(src_file.name)
        mapped = local_relative_path(rel)
        if not mapped.parts:
            continue
        dst_file = dest / mapped
        try:
            src_stat = src_file.stat()
            # Skip files that may still be growing.
            if (time.time() - src_stat.st_mtime) < 5:
                skipped += 1
                continue
            if dst_file.exists() and dst_file.stat().st_size == src_stat.st_size:
                skipped += 1
                continue
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_file, dst_file)
            copied += 1
        except Exception:
            errors += 1
    return {"copied": copied, "skipped": skipped, "errors": errors}


def print_report(rows: list[dict[str, Any]], errors: list[dict[str, Any]], csv_path: Path) -> None:
    print("Seestar Alpaca logger (one-shot, GET only)")
    print(f"CSV: {csv_path}")
    print(f"Rows: {len(rows)}   Errors: {len(errors)}")
    print("")

    current = None
    for item in rows:
        key = (item["kind"], item["device_type"], str(item["device_number"]), item["device_name"])
        if key != current:
            current = key
            if item["kind"] == "management":
                print("Management")
            else:
                label = f"{item['device_type']} {item['device_number']}"
                if item["device_name"]:
                    label += f" ({item['device_name']})"
                print(label)
        status = "OK" if item["ok"] == "1" else "ERROR"
        value = item["value"]
        if len(value) > 160:
            value = value[:157] + "..."
        extra = ""
        if item["ok"] != "1":
            bits = []
            if item["error_number"] != "" and item["error_number"] is not None:
                bits.append(f"ErrorNumber={item['error_number']}")
            if item["error_message"]:
                bits.append(str(item["error_message"]))
            extra = "  " + "; ".join(bits)
        print(f"  {item['property']}: {status} {value}{extra}")

    print("")
    print("Erroring properties")
    if not errors:
        print("  (none)")
    else:
        for item in errors:
            where = item["property"]
            if item["device_type"]:
                where = f"{item['device_type']} {item['device_number']} {item['property']}"
            print(
                f"  - {where}: http={item['http_status']} "
                f"ErrorNumber={item['error_number']} {item['error_message']} "
                f"value={item['value']}"
            )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Read-only ASCOM Alpaca logger for a Seestar (GET only)."
    )
    parser.add_argument(
        "--host",
        default=DEFAULT_HOST,
        help="Seestar hostname or IP (default: env SEESTAR_HOST or 192.168.1.39)",
    )
    parser.add_argument(
        "--base",
        default=None,
        help="Alpaca base URL (default: env SEESTAR_ALPACA_URL or http://<host>:32323)",
    )
    parser.add_argument(
        "--log-dir",
        default=DEFAULT_LOG_DIR,
        help="Directory for CSV/JSON logs",
    )
    parser.add_argument("--timeout", type=float, default=5.0, help="HTTP timeout in seconds")
    parser.add_argument(
        "--sync",
        action="store_true",
        default=False,
        help="Copy new photos, FITS, and videos from --sync-source into --sync-dest (off by default; skips *_thn.jpg thumbnails)",
    )
    parser.add_argument(
        "--sync-source",
        default="",
        help="Source folder (SMB path or USB drive), used only with --sync",
    )
    parser.add_argument(
        "--sync-dest",
        default=DEFAULT_SYNC_DEST,
        help="Destination folder for copied images",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.base:
        args.base = os.environ.get("SEESTAR_ALPACA_URL", f"http://{args.host}:32323")
    log_dir = Path(args.log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S")
    csv_path = log_dir / f"seestar_alpaca_{stamp}.csv"
    json_path = log_dir / f"seestar_alpaca_{stamp}.json"

    client = AlpacaClient(args.base, timeout=args.timeout)
    rows, errors = poll(client)
    write_csv(csv_path, rows)
    write_json(
        json_path,
        {
            "base": args.base,
            "csv": str(csv_path),
            "row_count": len(rows),
            "error_count": len(errors),
            "rows": rows,
        },
    )
    print_report(rows, errors, csv_path)
    print(f"JSON: {json_path}")

    if args.sync:
        if not args.sync_source:
            print("ERROR: --sync requires --sync-source (SMB path or USB drive letter).")
            print("No SMB/guest/signing policies were changed.")
            return 2
        try:
            stats = sync_images(Path(args.sync_source), Path(args.sync_dest))
        except Exception as exc:
            print(f"ERROR: sync failed: {exc}")
            return 3
        print(
            f"Sync (copy-only) into {args.sync_dest}: "
            f"copied={stats['copied']} skipped={stats['skipped']} errors={stats['errors']}"
        )

    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
