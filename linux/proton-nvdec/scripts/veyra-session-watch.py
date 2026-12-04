#!/usr/bin/env python3
"""Keep Sunshine's Veyra (PS5) app alive while Moonlight is connected, and cleanly
quit Veyra (ending the Sunshine app session) as soon as Moonlight backs out."""

import argparse
import datetime
import os
import re
import signal
import subprocess
import sys
import time

LOG_PATH = "/home/steamheadless/.config/sunshine/sunshine.log"
STOP_CMD = "/home/steamheadless/.local/bin/veyra-stop"
DISCONNECT_GRACE_SEC = 3.0
NO_CONNECT_TIMEOUT_SEC = 45.0
VEYRA_START_GRACE_SEC = 20.0

TS_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})\.(\d{3})\]")

stopping = False


def stop_veyra():
    global stopping
    if stopping:
        return
    stopping = True
    try:
        subprocess.run([STOP_CMD], check=False, timeout=15)
    except Exception:
        pass


def handle_signal(_signum, _frame):
    stop_veyra()
    sys.exit(0)


def parse_line_ts(line):
    m = TS_RE.match(line)
    if not m:
        return None
    try:
        dt = datetime.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
        return dt.timestamp() + int(m.group(2)) / 1000.0
    except ValueError:
        return None


def veyra_running():
    r = subprocess.run(
        ["pgrep", "-f", "veyra_qml_ui[.]exe"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    return r.returncode == 0


def open_log_from_start(start_ts):
    """Open sunshine.log, inspect lines since start_ts - 5s, and return (fp, inode, saw_connect, connected, disconnected_after_connect)."""
    saw_connect = False
    connected = False
    disconnected_after = False
    if not os.path.exists(LOG_PATH):
        return None, None, False, False, False

    fp = open(LOG_PATH, "r", encoding="utf-8", errors="replace")
    st = os.fstat(fp.fileno())
    # Scan the tail (up to 64 KB) for events belonging to this session launch.
    seek_pos = max(0, st.st_size - 65536)
    fp.seek(seek_pos)
    if seek_pos > 0:
        fp.readline()  # discard partial line
    for line in fp:
        ts = parse_line_ts(line)
        if ts is not None and ts < start_ts - 5.0:
            continue
        if "Info: CLIENT CONNECTED" in line:
            saw_connect = True
            connected = True
            disconnected_after = False
        elif "Info: CLIENT DISCONNECTED" in line or "Info: Executing Undo Cmd:" in line:
            if saw_connect:
                connected = False
                disconnected_after = True
    return fp, st.st_ino, saw_connect, connected, disconnected_after


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start-ts", type=float, default=time.time())
    args = parser.parse_args()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    launch_mono = time.monotonic()
    fp, inode, saw_connect, connected, disconnected_after = open_log_from_start(args.start_ts)
    disconnect_deadline = (time.monotonic() + DISCONNECT_GRACE_SEC) if disconnected_after else None
    last_proc_check = launch_mono

    try:
        while True:
            # Handle log creation or rotation/truncation.
            try:
                cur_st = os.stat(LOG_PATH)
                if fp is None or cur_st.st_ino != inode or cur_st.st_size < fp.tell():
                    if fp is not None:
                        fp.close()
                    fp = open(LOG_PATH, "r", encoding="utf-8", errors="replace")
                    inode = cur_st.st_ino
            except FileNotFoundError:
                pass

            if fp is not None:
                while True:
                    line = fp.readline()
                    if not line:
                        break
                    if "Info: CLIENT CONNECTED" in line:
                        saw_connect = True
                        connected = True
                        disconnect_deadline = None
                    elif "Info: CLIENT DISCONNECTED" in line or "Info: Executing Undo Cmd:" in line:
                        connected = False
                        if disconnect_deadline is None:
                            disconnect_deadline = time.monotonic() + DISCONNECT_GRACE_SEC

            now = time.monotonic()

            if disconnect_deadline is not None and now >= disconnect_deadline:
                stop_veyra()
                return 0

            if not saw_connect and (now - launch_mono) >= NO_CONNECT_TIMEOUT_SEC:
                stop_veyra()
                return 0

            if (now - launch_mono) >= VEYRA_START_GRACE_SEC and (now - last_proc_check) >= 1.0:
                last_proc_check = now
                if not veyra_running():
                    return 0

            time.sleep(0.25)
    finally:
        if fp is not None:
            fp.close()


if __name__ == "__main__":
    sys.exit(main())
