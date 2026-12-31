"""LE profiles over the shell of apps/profiles. `a` is the central, `b` the peripheral and server."""
import re
import time

VND_AUTH = "12345678-1234-5678-1234-56789abcdef2"
VND_LONG = "12345678-1234-5678-1234-56789abcdef3"


def connect(t, pair=True, name="btchan-b"):
    t.do(t.b, f"bt name {name}")
    t.do(t.b, "bt advertise on identity name-ad", "Advertising started", need=True)
    t.do(t.a, f"bt connect P:{t.b.address}", r"^Connected", 10, peer=r"^Connected", need=True)
    if pair:
        t.do(t.a, "bt security 2", r"Security changed.* level [234]", 8, need=True)
        time.sleep(0.6)
        t.load_keys()


def handles(t):
    """Value handle of each characteristic, in hex, by its UUID."""
    t.a.read()
    seen = len(t.a.lines)
    t.do(t.a, "gatt discover-characteristic", "Discover complete", 25, need=True)
    found = {}
    for _, said in t.a.lines[seen:]:
        if m := re.match(r"Characteristic (\S+) found: handle (\w+)", said):
            found.setdefault(m[1].lower(), f"{int(m[2], 16) + 1:x}")
    return found


def read(t, found, uuid, what, *patterns):
    if uuid not in found:
        t.notes.append(f"a: the server has no {uuid} ({what})")
    else:
        t.do(t.a, f"gatt read {found[uuid]}", r"Read complete: err 0x00")
        time.sleep(0.4)  # a value is read to its end, and the shell has few slots
    t.air(what, r"ATT_READ_RSP", *patterns)


def gap(t):
    t.do(t.a, "bt scan on", "active scan enabled")
    t.do(t.b, "bt name btchan-b")
    t.do(t.b, "bt advertise nconn identity name-ad", "Advertising started")
    time.sleep(1.5)
    t.air("Advertising without connections", r"ADV_NONCONN_IND|ADV_SCAN_IND", "btchan-b")
    t.do(t.b, "bt advertise off", "Advertising stopped")
    t.do(t.b, "bt advertise on identity", "Advertising started")
    time.sleep(2)
    t.air("Connectable advertising", r"ADV_IND", "(?i)" + t.b.address)
    t.air("Scan request", r"SCAN_REQ")
    t.air("Name in the scan response", r"SCAN_RSP", "btchan-b")
    t.do(t.a, "bt scan off")
    t.do(t.b, "bt advertise off", "Advertising stopped")
    connect(t, pair=False)
    t.air("Connection request", r"CONNECT_IND|CONNECT_REQ", r"(?i)interval")
    t.do(t.a, "bt data-len-update 251 2120")
    time.sleep(0.6)
    t.air("Data length", r"LL_LENGTH_REQ", r"251")
    t.do(t.a, "bt conn-update 28 28 2 1f4", r"LE conn param updated: int 0x0028", 6)
    t.air("New connection parameters", r"LL_CONNECTION_UPDATE_IND", r"50(\.0+)? ?ms", r"(?i)latency: 2")
    t.do(t.a, "bt channel-map 00000003ff")
    time.sleep(2.5)
    t.air("Channel map", r"LL_CHANNEL_MAP_IND")
    t.air("Features", r"LL_FEATURE_REQ|LL_FEATURE_RSP", r"LE Encryption")
    t.air("Version", r"LL_VERSION_IND", r"4\.2")
    t.do(t.a, "bt disconnect", r"^Disconnected", 5)
    t.air("Disconnect", r"LL_TERMINATE_IND", r"0x13|[Rr]emote [Uu]ser")


def pair_confirm(t):
    for x in (t.a, t.b):
        t.do(x, "bt auth yesno")
    connect(t, pair=False)
    t.do(t.a, "bt security 4", "Confirm passkey", 8, peer="Confirm passkey", need=True)
    t.do(t.b, "bt auth-passkey-confirm")
    t.do(t.a, "bt auth-passkey-confirm", r"Security changed.* level 4", 8, need=True)
    time.sleep(0.6)
    t.load_keys()
    t.air("Pairing request", r"(?i)pairing.?request", r"DisplayYesNo|Display ?Yes")
    t.air("Public keys", r"(?i)pairing.?public.?key", count=2)
    t.air("Confirm value", r"(?i)pairing.?confirm")
    t.air("Random values", r"(?i)pairing.?random", count=2)
    t.air("DHKey checks", r"(?i)pairing.?dhkey.?check", count=2)
    t.air("Encryption request", r"LL_ENC_REQ")
    t.air("Encryption start", r"LL_START_ENC_REQ")


