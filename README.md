# Bluetooth bench

## Setup

Clone this repository into `~/zephyrproject`. On Linux, install Git, uv,
CMake, Ninja, dtc, a C compiler and FFmpeg with SBC support. From the
clone, set up the pinned Zephyr tree and the two toolchains once.

```sh
cd ~/zephyrproject
uv venv --python 3.12
source .venv/bin/activate
uv pip install west==1.5.0
west init -m https://github.com/zephyrproject-rtos/zephyr --mr v4.5.0 -o=--depth=1 .
west update --narrow -o=--depth=1 cmsis cmsis_6 hal_nordic hal_espressif hal_xtensa libsbc \
    littlefs mbedtls mcuboot segger tf-psa-crypto tf-psa-crypto-drivers zcbor
uv pip install -r zephyr/scripts/requirements-base.txt -r zephyr/scripts/requirements-build-test.txt esptool
west zephyr-export
west blobs fetch hal_espressif
west sdk install --version 1.0.1 -t arm-zephyr-eabi xtensa-espressif_esp32_zephyr-elf
west config --local build.board nrf52840dk/nrf52840
west config --local build.cmake-args -- "-C $PWD/board-defaults.cmake -DCMAKE_EXPORT_COMPILE_COMMANDS=ON"
```

In new terminals, run `source .venv/bin/activate` from the workspace root.

Zephyr v4.5.0, SDK 1.0.1 (Arm and ESP32 Xtensa), Python 3.12.
West defaults to the nRF52840 DK. Nordic boards use OpenOCD over J-Link.
The ESP32 uses esptool over USB serial.

| Board | West target | Builds |
| --- | --- | --- |
| nRF52840 DK | `nrf52840dk/nrf52840` | `build/52840/` |
| nRF52 DK | `nrf52dk/nrf52832` | `build/52832/` |
| ESP32-WROOM-32, 4 MB | `esp32_devkitc/esp32/procpu` | `build/esp32/` |

## ESP32 BR/EDR echo pair

Use two original ESP32 boards. ESP32-S3 and ESP32-C3 lack Classic Bluetooth.
Identify each board by plugging it in separately and checking which port
appears. Use the actual ports below. Keep the analyzer UART separate.

```sh
python -m serial.tools.list_ports -v
export RESP=/dev/ttyUSB2 PROBE=/dev/ttyUSB3
esptool --port "$RESP" flash-id
esptool --port "$PROBE" flash-id
```

Build both roles from the workspace root with

```sh
west build -b esp32_devkitc/esp32/procpu -d build/esp32/responder apps/br-echo
west build -b esp32_devkitc/esp32/procpu -d build/esp32/initiator apps/br-echo -- -DEXTRA_CONF_FILE=initiator.conf
```

Check for ESP32 and 4 MB flash before using these images. Flashing replaces
the existing firmware. Close any serial monitors first.

```sh
west flash -d build/esp32/responder --esp-device "$RESP"
west flash -d build/esp32/initiator --esp-device "$PROBE"
```

Open each console in a separate terminal at 115200 baud, e.g.
`python -m serial.tools.miniterm "$PROBE" 115200`. Reset the responder,
start the analyzer capture, then reset the initiator. The initiator searches
for `btchan-echo`, pages it and retries discovery after a disconnect.

Look for L2CAP Echo Request and Echo Response on signaling CID 0x0001.
Each request carries `BTAN` (`42 54 41 4e`), a little-endian 32-bit sequence
starting at zero, then byte values `(offset + sequence) & 0xff`. Echo data
alternates between 12 and 40 bytes. The responder returns matching data
unchanged. The initiator tries every 12.5 ms (80 Hz) and skips a tick
if the previous request is still outstanding.
UART times are local uptime in ms. A TX line means the host queued a request.
Compare the sequence numbers with the analyzer's `Echo_Data` field.
The controllers choose the air packet types. Check the capture for actual
BR or EDR use. Zephyr v4.5 marks Classic support experimental.

## ESP32 A2DP loop

Record the sink (echo responder) first and source (echo initiator)
second. Prefer stable paths under `/dev/serial/by-id/` for `RESP` and `PROBE`.
Run this once, then edit `peers.h` to match the BR/EDR addresses printed
by the echo firmware on boot. Both files are ignored by Git.

```sh
printf '%s\n' "$RESP" "$PROBE" > ports.local
cp apps/a2dp/src/peers.h.example apps/a2dp/src/peers.h
```

An LED on GPIO2 blinks fast (5 Hz) on the source and slowly (1 s on, 1 s off)
on the sink. Some boards, such as the Espressif DevKitC, have no LED there.

Both A2DP roles set the ESP32 BR/EDR transmit power limits to +9 dBm in
`apps/a2dp/src/tx_power.c`. The boot log shows the controller's original
and configured limits. At stream start, `BR TX link` reports the current
power level from the controller. Measure received power separately on the
analyzer. The echo firmware keeps the controller defaults.

