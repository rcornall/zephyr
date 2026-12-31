"""Drives Bluetooth profiles between the two boards and checks what the analyzer makes of them.

    python scripts/profiles.py classic            all Classic scenarios
    python scripts/profiles.py classic hfp avrcp  some of them
    python scripts/profiles.py le --out DIR       captures and results in DIR

The boards need the firmware of apps/profiles. Each scenario resets them, records its own capture and compares the
decoded packets with the commands that were given. Keys are loaded into the analyzer and not written anywhere.
"""
import argparse
import array
import base64
import importlib
import io
import json
import os
import re
import signal
import statistics
import sys
import time
import traceback
import wave
from pathlib import Path

from boards import open_boards

REPO = Path(os.environ.get("BTCHAN_REPO", Path.home() / "wd/bt-analyzer"))
sys.path.insert(0, os.environ.get("BTCHAN_CLIENT", str(REPO / "clients/python")))
from analyzer import Analyzer  # noqa: E402

KEY = re.compile(r"\b[0-9a-f]{32}\b")
REFUSED = re.compile(r"unknown parameter|Subcommands:|wrong parameter|command not found|[Ff]ail|\berr(or)?\b(?! 0)|not connected|Invalid|No buf", re.I)
BOOT = 2.2


def text(fields):
    """The decoded fields of a record on one line."""
    out = []
    for f in fields or []:
        out.append(f"{f['n']}: {f['v']}" if f.get("v") else f["n"])
        out.append(text(f.get("c")))
    return " | ".join(o for o in out if o)


def settle(board, quiet=0.25, limit=3):
    """Waits until the board has printed everything."""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        n = len(board.lines)
        time.sleep(quiet)
        board.read()
        if len(board.lines) == n:
            return


