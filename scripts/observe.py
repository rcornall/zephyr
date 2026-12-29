import select
import argparse
from pathlib import Path
import time
from contextlib import ExitStack
import serial

parser = argparse.ArgumentParser()
parser.add_argument("test", choices=["echo", "a2dp"])
parser.add_argument("seconds", type=float)
parser.add_argument("--reset", action="store_true")
args = parser.parse_args()
roles = ("sink", "source") if args.test == "a2dp" else ("responder", "initiator")
devices = Path("ports.local").read_text().splitlines()

with ExitStack() as stack:
    ports = {}
    for role, device in zip(roles, devices, strict=True):
        port = serial.Serial(baudrate=115200, timeout=0.05, exclusive=True)
        port.dtr = port.rts = False
        port.port = device
        port.open()
        ports[stack.enter_context(port)] = role
    if args.reset:
        for port in ports:
            port.rts = True
            time.sleep(0.12)
            port.rts = False
            time.sleep(0.35)
    start = time.monotonic()
    while (elapsed := time.monotonic() - start) < args.seconds:
        for port in select.select(list(ports), [], [], 0.2)[0]:
            line = port.readline().decode(errors="replace").strip()
            if line:
                print(f"{time.monotonic()-start:.3f} {ports[port]} {line}", flush=True)