def pair_passkey(t):
    t.do(t.a, "bt auth input")
    t.do(t.b, "bt auth display")
    connect(t, pair=False)
    m = t.do(t.a, "bt security 3", "Enter passkey", 8, peer=r"Passkey for .*: (\d+)", need=True)
    shown = next((m[1] for _, s in t.b.lines if (m := re.search(r"Passkey for .*: (\d+)", s))), None)
    t.do(t.a, f"bt auth-passkey {shown}", r"Security changed.* level [34]", 15, need=True)
    time.sleep(0.6)
    t.load_keys()
    t.air("Pairing request", r"(?i)pairing.?request", r"KeyboardDisplay")
    t.air("One confirm value for each bit", r"(?i)pairing.?confirm", count=40)
    t.air("One random value for each bit", r"(?i)pairing.?random", count=40)
    t.air("DHKey checks", r"(?i)pairing.?dhkey.?check", count=2)


def pair_oob(t):
    """Secure Connections with random numbers and confirm values that the boards got by another way."""
    connect(t, pair=False)
    for x, other in ((t.a, t.b), (t.b, t.a)):
        t.do(x, "bt auth oob")
        m = t.do(x, "bt oob", r"(\S+)\s+([0-9a-f]{32})\s+([0-9a-f]{32})", need=True)
        t.do(other, f"bt oob-remote {m[1]} {m[2]} {m[3]}")
    t.do(t.a, "bt security 4", r"Security changed.* level 4", 10, need=True)
    time.sleep(0.6)
    t.load_keys()
    t.air("Pairing request with outside data", r"(?i)pairing.?request", r"(?i)oob[^|]*(present|yes|0x01)")
    t.air("Public keys", r"(?i)pairing.?public.?key", count=2)
    t.air("DHKey checks", r"(?i)pairing.?dhkey.?check", count=2)


def reconnect(t):
    """The second connection starts encryption with the key of the first."""
    connect(t)
    t.do(t.a, "bt disconnect", r"^Disconnected", 5, peer=r"^Disconnected")
    time.sleep(0.5)
    t.a.read(), t.b.read()
    connect(t, pair=False)
    t.do(t.a, "bt security 2", r"Security changed.* level [234]", 8, need=True)
    t.do(t.a, "gatt read-uuid 2a00", "Read complete")
    time.sleep(0.8)
    t.air("Two connections", r"CONNECT_IND|CONNECT_REQ", count=2)
    t.air("One pairing", r"(?i)pairing.?request")
    t.air("Encryption twice", r"LL_ENC_REQ", count=2)
    t.air("Name read with the stored key", r"ATT_READ_BY_TYPE_REQ", r"Device Name")