Start capture before resetting the source to see connection setup. Zephyr
requests security level 2 for AVDTP. `BR security L2 status=0` on the
115200 baud consoles confirms link encryption without MITM protection.

Both consoles then print `Link key KEY:ADDR:ADDR`, the format `btchan` takes
in `--link-key` and the Keys dialog. The key is kept in RAM, so resetting the
source makes a new one. Capture from before the reset, since decryption also
needs the LMP authentication and encryption start.

```sh
btchan live -w s.btcap --link-key KEY:ADDR:ADDR --pcapng s.pcapng
```

With `btchan` capturing live, `./esp-restart` resets both boards, loads the new
key and checks that audio decrypts. Close any serial monitors first. It uses
the Python client in `~/wd/bt-analyzer/clients/python`, or in `BTCHAN_CLIENT`.
`./esp-restart --no-load` only prints the key, to enter it by hand.

Each RTP packet carries three joint-stereo SBC frames at 32 kHz (90 kb/s).
Expect a packet every 12 ms and a timestamp step of 384. At the end of the
track, the source prints `Loop` and keeps the sequence and timestamp running.
The sink decodes to PCM and discards the samples. Check its `RX` lines every
three seconds for increasing frame counts and zero gaps, drops and decode errors.

Use a local track that fits alongside the firmware in 4 MB of flash.
Replace the example path before building.

```sh
umask 077
python apps/a2dp/encode.py "$HOME/Music/track.m4a" build/esp32/media/track.sbc
west build -b esp32_devkitc/esp32/procpu -d build/esp32/sink apps/a2dp -- -DEXTRA_CONF_FILE=sink.conf
west build -b esp32_devkitc/esp32/procpu -d build/esp32/source apps/a2dp -- -DEXTRA_CONF_FILE=source.conf
```

Close both serial monitors. Run `./esp-pair a2dp` to rebuild and flash
the sink followed by the source. Run `./esp-pair echo` to restore the echo
test. Both commands use the build directories created above. Append
`--check` to build and check image sizes without flashing.

Add `--trace` for the same images with a firmware trace for bt-analyzer. It uses
the `btan-trace` snippet of `~/wd/bt-analyzer`, or of `BT_ANALYZER`. The console
then carries the trace at 3 Mbaud. In the app, open **Firmware** and choose the
port of each board. `./esp-restart` needs the ports too, so run it before that.

To check three loops locally with the sink's SBC decoder, run

```sh
dec=modules/lib/libsbc/decoder
cc -O2 -I"$dec/include" -I"$dec/srce" apps/a2dp/tests/loop.c "$dec"/srce/*.c -o build/esp32/media/check-loop
build/esp32/media/check-loop build/esp32/media/track.sbc
```

## Serial checks

With the matching firmware already flashed, record both consoles and
check the log. Each capture resets both boards. Allow time for a full
track plus at least a few seconds of the next loop for A2DP.

```sh
python scripts/observe.py echo 30 --reset > echo.log
python scripts/check_echo.py echo.log

# After flashing A2DP
python scripts/observe.py a2dp 350 --reset > a2dp.log
python scripts/check_a2dp.py a2dp.log
```

## nRF52 advertising check

Connect one DK at a time through its debug USB port. Use the matching build
directory. Flashing replaces the firmware on the connected DK.

```sh
west build -d build/52840/beacon zephyr/samples/bluetooth/beacon
west flash -d build/52840/beacon --verify
```

For the nRF52 DK, use `west build -b nrf52dk/nrf52832 -d build/52832/beacon zephyr/samples/bluetooth/beacon`
and `west flash -d build/52832/beacon --verify`.

Look for Eddystone service UUID `0xFEAA` (bytes `aa fe`) in advertising
packets on channels 37–39. The name `Test beacon` is in the scan response.
The DK prints its address at startup. List ports with
`python -m serial.tools.list_ports -v`, open the DK console with
`python -m serial.tools.miniterm /dev/ttyACM0 115200` (adjust the port),
then reset the board. Keep the analyzer UART separate for `btchan live`.

## nRF52 connection check

Flash `peripheral` on one DK and `central_hr` on the other. Power the
peripheral, start the analyzer capture, then power the central. It connects
to the first matching Heart Rate Service advertiser (`0x180D`). Expect GATT
discovery, subscription and a notification about once per second.

Each sample uses `zephyr/samples/bluetooth/<sample>`. Rebuild an existing
image with `west build -d build/52840/peripheral`. The ELF and HEX files
are under the build directory in `zephyr/`.

## Workspace

The checkout includes the Nordic and Espressif dependencies. Refresh the
Espressif radio binaries with `west blobs fetch hal_espressif` after updating
that module. Fetch additional
modules as needed with `west update --narrow -o=--depth=1 <module>`.
Run a hardware-independent smoke test with
`west twister -p qemu_cortex_m3 -T zephyr/samples/hello_world -O build/twister-hello`.