class Bench:
    def __init__(self, name, a, b, analyzer, out):
        self.name, self.a, self.b, self.an, self.out = name, a, b, analyzer, out
        self.checks, self.notes, self.keys = [], [], {}
        self.tone = None  # Hz, when the scenario plays one

    def start(self):
        for x in (self.a, self.b):
            x.reset()
        time.sleep(BOOT)
        for x in (self.a, self.b):
            x.send("bt init")
        for x in (self.a, self.b):
            m = x.expect(r"Identity: P:(\S+)", 8)
            if not m or not x.expect("Bluetooth initialized", 5):
                raise RuntimeError(f"board {x.name} did not start")
            x.address = m[1]

    def do(self, board, command, expect=None, timeout=4, peer=None, quiet=False, need=False):
        """Runs a command. `expect` is awaited on this board and `peer` on the other one. `need`: no use going on without."""
        other = self.b if board is self.a else self.a
        other.read()
        other.at = len(other.lines)
        board.send(command)
        if expect is None:
            time.sleep(0.25)
            board.read()
        m = board.expect(expect, timeout) if expect else None
        said = " / ".join(t for _, t in board.lines[board.at + 1:] if t != command)
        if expect and not m:
            self.notes.append(f"{board.name}: `{command}`: no `{expect}`, got: {said[:160] or 'nothing'}")
            if need:
                raise RuntimeError(f"`{command}` did not work")
        elif not expect and REFUSED.search(said) and not quiet:
            self.notes.append(f"{board.name}: `{command}`: {said[:160]}")
        if peer:
            p = other.expect(peer, timeout)
            if not p:
                self.notes.append(f"{other.name}: no `{peer}` after `{command}`")
                if need:
                    raise RuntimeError(f"`{command}` did not work")
            return p if not expect else m
        return m

    def air(self, what, *patterns, count=1):
        """A packet whose summary and fields match all patterns should be in the capture."""
        self.checks.append((what, [re.compile(p) for p in patterns], count))

    def exchange(self, client, command, server, answer, before=None, limit=12):
        """An OBEX operation. Both sides go on for as long as the client is told to continue."""
        for _ in range(limit):
            for board, line in ((client, command), (server, answer)):
                if before:
                    self.do(board, before, quiet=True)
                seen = len(client.lines)
                self.do(board, line)
            m = None
            end = time.monotonic() + 1.5
            while not m and time.monotonic() < end:
                time.sleep(0.05)
                client.read()
                for _, said in client.lines[seen:]:
                    m = re.search(r"(?:rsp_code|result) (\w+)", said) or m
            settle(client)
            settle(server)
            if not m or m[1] != "Continue":
                return

    def load_keys(self):
        """Hands the keys of the boards to the analyzer, which decodes the capture so far again."""
        found = {}
        for x in (self.a, self.b):
            x.send("keys")
            x.expect("Keys done", 3)
            for _, line in x.lines[x.at:]:
                if m := re.match(r"Link key (\S+)", line):
                    found.setdefault("link", {})[m[1]] = 1
                elif m := re.match(r"(LTK|IRK) (\S+)", line):
                    found.setdefault(m[1].lower(), {})[m[2]] = 1
        new = {k: sorted({*self.keys.get(k, []), *found.get(k, [])}) for k in {*self.keys, *found}}
        if new and new != self.keys:
            self.keys = new
            self.an.call("redecode", capture=self.an.call("info")["capture"], **new)

    def voices(self, info):
        """The decoded audio of all streams, in parts of up to five seconds."""
        start = 0
        while start < info["total"]:
            batch = self.an.audio_tracks(start)
            start = batch["next"]
            for track in batch["tracks"]:
                for t0, t1, *_ in (s for s in track["spans"] if s[1] > s[0]):
                    yield self.an.audio_window(info["capture"], track["track"], t0, min(t1, t0 + 5 * 96_000_000))

    def judge(self):
        info = self.an.call("info")
        ids = {x.address.lower() for x in (self.a, self.b)}
        links = self.an.call("links")
        ours = {d["id"] for d in links["devices"] if any(i in d["label"] or i[9:] in d["label"] for i in ids)}
        mine = {n for d in links["devices"] if d["id"] in ours for n in d["links"]}
        rows = [(r, f"{r.get('summary', '')} || {text(r.get('decode'))}") for r in self.an.records(decode=True)
                if r.get("link") in mine or any(i in r.get("summary", "") for i in ids)]
        results = []
        for what, patterns, count in self.checks:
            hits = [r for r, t in rows if all(p.search(t) for p in patterns)]
            results.append({"what": what, "ok": len(hits) >= count, "found": len(hits), "wanted": count,
                            "row": hits[0]["index"] if hits else None})
        if self.tone:
            heard = max((pitch(a) for a in self.voices(info)), key=lambda h: h[1], default=(0, 0, "no audio"))
            results.append({"what": f"Sound of {self.tone} Hz", "ok": abs(heard[0] - self.tone) < 30 and heard[1] > 0.5,
                            "found": f"{heard[0]:.0f} Hz for {heard[1]:.1f} s, {heard[2]}", "wanted": self.tone, "row": None})
        activity = [f"{e['profile']} {e['group']['label']} [{e['outcome']}]" for e in self.an.activities()
                    if e["group"].get("link") in mine]
        return {"scenario": self.name, "checks": results, "notes": self.notes, "packets": len(rows),
                "encrypted": sum("encrypted" in t.lower() and "decrypted" not in t.lower() for _, t in rows),
                "phantoms": info.get("phantoms"), "activity": activity, "rows": rows}


def pitch(audio):
    """The usual frequency of the loud parts, from the zero crossings, how long they are, and the codec."""
    with wave.open(io.BytesIO(base64.b64decode(audio["wav"]))) as w:
        rate = w.getframerate()
        pcm = array.array("h", w.readframes(w.getnframes()))[::w.getnchannels()]
    part = rate // 20
    found = []
    for i in range(0, len(pcm) - part, part):
        x = pcm[i:i + part]
        if max(x) > 1000:
            found.append(sum(a < 0 <= b for a, b in zip(x, x[1:])) * rate / part)
    return (statistics.median(found) if found else 0, len(found) / 20, audio["codec"])