def gatt(t):
    t.do(t.b, "gatt metrics off", quiet=True)
    connect(t)
    t.do(t.a, "gatt exchange-mtu", "Exchange successful")
    t.air("MTU", r"ATT_EXCHANGE_MTU_REQ|ATT_MTU_REQ")
    t.do(t.b, "gatt register", "Registered", quiet=True)
    time.sleep(0.6)
    t.do(t.a, "gatt discover-primary", "Discover complete", 15)
    t.air("Services", r"ATT_READ_BY_GROUP_TYPE_RSP", r"Heart Rate")
    found = handles(t)
    t.air("Characteristics", r"ATT_READ_BY_TYPE_RSP", r"Battery Level")
    t.do(t.a, "gatt discover-descriptor", "Discover complete", 25)
    t.air("Descriptors", r"ATT_FIND_INFORMATION_RSP", r"Client Characteristic Configuration")
    read(t, found, "2a00", "Device name", r"btchan-b")
    t.do(t.a, "gatt read-uuid 2a00", "Read complete")
    time.sleep(0.8)
    t.air("Read by type", r"ATT_READ_BY_TYPE_REQ", r"Device Name")
    if {"2a00", "2a01"} <= found.keys():
        t.do(t.a, f"gatt read-multiple {found['2a00']} {found['2a01']}", "Read complete")
        time.sleep(0.6)
    t.air("Read multiple", r"ATT_READ_MULTIPLE(_VARIABLE)?_REQ")
    t.do(t.a, "gatt read ffff", r"Read complete: err 0x01")
    t.air("Error for a handle that is not there", r"ATT_ERROR_RSP", r"(?i)invalid handle")
    if h := found.get(VND_AUTH):
        t.do(t.a, f"gatt read {h}", "Read complete: err 0x05")
        time.sleep(0.4)
    t.air("Error without authentication", r"ATT_ERROR_RSP", r"(?i)insufficient authentication")
    if h := found.get(VND_LONG):
        t.do(t.a, f"gatt write {h} 0 {'a55a' * 4}", "Write complete: err 0x00")
        t.do(t.a, f"gatt write {h} 4 0102030405", "Write complete")
    t.air("Write", r"ATT_WRITE_REQ", r"(?i)a5 ?5a")
    t.air("Write with an offset", r"ATT_PREPARE_WRITE_REQ", r"(?i)offset: 4")
    t.air("Execute the write", r"ATT_EXECUTE_WRITE_REQ")


def l2cap(t):
    t.do(t.b, "l2cap register 80", "registered")
    connect(t)
    t.do(t.a, "l2cap connect 80", "Channel .* connected", need=True)
    t.air("Credit based connection", r"L2CAP_LE_CREDIT_BASED_CONNECTION_REQ", r"0x0080")
    t.do(t.a, "l2cap send 4 60", peer="Incoming data")
    time.sleep(1)
    t.air("Data", r"PSM[^|]*0x0080|SDU", count=4)
    t.air("Credits", r"L2CAP_FLOW_CONTROL_CREDIT_IND")
    t.do(t.a, "l2cap disconnect", "Channel .* disconnected")
    t.air("Channel disconnect", r"L2CAP_DISCONNECTION_REQ")


def ecred(t):
    t.do(t.b, "l2cap register 81", "registered")
    connect(t)
    t.do(t.a, "l2cap ecred-connect 81", "Channel .* connected", need=True)
    t.air("Enhanced connection", r"L2CAP_CREDIT_BASED_CONNECTION_REQ", r"0x0081")
    t.do(t.a, "l2cap send 2 60", peer="Incoming data")
    t.do(t.a, "l2cap ecred-reconfigure 512", "pending")
    time.sleep(0.8)
    t.air("Reconfigure", r"L2CAP_CREDIT_BASED_RECONFIGURE_REQ", r"\b512\b")


def services(t):
    """The small services, read and subscribed to with plain GATT."""
    connect(t)
    found = handles(t)
    read(t, found, "2a19", "Battery level", r"Battery Level", r"100 ?%")
    read(t, found, "2a24", "Model number", r"Model Number")
    read(t, found, "2a29", "Manufacturer", r"Manufacturer Name")
    read(t, found, "2a50", "PnP ID", r"PnP ID", r"(?i)vendor")
    read(t, found, "2a07", "Transmit power", r"Tx Power", r"dBm")
    read(t, found, "2a38", "Heart rate sensor location", r"Body Sensor Location")
    read(t, found, "2a2b", "Current time", r"Current Time", r"2026")
    read(t, found, "2a47", "Alert categories", r"Supported New Alert", r"(?i)simple alert")
    if h := found.get("2a37"):
        t.do(t.a, f"gatt subscribe {int(h, 16) + 1:x} {h}", "Subscribed")
        t.do(t.b, "hrs simulate on", quiet=True)
        t.a.expect("Notification", 4)
        time.sleep(1.5)
        t.do(t.b, "hrs simulate off")
        t.do(t.a, "gatt unsubscribe", quiet=True)
    t.air("Subscribe", r"ATT_WRITE_REQ", r"Client Characteristic Configuration", r"Heart Rate Measurement", r"Notification")
    t.air("Heart rate", r"ATT_HANDLE_VALUE_NTF", r"Heart Rate Measurement", r"\d+ /min")
    if h := found.get("6e400003-b5a3-f393-e0a9-e50e24dcca9e"):
        t.do(t.a, f"gatt subscribe {int(h, 16) + 1:x} {h}", "Subscribed")
    if h := found.get("6e400002-b5a3-f393-e0a9-e50e24dcca9e"):
        t.do(t.a, f"gatt write {h} 0 {b'hello'.hex()}", "Write complete: err 0x00")
    time.sleep(0.5)
    t.air("Nordic UART data", r"ATT_WRITE_REQ", r"Nordic UART RX", r"68 ?65 ?6c ?6c ?6f")


