"""The two ESP32 boards with the shell of apps/profiles."""
import re
import time
from pathlib import Path

import serial

BAUD = 115200
PROMPT = re.compile(r"uart:~\$ ")


class Board:
    def __init__(self, name, device):
        self.name, self.lines, self.buf, self.at = name, [], b"", 0
        self.port = serial.Serial(baudrate=BAUD, timeout=0, exclusive=True)
        self.port.dtr = self.port.rts = False
        self.port.port = device
        self.port.open()

    def reset(self):
        self.port.rts = True
        time.sleep(0.12)
        self.port.reset_input_buffer()
        self.port.rts = False
        self.lines, self.buf, self.at = [], b"", 0

    def read(self):
        """Takes in what the board has printed. Lines are kept as (time, text)."""
        self.buf += self.port.read(1 << 16)
        *done, self.buf = self.buf.split(b"\n")
        now = time.monotonic()
        for line in done:
            text = PROMPT.sub("", re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", line.decode(errors="replace")).strip("\r\n "))
            if text:
                self.lines.append((now, text))

    def send(self, command):
        """The next expect() looks from here."""
        self.read()
        self.at = len(self.lines)
        self.lines.append((time.monotonic(), f"> {command}"))
        # The shell's receive buffer is small.
        for i in range(0, len(command) + 1, 64):
            self.port.write((command + "\r")[i:i + 64].encode())
            self.port.flush()
            if len(command) > 64:
                time.sleep(0.02)

    def expect(self, pattern, timeout=5):
        """The first match in a line printed since the last send(), or None."""
        end = time.monotonic() + timeout
        seen = self.at
        while True:
            self.read()
            for i in range(seen, len(self.lines)):
                text = self.lines[i][1]
                if not text.startswith("> ") and (m := re.search(pattern, text)):
                    return m
            seen = len(self.lines)
            if time.monotonic() > end:
                return None
            time.sleep(0.01)


def open_boards(names=("a", "b")):
    devices = (Path(__file__).parent.parent / "ports.local").read_text().splitlines()
    return [Board(n, d) for n, d in zip(names, devices, strict=True)]
