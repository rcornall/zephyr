import collections
import re
import statistics
import sys
from pathlib import Path

text = Path(sys.argv[1]).read_text(errors="replace")
streams = {"initiator tx": {}, "responder rx": {}, "initiator rx": {}}
pattern = r"(initiator|responder) (\d+) (rx|tx) seq=(\d+) len=(\d+)(.*)"
for role, t, direction, seq, length, valid in re.findall(pattern, text):
    seq = int(seq)
    assert int(length) == (40 if seq % 2 else 12)
    assert direction == "tx" or valid == " ok"
    stream = streams[role + " " + direction]
    assert seq not in stream
    stream[seq] = int(t)

for name, stream in streams.items():
    times = list(stream.values())
    assert len(times) >= 2, f"Too few samples for {name}"
    gaps = [b - a for a, b in zip(times, times[1:])]
    mean = statistics.mean(gaps)
    print(f"{name} {len(times)} samples, mean {mean:.4f} ms ({1000 / mean:.2f} Hz)")
    print("Intervals (ms)", collections.Counter(gaps))

tx, rx, ack = streams.values()
good = sorted(tx.keys() & rx.keys() & ack.keys())
assert good and len(good) == good[-1] - good[0] + 1, "Missing exchanges"
rtt = [ack[n] - tx[n] for n in good]
print(f"{len(good)} complete exchanges, seq {good[0]} to {good[-1]}")
print("RTT ms min/median/max", min(rtt), statistics.median(rtt), max(rtt))
errors = re.findall("bad payload|failed|disconnect|no echo|fatal", text, re.I)
assert not errors, errors