def run(name, scenario, a, b, args):
    path = args.out / f"{name}.btcap"
    an = Analyzer.launch(args.btchan, address=f"127.0.0.1:{args.port}")
    try:
        t = Bench(name, a, b, an, args.out)
        an.open(args.source, uart=args.uart, record=str(path))
        try:
            t.start()
            scenario(t)
        except Exception as e:  # noqa: BLE001 - one scenario must not end the run
            t.notes.append(f"stopped: {e}")
            if not isinstance(e, RuntimeError):
                traceback.print_exc()
        time.sleep(0.5)
        result = t.judge()
        if args.hook:
            sys.path.insert(0, str(Path(args.hook).parent))
            importlib.import_module(Path(args.hook).stem).after(t, result, args)
    finally:
        an.close()
    for x in (a, b):
        x.read()
        console = "\n".join(KEY.sub("<key>", line) for _, line in x.lines)
        (args.out / f"{name}.{x.name}.txt").write_text(console)
    with open(args.out / f"{name}.rows.txt", "w") as f:
        for r, line in result.pop("rows"):
            f.write(f"{r['index']} {r['t'] / 96e6:.6f} {line}\n")
    (args.out / f"{name}.json").write_text(json.dumps(result, indent=1))
    good = sum(c["ok"] for c in result["checks"])
    print(f"{name}: {good} of {len(result['checks'])} decoded, {result.get('packets', 0)} packets", flush=True)
    for c in result["checks"]:
        if not c["ok"]:
            print(f"  missing: {c['what']} ({c['found']} of {c['wanted']})")
    for n in result["notes"]:
        print(f"  note: {n}", flush=True)
    return result


LOOP_CAPTURE_S = 30 * 60


def loop(names, scenarios, a, b, args):
    """Runs the scenarios again and again on one server, for watching. Nothing is recorded or checked."""
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())
    an = Analyzer.launch(args.btchan, address=f"127.0.0.1:{args.port}")
    try:
        opened = None
        while True:
            # A new capture empties the view of whoever is watching.
            if opened is None or time.monotonic() - opened > LOOP_CAPTURE_S:
                an.open(args.source, uart=args.uart)
                opened, keys = time.monotonic(), {}
            for name in names:
                t = Bench(name, a, b, an, args.out)
                t.keys = keys
                try:
                    t.start()
                    scenarios[name](t)
                except RuntimeError as e:
                    print(f"{name}: {e}", flush=True)
                keys = t.keys
                time.sleep(2)
    finally:
        # Viewers would keep it running.
        an._server.terminate()
        an.close()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("set", choices=["classic", "le", "legacy"])
    p.add_argument("scenarios", nargs="*")
    p.add_argument("--out", type=Path, default=Path(__file__).parent.parent / "bench-runs/profiles")
    p.add_argument("--source", default="udp:5002")
    p.add_argument("--uart", default="/dev/ttyUSB1")
    p.add_argument("--port", type=int, default=7991)
    p.add_argument("--btchan", default=str(REPO / "target/release/btchan"))
    p.add_argument("--hook", help="Python file whose after(bench, result, args) runs while the capture is open")
    p.add_argument("--loop", action="store_true", help="repeat the scenarios on one live capture until stopped")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    scenarios = importlib.import_module(f"profiles_{args.set}").SCENARIOS
    if unknown := set(args.scenarios) - set(scenarios):
        p.error(f"no scenario {', '.join(sorted(unknown))}. There are: {', '.join(scenarios)}")
    a, b = open_boards()
    if args.loop:
        return loop(args.scenarios or list(scenarios), scenarios, a, b, args)
    results = [run(n, scenarios[n], a, b, args) for n in args.scenarios or scenarios]
    good, all_ = (sum(f(r["checks"]) for r in results) for f in (lambda c: sum(x["ok"] for x in c), len))
    print(f"total: {good} of {all_} decoded")


if __name__ == "__main__":
    main()
