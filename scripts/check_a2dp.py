import re
import sys
from pathlib import Path

log = Path(sys.argv[1]).read_text()
for role in ("source", "sink"):
    assert f"{role} BR security L2 status=0" in log, role
    print(f"{role} BR security level 2")
assert log.count("SBC stream started") == 1
assert "Disconnected" not in log
count = int(re.search(r"Streaming (\d+) SBC frames", log)[1])
tx = re.findall(r"([.\d]+) source TX seq=(\d+) ts=(\d+) frame=(\d+)", log)
rx = re.findall(r"([.\d]+) sink RX seq=(\d+) ts=(\d+) frames=(\d+) gaps=(\d+) dropped=(\d+) decode_errors=(\d+)", log)
for i, (_, seq, ts, frame) in enumerate(tx):
    n = 250*i
    assert (int(seq), int(ts), int(frame)) == (n%65536, n*384, n*3%count), tx[i]
for i, (_, seq, ts, frames, *errors) in enumerate(rx):
    n = 250*i
    assert (int(seq), int(ts), int(frames)) == (n%65536, n*384, (n+1)*3), rx[i]
    assert all(int(err)==0 for err in errors), rx[i]
for role, rows in (("TX", tx), ("RX", rx)):
    n = 250*(len(rows)-1)
    elapsed = float(rows[-1][0])-float(rows[0][0])
    print(f"{role} {n+1} packets through {elapsed:.3f}s, mean {elapsed*1000/n:.4f} ms")
print(f"Decoded {rx[-1][3]} frames, no gaps, drops or decode errors")
seq = (count-1)//3
assert f"Loop seq={seq} ts={seq*384}" in log
assert int(rx[-1][3]) > count and int(tx[-1][2]) > seq*384
print(f"Crossed loop at RTP packet {seq} with continuous sequence and timestamps")
