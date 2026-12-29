"""Encode a local audio file for the ESP32 SBC source."""
from pathlib import Path
import subprocess
import sys

if len(sys.argv) != 3:
    sys.exit("usage: encode.py INPUT OUTPUT.sbc")

audio = subprocess.check_output([
    "ffmpeg", "-v", "error", "-nostdin", "-i", sys.argv[1], "-map", "0:a:0",
    "-ar", "32000", "-ac", "2", "-c:a", "sbc", "-b:a", "88000", "-f", "sbc", "-"
])
frame = 45
if not audio or len(audio) % frame or any(
    audio[i:i+3] != bytes.fromhex("9c7d10") for i in range(0, len(audio), frame)
):
    sys.exit("Expected 45-byte joint-stereo SBC frames at 32 kHz, bitpool 16")
out = Path(sys.argv[2])
out.parent.mkdir(parents=True, exist_ok=True)
out.write_bytes(audio)
print(f"{out}: {len(audio)} bytes, {len(audio)//frame} frames, {len(audio)/11250:.3f} s")