def ias(t):
    t.do(t.a, "ias_client init", "initialized")
    connect(t)
    t.do(t.a, "ias_client discover", "discover success", 8)
    for level in ("mild", "high", "stop"):
        t.do(t.a, f"ias_client set_alert {level}", f"Sent alert {level}")
        time.sleep(0.3)
    t.air("Mild alert", r"ATT_WRITE_CMD", r"Alert Level", r"(?i)mild")
    t.air("High alert", r"ATT_WRITE_CMD", r"Alert Level", r"(?i)high")
    t.air("No alert", r"ATT_WRITE_CMD", r"Alert Level", r"(?i)no alert")


def volume(t):
    t.do(t.b, "vcp_vol_rend init step=10 volume=100")
    connect(t)
    t.do(t.a, "vcp_vol_ctlr discover", "VCP discover done", 20, need=True)
    steps = (("volume_set 77", "vol_set done", "Set volume", r"(?i)set absolute volume", r"\b77\b"),
             ("volume_up", "vol_up done", "Volume up", r"(?i)relative volume up"),
             ("volume_down", "vol_down done", "Volume down", r"(?i)relative volume down"),
             ("mute", "mute done", "Mute", r"(?i)\| [^|]*: mute|opcode[^|]*mute"),
             ("unmute", "unmute done", "Unmute", r"(?i)unmute"))
    for command, done, what, *patterns in steps:
        t.do(t.a, f"vcp_vol_ctlr {command}", done)
        time.sleep(0.2)
        t.air(what, r"ATT_WRITE_REQ", r"Volume Control Point", *patterns)
    t.air("Volume state", r"ATT_HANDLE_VALUE_NTF", r"Volume State", r"\b77\b")
    t.do(t.a, "vcp_vol_ctlr vocs_offset_set 0 -20", "Offset set")
    t.air("Volume offset", r"ATT_WRITE_REQ", r"Volume Offset Control Point", r"-20")
    t.do(t.a, "vcp_vol_ctlr aics_input_mute 0", "Muted")
    t.air("Audio input mute", r"ATT_WRITE_REQ", r"Audio Input Control Point", r"(?i)mute")


def microphone(t):
    t.do(t.b, "micp_mic_dev init")
    connect(t)
    t.do(t.a, "micp_mic_ctlr discover", "Discovery done", 20, need=True)
    t.do(t.a, "micp_mic_ctlr mute", "Mute write completed")
    t.air("Mute the microphone", r"ATT_WRITE_REQ", r"\bMute\b", r"(?i)muted")
    t.air("Mute state", r"ATT_HANDLE_VALUE_NTF", r"\bMute\b", r"(?i)muted")
    t.do(t.a, "micp_mic_ctlr unmute", "Unmute write completed")
    t.air("Unmute the microphone", r"ATT_WRITE_REQ", r"\bMute\b", r"(?i)not muted|unmuted")


