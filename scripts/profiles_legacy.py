"""LE legacy pairing, over the shell of apps/profiles built with legacy.conf.

btchan gets no keys here: it has to find them in the pairing."""
import re
import time

from profiles_le import connect as unpaired


def connect(t):
    unpaired(t, pair=False)
    t.do(t.a, "bt security 2", r"Security changed.* level 2", 8, need=True)
    time.sleep(0.6)


def phases(t, *requirements):
    t.air("Pairing request", r"(?i)pairing.?request", *requirements)
    t.air("Confirm values", r"(?i)pairing.?confirm", count=2)
    t.air("Random values", r"(?i)pairing.?random", count=2)
    t.air("Encryption request", r"LL_ENC_REQ")
    t.air("Key distribution", r"(?i)encryption.?information|SMP[^|]*(LTK|long.?term)")


def read_name(t):
    t.do(t.a, "gatt read-uuid 2a00", "Read complete")
    time.sleep(0.8)
    t.air("Name read with encryption", r"ATT_READ_BY_TYPE_REQ", r"Device Name")


def just_works(t):
    connect(t)
    read_name(t)
    phases(t, r"NoInputNoOutput|No ?Input")


def passkey(t):
    t.do(t.a, "bt auth input")
    t.do(t.b, "bt auth display")
    unpaired(t, pair=False)
    # Zephyr counts a legacy passkey as level 2.
    t.do(t.a, "bt security 2", "Enter passkey", 8, peer=r"Passkey for .*: (\d+)", need=True)
    shown = next((m[1] for _, s in t.b.lines if (m := re.search(r"Passkey for .*: (\d+)", s))), None)
    t.do(t.a, f"bt auth-passkey {shown}", r"Security changed.* level 2", 15, need=True)
    time.sleep(0.6)
    read_name(t)
    phases(t, r"KeyboardDisplay|KeyboardOnly")


def reconnect(t):
    connect(t)
    t.do(t.a, "bt disconnect", r"^Disconnected", 5, peer=r"^Disconnected")
    time.sleep(0.5)
    connect(t)
    read_name(t)
    t.air("Encryption twice", r"LL_ENC_REQ", count=2)
    t.air("The stored key by its EDIV", r"LL_ENC_REQ", r"(?i)ediv(?!\D*0x0000\b)")


def refused(t):
    """Level 3 is out of reach, so the central gives up."""
    t.do(t.a, "bt auth input")
    t.do(t.b, "bt auth display")
    unpaired(t, pair=False)
    t.do(t.a, "bt security 3", "Pairing failed", 8, need=True)
    t.air("Reason", r"Pairing Failed: Authentication Requirements")


SCENARIOS = {"legacy": just_works, "legacy-refused": refused, "legacy-passkey": passkey, "legacy-reconnect": reconnect}
