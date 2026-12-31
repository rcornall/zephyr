# Profile tests

Two ESP32-WROOM boards run the Zephyr Bluetooth shell. `scripts/profiles.py` gives them commands, records each
scenario with btchan and checks that the decoded packets match the commands. Results are tracked in
`docs/PROFILE_TESTS.md` of bt-analyzer.

Put the serial ports of the boards in `ports.local`, one per line. The first board connects to the second. Then build
the set to test and flash it to both boards:

```sh
Z=$PWD/zephyr/tests/bluetooth/shell A=$PWD/apps/profiles
west build -p -b esp32_devkitc/esp32/procpu -d build/esp32/profiles-classic apps/profiles -- \
    -DCONF_FILE="$Z/prj_br.conf;$A/common.conf;$A/classic.conf"
west build -p -b esp32_devkitc/esp32/procpu -d build/esp32/profiles-le apps/profiles -- \
    -DCONF_FILE="$A/common.conf;$A/le.conf"
west build -p -b esp32_devkitc/esp32/procpu -d build/esp32/profiles-legacy apps/profiles -- \
    -DCONF_FILE="$A/common.conf;$A/le.conf;$A/legacy.conf"
west flash -d build/esp32/profiles-le --esp-device /dev/ttyUSB2
```

Run all scenarios of the set, or some:

```sh
python scripts/profiles.py le
python scripts/profiles.py classic hfp avrcp
python scripts/profiles.py legacy
```

`--loop` repeats the scenarios on one live capture until it is stopped, to watch them in the analyzer.

Each scenario writes to `bench-runs/profiles/`: the capture, the consoles, the decoded rows and the result. `--source`
and `--uart` select the receiver, `--btchan` another build of the analyzer.

The `keys` command of the firmware prints the keys of all bonds. The script hands them to btchan in memory and removes
them from the consoles that it saves. Use it on test boards only.

The firmware adds two commands for what the shell cannot do. `bnep` opens a BNEP channel and sends frames. `voice` opens
an audio link and sends a 1 kHz tone. The ESP32 controller crashes when it sends voice on an encrypted link, so use
`voice open` without pairing.

A new scenario is a function in one of the `scripts/profiles_*.py` files. `t.do()` gives a command,
`t.air()` names a packet that must be in the capture. Take its values from the command, not from the analyzer.
