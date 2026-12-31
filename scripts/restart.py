"""Restart the A2DP pair and load its new link key into an open btchan."""
import argparse
import os
import re
import select
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import serial

CLIENT = os.environ.get("BTCHAN_CLIENT", Path.home() / "wd/bt-analyzer/clients/python")
ROLES = ("sink", "source")
KEY = re.compile(rb"Link key (([0-9a-f]{32})(?::[0-9A-F]{2}){12})")
# A trace can split a line: time, event 0xB701, age, level and the number of parts left come before each part.
PART = re.compile(rb".{8}\x01\xb7.{5}[\x00-\x02]", re.DOTALL)
AUDIO = re.compile(rb"SBC stream started|RX seq=")
BAUD = 115200
# The btan-trace snippet sends printk as text inside a binary trace, which can lose events. It can boot at BAUD.
TRACE_BAUD = 3000000


def find_key(data):
    at = data.find(b"Link key ")
    return KEY.match(PART.sub(b"", data[at:at + 200])) if at >= 0 else None


def restart(timeout=15):
    """Resets the sink, then the source. Returns the link key once a board has printed it and the audio runs."""
    devices = Path("ports.local").read_text().splitlines()
    with ExitStack() as stack:
        ports, output = {}, {role: b"" for role in ROLES}
        for role, device in zip(ROLES, devices, strict=True):
            port = serial.Serial(baudrate=BAUD, timeout=0, exclusive=True)
            port.dtr = port.rts = False
            port.port = device
            port.open()
            ports[stack.enter_context(port)] = role
        for port in ports:
            port.rts = True
            time.sleep(0.12)
            port.reset_input_buffer()
            port.rts = False
            time.sleep(0.35)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            for port in select.select(list(ports), [], [], 0.2)[0]:
                data = port.read(1 << 16)
                output[ports[port]] += data
                # Consoles send ASCII, but for a few octets at the reset.
                if port.baudrate == BAUD and sum(c > 127 for c in output[ports[port]]) > 64:
                    port.baudrate = TRACE_BAUD
            found = [find_key(output[role]) for role in ROLES]
            keys = [m for m in found if m]
            if keys and AUDIO.search(output["sink"]):
                if len({m[2] for m in keys}) > 1:
                    sys.exit("The boards printed different link keys")
                return keys[-1][1].decode()
    sys.exit("The audio did not start" if keys else "No link key from either board")


def holders():
    """The programs that have a board's port open."""
    lines = []
    for role, device in zip(ROLES, Path("ports.local").read_text().splitlines()):
        for pid in subprocess.run(["fuser", device], capture_output=True, text=True).stdout.split():
            args = Path("/proc", pid, "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            lines.append(f"  {role}: pid {pid}, {args[:150].strip()}")
    return lines


def load(key):
    sys.path.insert(0, str(CLIENT))
    from analyzer import Analyzer

    try:
        analyzer = Analyzer.connect(name="esp-restart")
    except OSError:
        sys.exit("btchan is not open, key not loaded")
    with analyzer as a:
        info = a.call("info")
        if not info["live"] or info["done"]:
            sys.exit("btchan has no live capture, key not loaded")
        a.call("redecode", capture=info["capture"], link=[key])
        if not a.wait("AVDTP media", timeout=5):
            sys.exit("Key loaded, but no decrypted audio within 5 s")
    print("Key loaded, audio is decrypting")


parser = argparse.ArgumentParser(prog="esp-restart", description=__doc__)
parser.add_argument("--no-load", action="store_true", help="only print the link key")
args = parser.parse_args()
try:
    key = restart()
except serial.SerialException as e:
    if users := holders():
        sys.exit("\n".join(["A board's serial port is in use. Close this first, or wait for it to finish:", *users]))
    sys.exit(f"Cannot use a board's serial port: {e}")
print(f"Link key {key}", flush=True)
if not args.no_load:
    load(key)