def coordinated_set(t):
    t.do(t.b, "csip_set_member register")  # size 2, rank 1
    connect(t)
    found = t.do(t.a, "csip_set_coordinator discover", r"CSIS\[0\]: (\S+)", 15, need=True)
    t.air("Set size", r"ATT_READ_RSP", r"Coordinated Set Size", r"\b2\b")
    t.air("Rank", r"ATT_READ_RSP", r"Set Member Rank", r"\b1\b")
    t.air("Set identity key", r"ATT_READ_(BLOB_)?RSP", r"Set Identity Resolving Key")
    t.do(t.a, f"csip_set_coordinator discover_members {found[1]}", quiet=True)
    t.do(t.a, "bt scan off", quiet=True)
    t.do(t.a, "csip_set_coordinator lock", "Set locked|locked")
    t.air("Lock", r"ATT_WRITE_REQ", r"Set Member Lock", r"(?i)locked")
    t.do(t.a, "csip_set_coordinator release", "released")
    t.air("Release", r"ATT_WRITE_REQ", r"Set Member Lock", r"(?i)unlocked")


def media(t):
    t.do(t.b, "media init")
    t.do(t.a, "mcc init")
    connect(t)
    t.do(t.a, "mcc discover_mcs on", "Discovery complete", 25, need=True)
    for command, said, what, *patterns in (
            ("read_player_name", "Player name", "Player name", r"Media Player Name"),
            ("read_track_title", "Track title", "Track title", r"Track Title"),
            ("read_track_duration", "Track duration", "Track duration", r"Track Duration"),
            ("read_media_state", "Media State", "Media state", r"Media State", r"(?i)paused|playing|inactive"),
            ("read_playing_orders_supported", "Playing orders", "Playing orders", r"Playing Orders Supported")):
        t.do(t.a, f"mcc {command}", said)
        t.air(what, r"ATT_READ_(BLOB_)?RSP", *patterns)
    for command, name in (("play", "Play"), ("pause", "Pause"), ("next_track", "Next Track"), ("stop", "Stop")):
        t.do(t.a, f"mcc {command}", r"Command opcode: \d+, result: 1")
        time.sleep(0.3)
        t.air(f"{name} command", r"ATT_WRITE_(REQ|CMD)", r"Media Control Point", f"(?i){name}")
    t.air("Command result", r"ATT_HANDLE_VALUE_NTF", r"Media Control Point", r"(?i)success")
    t.air("State while playing", r"ATT_HANDLE_VALUE_NTF", r"Media State", r"(?i)playing")


def call(t):
    t.do(t.b, "tbs init")
    connect(t)
    t.do(t.a, "tbs_client discover")
    time.sleep(9)
    settled = "tbs_client read_call_state gtbs"
    t.do(t.a, "tbs_client read_provider_name gtbs")
    t.air("Provider name", r"ATT_READ_(BLOB_)?RSP", r"Bearer Provider Name")
    t.do(t.b, "tbs incoming gtbs tel:123456 tel:987654 Alice")
    time.sleep(0.8)
    t.air("Incoming call", r"ATT_HANDLE_VALUE_NTF", r"Incoming Call\b", r"tel:")
    t.air("Caller name", r"ATT_HANDLE_VALUE_NTF", r"Call Friendly Name", r"Alice")
    t.do(t.a, settled)
    for command, name in (("accept", "Accept"), ("hold", "Local Hold"), ("retrieve", "Local Retrieve"), ("terminate", "Terminate")):
        t.do(t.a, f"tbs_client {command} gtbs 1")
        time.sleep(0.8)
        t.air(f"{name} command", r"ATT_WRITE_(REQ|CMD)", r"Call Control Point", f"(?i){name}")
    t.air("Command result", r"ATT_HANDLE_VALUE_NTF", r"Call Control Point", r"(?i)success")
    t.air("Active call", r"ATT_HANDLE_VALUE_NTF|ATT_READ_RSP", r"Call State", r"(?i)active")
    t.do(t.a, "tbs_client originate gtbs tel:555000")
    time.sleep(0.8)
    t.air("Originate", r"ATT_WRITE_(REQ|CMD)", r"Call Control Point", r"(?i)originate", r"tel:555000")


SCENARIOS = {
    "gap-le": gap, "pair-confirm": pair_confirm, "pair-passkey": pair_passkey, "pair-oob": pair_oob, "reconnect": reconnect, "gatt": gatt, "l2cap-le": l2cap,
    "ecred": ecred, "services": services, "ias": ias, "volume": volume, "microphone": microphone,
    "coordinated-set": coordinated_set, "media": media, "call": call,
}
