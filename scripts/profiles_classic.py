"""Classic profiles over the shell of apps/profiles. `a` connects to `b`."""
import re
import time


def visible(t):
    t.do(t.b, "br pscan on", "connectable done")
    t.do(t.b, "br iscan on", "discoverable done")
    t.seen = True


def connect(t, pair=True):
    if not getattr(t, "seen", False):
        visible(t)
    t.do(t.a, f"br connect {t.b.address}", r"^Connected", 10, need=True)
    if pair:
        t.do(t.a, "bt security 2", r"Security changed.* level 2", 8, need=True)
        time.sleep(0.6)
        t.load_keys()


def gap(t):
    visible(t)
    t.do(t.a, "br discovery on 4", "discovery complete", 12)
    connect(t, pair=False)
    t.air("Page and connection request", r"LMP_HOST_CONNECTION_REQ")
    t.air("LMP features", r"LMP_FEATURES_REQ\b", r"Secure Simple Pairing|EDR|Enhanced Data Rate|3 slot")
    t.air("LMP features page 1", r"LMP_FEATURES_RES_EXT", r"Features_Page: 1", r"Secure Simple Pairing \(Host")
    t.air("LMP version 4.2", r"LMP_VERSION_RE[QS]", r"4\.2")
    t.air("Connection setup complete", r"LMP_SETUP_COMPLETE")
    t.do(t.a, "bt security 2", r"Security changed.* level 2", 8, need=True)
    time.sleep(0.6)
    t.load_keys()
    t.air("IO capabilities", r"LMP_IO_CAPABILITY_REQ")
    t.air("Public key exchange", r"LMP_ENCAPSULATED")
    t.air("Simple Pairing confirm and number", r"LMP_SIMPLE_PAIRING_(CONFIRM|NUMBER)")
    t.air("DHKey check", r"LMP_DHKEY_CHECK")
    t.air("Authentication", r"LMP_AU_RAND")
    t.air("Encryption start", r"LMP_START_ENCRYPTION_REQ")
    # The ESP32 refuses to switch roles and to sniff (status 0x0c), so neither can be tested with these boards.


def sdp(t):
    for c in ("a2dp register_cb", "a2dp register_ep sink sbc", "avrcp ct register_cb", "avrcp tg register_cb",
              "hfp hf reg", "spp register_with_uuid 00001101-0000-1000-8000-00805F9B34FB", "hid_device register"):
        t.do(t.b, c)
    connect(t)
    for uuid, name in (("A2SNK", "Audio Sink"), ("AVRCP_CT", "A/V Remote Control"), ("AVRCP_TG", "A/V Remote Control Target"),
                       ("HFPHF", "Hands-Free|Handsfree"), ("PNP", "PnP ?Information")):
        t.do(t.a, f"br sdp-find {uuid}", r"SDP discovery started|gets applied")
        time.sleep(0.8)
        t.air(f"Search for {name}", r"SDP_SERVICE_SEARCH_ATTR_REQ", name)
    t.air("Service attributes", r"SDP_SERVICE_SEARCH_ATTR_RSP", r"ServiceClassIDList|Service class")
    t.air("Device ID", r"SDP_SERVICE_SEARCH_ATTR_RSP", r"VendorID|Vendor ID")


def l2cap(t):
    t.do(t.b, "br l2cap echo register")
    t.do(t.a, "br l2cap echo register")
    t.do(t.b, "br l2cap connless register 1003")
    connect(t)
    t.do(t.a, "br l2cap echo req 20")
    m = t.b.expect(r"[Ii]dentifier[^0-9]*(\d+)", 2)
    if m:
        t.do(t.b, f"br l2cap echo rsp {m[1]} 20")
    t.air("Echo request", r"L2CAP_ECHO_REQ")
    t.air("Echo response", r"L2CAP_ECHO_RSP")
    t.do(t.a, "br l2cap connless send 1003 30")
    t.air("Connectionless data", r"PSM[^|]*0x1003", r"0x0002|[Cc]onnectionless")


def l2cap_mode(psm, mode, name):
    def scenario(t):
        t.do(t.b, f"br l2cap register {psm} {mode}", "registered")
        connect(t)
        t.do(t.a, f"br l2cap connect {psm} {mode}", "Channel .* connected", 5, need=True)
        t.air(f"Connect to PSM 0x{psm}", r"L2CAP_CONNECTION_REQ", f"0x{psm}")
        if mode != "none":
            t.air(f"{name} option", r"L2CAP_CONFIGURATION_REQ", f"(?i){name}")
        t.do(t.a, "br l2cap send 3 40", peer="(?i)incoming data|data.*len")
        time.sleep(0.5)
        t.air("Three SDUs of 40 octets", r"L2CAP|I-frame", r"000102030405|Length: 4\d|ff" if mode == "none" else r"(?i)TxSeq", count=3)
        if mode in ("ret", "eret"):
            t.air("Acknowledged", r"(?i)ReqSeq: [1-3]|\bRR\b")
        t.do(t.a, "br l2cap disconnect", "disconnected", 5)
        t.air("Disconnect", r"L2CAP_DISCONNECTION_REQ")
    return scenario


def a2dp(t):
    for x, role in ((t.a, "source"), (t.b, "sink")):
        t.do(x, "a2dp register_cb", "success")
        t.do(x, f"a2dp register_ep {role} sbc true", "endpoint is registered")
    connect(t)
    t.do(t.a, "a2dp connect", "a2dp connected", 6, need=True)
    t.do(t.a, "a2dp discover_peer_eps 0x0104", "codec type: SBC", 5)
    time.sleep(0.4)
    t.air("Discover", r"AVDTP", r"DISCOVER", r"(?i)command")
    t.air("Endpoint is an audio sink", r"DISCOVER", r"(?i)sink")
    t.air("All capabilities", r"GET_ALL_CAPABILITIES", r"SBC")
    t.do(t.a, "a2dp configure", "stream configured", 5)
    t.air("Configuration with 44.1 kHz SBC", r"SET_CONFIGURATION", r"44\.?1", r"SBC")
    t.do(t.a, "a2dp get_config")
    time.sleep(0.4)
    t.air("Get configuration", r"GET_CONFIGURATION")
    t.do(t.a, "a2dp establish", "stream established", 5)
    t.air("Open", r"AVDTP", r"\bOPEN\b|AVDTP_OPEN")
    t.do(t.b, "a2dp send_delay_report", "success|delay")
    t.air("Delay report", r"DELAY_?REPORT")
    t.do(t.a, "a2dp start", "stream started", 5)
    t.air("Start", r"AVDTP_START|\bSTART\b")
    for _ in range(20):
        t.do(t.a, "a2dp send_media", "num of frames", 1)
    t.air("Media packets", r"RTP|media", r"SBC|Sequence", count=10)
    t.do(t.a, "a2dp suspend", "stream suspended", 5)
    t.air("Suspend", r"SUSPEND")
    t.do(t.a, "a2dp reconfigure", "stream configured", 5)
    t.air("Reconfigure", r"RECONFIGURE")
    t.do(t.a, "a2dp start", "stream started", 5)
    t.do(t.a, "a2dp abort", "stream released", 5)
    t.air("Abort", r"ABORT")
    t.do(t.a, "a2dp configure", "stream configured", 5)
    t.do(t.a, "a2dp establish", "stream established", 5)
    t.do(t.a, "a2dp release", "stream released", 5)
    t.air("Close", r"AVDTP_CLOSE|\bCLOSE\b")
    t.do(t.a, "a2dp disconnect", "a2dp disconnected", 5)


def avrcp(t):
    a, b = t.a, t.b
    t.do(a, "avrcp ct register_cb")
    t.do(b, "avrcp tg register_cb")
    connect(t)
    t.do(a, "avrcp connect", "AVRCP CT connected", 6, need=True)

    def ask(command, answer, *patterns, what=None):
        t.do(a, f"avrcp ct {command}")
        for c in [answer] if isinstance(answer, str) else answer:
            t.do(b, f"avrcp tg {c}")
        time.sleep(0.1)
        t.air(what or command, *patterns)

    ask("get_unit", "send_unit_rsp", r"(?i)unit[ _]info")
    ask("get_subunit", "send_subunit_rsp", r"(?i)subunit[ _]info")
    ask("get_caps company", "send_get_caps_rsp", r"(?i)GetCapabilities", r"(?i)Bluetooth SIG|0x001958", what="Company capability")
    ask("get_caps events", "send_get_caps_rsp", r"(?i)GetCapabilities", r"(?i)PLAYBACK_STATUS_CHANGED|playback status", what="Event capability")
    ask("play", ["send_passthrough_rsp op play pressed", "send_passthrough_rsp op play released"], r"(?i)pass.?through", r"(?i)\bplay\b", what="Play")
    ask("pause", ["send_passthrough_rsp op pause pressed", "send_passthrough_rsp op pause released"], r"(?i)pass.?through", r"(?i)\bpause\b", what="Pause")
    ask("register_notification 0x01", ["send_notification_rsp 0x01 interim 0", "send_notification_rsp 0x01 changed 1"],
        r"(?i)RegisterNotification", r"(?i)PLAYBACK_STATUS_CHANGED|playback status", r"(?i)changed", r"(?i)playing", what="Playback status changes to playing")
    ask("register_notification 0x02", ["send_notification_rsp 0x02 interim 1", "send_notification_rsp 0x02 changed 2"],
        r"(?i)RegisterNotification", r"(?i)TRACK_CHANGED|track", what="Track changes")
    ask("register_notification 0x0d", ["send_notification_rsp 0x0d interim 10", "send_notification_rsp 0x0d changed 20"],
        r"(?i)RegisterNotification", r"(?i)volume", what="Volume changes")
    ask("get_play_status", "send_get_play_status_rsp", r"(?i)GetPlayStatus", r"180000|180 s|3:00", what="Play status, 180 s long")
    ask("get_element_attrs", "send_get_element_attrs_rsp 0", r"(?i)GetElementAttributes", r"Test Title", r"Test Artist", what="Title and artist")
    ask("get_element_attrs", "send_get_element_attrs_rsp 1", r"(?i)GetElementAttributes|RequestContinuingResponse", r"(?i)start|continu", what="Fragmented attributes")
    ask("set_absolute_volume 50", "send_absolute_volume_rsp 50", r"(?i)SetAbsoluteVolume", r"\b50\b|0x32|39", what="Volume 50")
    ask("list_app_attrs", "send_list_player_app_setting_attrs_rsp 2 0x01 0x02", r"(?i)ListPlayerApplicationSettingAttributes", r"(?i)equali[sz]er", r"(?i)repeat", what="Player settings")
    ask("list_app_vals 2", "send_list_player_app_setting_vals_rsp 2 0x01 0x02", r"(?i)ListPlayerApplicationSettingValues", what="Values of a setting")
    ask("get_app_curr 1 2", "send_get_curr_player_app_setting_val_rsp 2 0x01 0x01 0x02 0x02", r"(?i)GetCurrentPlayerApplicationSettingValue", r"(?i)repeat", what="Current settings")
    ask("set_app_val 2 2", "send_set_player_app_setting_val_rsp", r"(?i)SetPlayerApplicationSettingValue", r"(?i)repeat", what="Change a setting")
    ask("get_app_attr_text 1", "send_get_player_app_setting_attr_text_rsp", r"(?i)GetPlayerApplicationSettingAttributeText", what="Setting name")
    ask("get_app_val_text 1 1", "send_get_player_app_setting_val_text_rsp", r"(?i)GetPlayerApplicationSettingValueText", what="Value name")
    ask("inform_displayable_char 0x6a", "send_inform_displayable_char_rsp", r"(?i)InformDisplayableCharacterSet", r"UTF-8", what="Character set")
    ask("inform_batt 1", "send_inform_batt_status_of_ct_rsp", r"(?i)InformBatteryStatusOfCT", r"(?i)warning", what="Battery warning")
    ask("set_addressed_player 1", "send_set_addressed_player_rsp", r"(?i)SetAddressedPlayer", what="Addressed player")
    ask("play_item 1 0000000000000001 1", "send_play_item_rsp", r"(?i)PlayItem", what="Play item")
    ask("add_to_now_playing 1 0000000000000001 1", "send_add_to_now_playing_rsp", r"(?i)AddToNowPlaying", what="Add to now playing")
    t.do(a, "avrcp browsing_connect", "browsing connected", 5)
    ask("set_browsed_player 1", "send_browsed_player_rsp", r"(?i)SetBrowsedPlayer", r"Music", what="Browsed player with folder Music")
    ask("get_folder_items", "send_get_folder_items_rsp", r"(?i)GetFolderItems", what="Folder items")
    ask("change_path", "send_change_path_rsp", r"(?i)ChangePath", what="Change path")
    ask("get_item_attrs", "send_get_item_attrs_rsp", r"(?i)GetItemAttributes", what="Item attributes")
    ask("get_total_number_of_items", "send_get_total_number_of_items_rsp", r"(?i)GetTotalNumberOfItems", what="Number of items")
    ask("search hello", "send_search_rsp", r"(?i)\bSearch", r"hello", what="Search for hello")
    t.do(a, "avrcp browsing_disconnect")
    time.sleep(0.4)
    t.do(a, "avrcp disconnect", "AVRCP CT disconnected", 5)


def spp(t):
    m = t.do(t.b, "spp register_with_channel 9", r"registered|channel")
    connect(t)
    t.do(t.a, "spp connect_by_channel 9", r"connected", 6, need=True)
    t.air("RFCOMM session", r"RFCOMM", r"SABM", r"DLCI: 0|DLCI 0")
    t.air("Parameter negotiation", r"RFCOMM", r"\bPN\b|DLC parameter negotiation")
    t.air("Channel 9", r"RFCOMM", r"SABM", r"(?i)channel:? 9|DLCI:? 1[89]")
    t.air("Modem status", r"\bMSC\b|Modem status")
    for n in (5, 40, 200):
        t.do(t.a, f"spp send {n}")
        time.sleep(0.2)
    t.do(t.b, "spp send 30")
    t.air("Data", r"RFCOMM", r"UIH", count=4)
    t.do(t.a, "spp rls overrun")
    t.air("Line status overrun", r"\bRLS\b|line status", r"(?i)overrun")
    t.do(t.a, "spp disconnect", timeout=3)
    time.sleep(0.4)
    t.air("Channel closed", r"RFCOMM", r"DISC")


def hfp_connect(t, hf, ag):
    t.do(hf, "hfp hf reg")
    t.do(ag, "hfp ag reg")
    connect(t)
    # The gateway connects. The link stalls in the ESP32 controllers when the hands-free unit does.
    t.do(ag, "hfp ag connect 1", peer="HF connected", timeout=8, need=True)
    time.sleep(0.5)


def hfp(t):
    hf, ag = t.a, t.b
    hfp_connect(t, hf, ag)
    t.air("Features of the HF", r"AT\+BRSF=\d+")
    t.air("Features of the AG", r"\+BRSF: ?\d+")
    t.air("Codecs", r"AT\+BAC=")
    t.air("Indicators", r"\+CIND: ?\(")
    t.air("Indicator reports on", r"AT\+CMER=3,0,0,1")
    t.air("Call hold features", r"AT\+CHLD=\?")
    t.do(hf, "hfp hf cli enable")
    t.air("Caller number reports", r"AT\+CLIP=1")
    t.do(hf, "hfp hf operator")
    t.air("Operator", r"AT\+COPS\?")
    t.do(hf, "hfp hf vgs 9", peer="vgs 9")
    t.air("Speaker volume 9", r"AT\+VGS=9")
    t.do(ag, "hfp ag vgm 7", peer="VGM 7")
    t.air("Microphone volume 7", r"\+VGM[:=] ?7")
    t.do(ag, "hfp ag battery_level 3", peer="battery 3")
    t.air("Battery indicator", r"\+CIEV: ?\d+,3", r"(?i)batt")
    t.do(ag, "hfp ag signal_strength 4", peer="signal 4")
    t.air("Signal indicator", r"\+CIEV: ?\d+,4", r"(?i)signal")
    t.do(hf, "hfp hf turn_off_ecnr")
    t.air("Echo cancelling off", r"AT\+NREC=0")
    t.do(hf, "hfp hf query_subscriber")
    t.air("Own number", r"AT\+CNUM")
    t.do(hf, "hfp hf battery 80")
    t.air("Battery of the HF, 80 %", r"AT\+BIEV=2,80")
    # Ringing in band needs an audio link.
    t.do(ag, "hfp ag inband_ringtone disable")
    t.air("Ringtone not in band", r"\+BSIR: ?0")
    t.do(ag, "hfp ag remote_incoming 5551234", peer="HF call .* incoming")
    time.sleep(1.2)
    t.air("Incoming call", r"\+CIEV", r"(?i)callsetup|call setup")
    t.air("Ring", r"RING\\r")
    t.air("Caller 5551234", r"\+CLIP", r"5551234")
    t.do(hf, "hfp hf query_calls")
    time.sleep(0.4)
    t.air("Current calls", r"\+CLCC: ?1")
    t.do(hf, "hfp hf reject 0", "rejected", 5)
    t.air("Reject", r"AT\+CHUP")
    time.sleep(0.8)
    t.do(hf, "hfp hf disconnect", "HF disconnected", 5)


def hfp_call(t):
    # The gateway is central here: the ESP32 loses the link when the peripheral asks for the audio link.
    hf, ag = t.b, t.a
    hfp_connect(t, hf, ag)
    t.do(hf, "hfp hf auto_select_codec enable")
    t.do(ag, "hfp ag inband_ringtone disable")
    t.do(ag, "hfp ag remote_incoming 5551234", peer="HF call .* incoming")
    time.sleep(1)
    t.do(hf, "hfp hf accept 0", "accepted", 5)
    t.air("Answer", r"\bATA\b")
    time.sleep(1.5)
    t.air("Codec selection", r"\+BCS")
    t.air("Synchronous link", r"(?i)LMP_e?SCO_LINK_REQ")
    t.do(hf, "hfp hf transmit_dtmf_code 0 5", peer="DTMF")
    t.air("DTMF 5", r"AT\+VTS=5")
    t.do(hf, "hfp hf terminate 0", "terminated", 5)
    t.air("Hang up", r"AT\+CHUP")
    time.sleep(0.8)
    t.do(hf, "hfp hf number_call 123456789", peer="number call|outgoing")
    t.air("Dial 123456789", r"ATD123456789;")
    time.sleep(0.5)
    t.do(ag, "hfp ag remote_ringing 0")
    t.do(ag, "hfp ag remote_accept 0")
    time.sleep(1)
    t.do(ag, "hfp ag remote_terminate 0")
    time.sleep(0.6)
    t.do(hf, "hfp hf voice_recognition activate")
    t.air("Voice recognition", r"AT\+BVRA=1")
    time.sleep(0.4)
    t.do(hf, "hfp hf voice_recognition deactivate")
    t.do(hf, "hfp hf disconnect", "HF disconnected", 5)


def hid(t):
    host, dev = t.a, t.b
    t.do(dev, "hid_device register", "registered")
    t.do(host, "hid_host register", "registered")
    connect(t)
    t.do(host, "hid_host sdp_discover", "HID descriptor", 5)
    t.air("HID service record", r"SDP", r"HIDDescriptorList", r"HIDBootDevice")
    t.do(host, "hid_host connect", "HID Host: connected", 6, need=True)
    t.air("Control channel", r"L2CAP_CONNECTION_REQ", r"0x0011")
    t.air("Interrupt channel", r"L2CAP_CONNECTION_REQ", r"0x0013")
    t.do(dev, "hid_device send", quiet=True)
    for c in ("hid_device send move 5 -3", "hid_device send 1 5 3"):
        t.do(dev, c, quiet=True)
    t.air("Mouse report", r"HID", r"(?i)input")
    t.do(host, "hid_host get_protocol", "get_protocol", 3)
    t.air("Get protocol", r"GET_PROTOCOL")
    time.sleep(0.6)  # one request at a time
    t.do(host, "hid_host set_protocol boot", "set_protocol done", 3)
    t.air("Set boot protocol", r"SET_PROTOCOL", r"(?i)boot")
    t.do(host, "hid_host set_protocol report", "set_protocol done", 3)
    t.do(host, "hid_host get_report 1 2 8", "get_report", 3)
    t.air("Get input report", r"GET_REPORT", r"(?i)input")
    time.sleep(0.6)  # until the report has arrived
    t.do(host, "hid_host set_report 2 01 02", "set_report done", 3)
    t.air("Set output report", r"SET_REPORT", r"(?i)output")
    t.do(host, "hid_host send 01 02")
    t.do(host, "hid_host suspend", "suspended", 3)
    t.air("Suspend", r"HID", r"(?i)\bsuspend\b")
    t.do(host, "hid_host exit_suspend", "exit_suspend", 3)
    t.air("Exit suspend", r"(?i)exit suspend")
    t.do(host, "hid_host vcu", timeout=4)
    time.sleep(0.8)
    t.air("Virtual cable unplug", r"(?i)virtual cable unplug")


def goep(t):
    a, b = t.a, t.b
    m = t.do(b, "goep register-rfcomm 0", r"(?i)channel\D*(\d+)")
    channel = m[1] if m else "1"
    connect(t)
    t.do(a, f"goep connect-rfcomm {channel}", "(?i)connected", 6, need=True)
    t.do(b, "goep server reg")
    t.do(a, "goep client conn 255")
    t.do(b, "goep server conn success 255")
    t.air("OBEX connect", r"OBEX", r"(?i)connect", r"(?i)version|1\.")
    t.air("OBEX success", r"OBEX", r"(?i)success|0xa0")
    t.do(a, "goep alloc-buf")
    t.do(a, f"goep add-header name {'hello.txt\0'.encode('utf-16-be').hex()}")
    t.do(a, "goep add-header len 10")
    t.do(a, "goep add-header end_body 1234567890")
    t.do(a, "goep client put true")
    t.do(b, "goep server put success")
    t.air("Put hello.txt", r"OBEX", r"(?i)put", r"hello\.txt")
    t.do(a, "goep client setpath parent")
    t.do(b, "goep server setpath success")
    t.air("Set path", r"OBEX", r"(?i)set ?path")
    t.do(a, "goep client get true")
    t.do(b, "goep alloc-buf")
    t.do(b, "goep add-header end_body 1234567890")
    t.do(b, "goep server get success")
    t.air("Get", r"OBEX", r"(?i)\bget\b")
    t.do(a, "goep client disconn")
    t.do(b, "goep server disconn success")
    t.air("OBEX disconnect", r"OBEX", r"(?i)disconnect")
    t.do(a, "goep disconnect-rfcomm")


def pbap(t):
    pce, pse = t.a, t.b
    m = t.do(pse, "pbap pse rfcomm_register", r"(?i)channel\D*(?:0x)?([0-9a-f]+)")
    t.do(pse, "pbap pse l2cap_register")
    t.do(pse, "pbap pse register")
    connect(t)
    t.do(pce, "pbap pce sdp_reg")
    t.do(pce, "pbap pce sdp_discover")
    time.sleep(1)
    t.air("Phone book service record", r"SDP", r"(?i)Phonebook Access|PBAP")
    t.do(pce, f"pbap pce connect_rfcomm {m[1] if m else 1}", "(?i)connected", 6, need=True)
    def ask(command, answer):
        t.exchange(pce, f"pbap pce {command}", pse, f"pbap pse {answer}", before="pbap alloc_buf")

    ask("connect 300", "connect_rsp 300 success")
    t.air("Connect to the phone book", r"OBEX", r"(?i)connect", r"(?i)Phone ?book|PBAP")
    ask("pull_pb telecom/pb.vcf", "pull_phone_book_rsp noerror")
    t.air("Phone book telecom/pb.vcf", r"OBEX", r"telecom/pb\.vcf")
    t.air("vCard", r"BEGIN:VCARD")
    ask("pull_vcard_listing telecom/pb", "pull_vcard_listing_rsp noerror")
    t.air("vCard listing", r"OBEX", r"x-bt/vcard-listing")
    ask("pull_vcard_entry telecom/pb/1.vcf", "pull_vcard_entry_rsp noerror")
    t.air("vCard entry", r"OBEX", r"telecom/pb/1\.vcf")
    ask("set_phone_book 0x02 telecom", "set_phone_book_rsp success")
    t.air("Change folder", r"OBEX", r"(?i)set ?path", r"telecom")
    ask("disconnect", "disconnect_rsp success")
    t.air("Disconnect", r"OBEX", r"(?i)disconnect")
    t.do(pce, "pbap pce disconnect_rfcomm")


def map_(t):
    mce, mse = t.a, t.b
    t.do(mse, "map mse mas register")
    m = t.do(mse, "map mse mas rfcomm_register", r"(?i)channel\D*(?:0x)?([0-9a-f]+)")
    connect(t)
    t.do(mce, "map mce mas discover")
    time.sleep(1)
    t.air("Message access record", r"SDP", r"(?i)Message Access")
    t.do(mce, f"map mce mas rfcomm_connect {m[1] if m else 1} 0 7fffff", "(?i)connected", 6, need=True)
    def ask(command, answer, *patterns, what):
        t.exchange(mce, f"map mce mas {command}", mse, f"map mse mas {answer}")
        t.air(what, r"OBEX", *patterns)

    ask("connect", "connect success", r"(?i)connect", r"(?i)Message Access|MAP", what="Connect to messages")
    ask("set_folder telecom", "set_folder success", r"(?i)set ?path", r"telecom", what="Folder telecom")
    ask("get_folder_listing", "get_folder_listing noerror", r"x-obex/folder-listing", what="Folder listing")
    ask("set_ntf_reg", "set_ntf_reg noerror", r"NotificationRegistration", what="Notifications on")
    ask("get_msg_listing", "get_msg_listing noerror", r"MAP-msg-listing", what="Message listing")
    ask("get_msg 0000000000000001", "get_msg noerror", r"x-bt/message", what="Message")
    ask("set_msg_status 0000000000000001", "set_msg_status noerror", r"messageStatus", what="Message status")
    ask("update_inbox", "update_inbox noerror", r"MAP-messageUpdate", what="Update inbox")
    ask("disconnect", "disconnect success", r"(?i)disconnect", what="Disconnect")
    t.do(mce, "map mce mas rfcomm_disconnect")


def bip(transport):
    """Image push and image pull. Over L2CAP the channel uses Enhanced Retransmission mode."""
    def scenario(t):
        client, server = t.a, t.b
        m = t.do(server, f"bip register-{transport} 0", r"(?i)(?:channel|psm)\D*?(?:0x)?([0-9a-f]+)")
        port = m[1] if m else "1"
        t.do(server, "bip sdp set_features 0x1ff")
        t.do(server, "bip sdp set_functions 0x1ffff")
        t.do(server, "bip sdp reg")
        connect(t)
        t.do(client, "bip sdp discover")
        time.sleep(1)
        t.air("Imaging record", r"SDP", r"(?i)Imaging")

        def open_(kind):
            t.do(server, f"bip server reg {kind}")
            t.do(client, f"bip connect-{transport} {port}", "transport connected", 6, need=True)
            t.do(client, "bip client set_feats_funcs")
            t.exchange(client, f"bip client conn {kind}", server, "bip server conn success")

        def close():
            t.exchange(client, "bip client disconn", server, "bip server disconn success")
            t.do(client, f"bip disconnect-{transport}", "transport disconnected", 5)
            t.do(server, "bip server unreg", quiet=True)

        def ask(command, *patterns, what):
            t.exchange(client, f"bip client {command}", server, f"bip server {command} noerror")
            t.air(what, r"OBEX", *patterns)

        open_(0)
        t.air("Connect to image push", r"OBEX", r"(?i)connect", r"(?i)image push|imaging")
        ask("get_caps", r"x-bt/img-capabilities", what="Capabilities")
        ask("put_image", r"x-bt/img-img", r"(?i)\bput\b", what="Put image")
        ask("put_linked_thumbnail", r"x-bt/img-thm", what="Put thumbnail")
        close()
        t.air("Disconnect", r"OBEX", r"(?i)disconnect")
        open_(1)
        ask("get_image_list", r"x-bt/img-listing", r"(?i)returned handles", what="Image list")
        ask("get_image_properties", r"x-bt/img-properties", r"(?i)1000001|image.?handle", what="Image properties")
        ask("get_image", r"x-bt/img-img", r"(?i)\bget\b", what="Get image")
        ask("delete_image", r"(?i)delete.?image", what="Delete image")
        close()
    return scenario


def network(t):
    user, access = t.a, t.b
    t.do(access, "bnep register", "registered")
    connect(t)
    t.do(user, "bnep connect", "BNEP connected", 6, peer="BNEP connected", need=True)
    t.air("Channel for networking", r"L2CAP_CONNECTION_REQ", r"BNEP|0x000f")

    def send(board, packet, what, *patterns):
        t.do(board, f"bnep send {packet}")
        t.air(what, r"BNEP", *patterns)

    ip = "4500001c0000400040110000" + "0a000002" + "0a000001" + "30390035" + "00080000"
    ip6 = "6000000000083a40" + "fe80" + "00" * 13 + "02" + "fe80" + "00" * 13 + "01" + "8000000000010001"
    arp = "0001080006040001" + "020000000001" + "0a000002" + "00" * 6 + "0a000001"
    send(user, "0100" + "ff", "Unknown command", r"(?i)not understood", "0xff")
    send(user, "0101" + "02" + "1116" + "1115", "Connect to the access point", r"(?i)access point \(NAP\)", r"PANU")
    send(access, "0102" + "0000", "Accepted", r"(?i)connect response", r"(?i)success")
    send(user, "0103" + "0008" + "08000800" + "08060806", "Protocol filter", r"(?i)protocol filter", r"0x0800", r"0x0806")
    send(access, "0104" + "0000", "Filter accepted", r"(?i)protocol filter response", r"(?i)success")
    send(user, "0105" + "000c" + "01005e000000" + "01005e0000ff", "Multicast filter", r"(?i)multicast filter", r"01:00:5E:00:00:FF")
    send(access, "0106" + "0004", "Filter refused", r"(?i)multicast filter response", r"(?i)refused")
    send(user, "00" + "ff" * 6 + "020000000001" + "0806" + arp, "ARP", r"ARP who has 10\.0\.0\.1")
    send(user, "02" + "0800" + ip, "IPv4", r"UDP 10\.0\.0\.2:12345 → 10\.0\.0\.1:53")
    send(access, "03" + "020000000002" + "86dd" + ip6, "IPv6 with a source", r"ICMPv6 fe80::2 → fe80::1", r"02:00:00:00:00:02")
    send(access, "84" + "020000000001" + "0800" + "0007" + "03" + "0004" + "08000800" + ip, "Extension header", r"(?i)extension", r"(?i)protocol filter")
    t.do(user, "bnep disconnect", "BNEP disconnected")


def voice(codec):
    """A 1 kHz tone on an audio link without encryption. The ESP32 controller crashes when it sends encrypted voice."""
    def scenario(t):
        t.do(t.b, f"voice listen {codec}", "accepted")
        connect(t, pair=False)
        t.do(t.a, f"voice open {codec}", "Voice link connected", 6, peer="Voice link connected", need=True)
        t.air("Synchronous link", r"(?i)LMP_e?SCO_LINK_REQ", "transparent" if codec == "msbc" else "CVSD")
        time.sleep(0.4)
        t.do(t.a, f"voice on {codec}", "Voice on", need=True)
        time.sleep(4)
        t.do(t.a, "voice off", "Voice off")
        t.air("Voice packets", r"^EV3\b", count=600)
        t.tone = 1000
        t.do(t.a, "voice close", "Voice link disconnected", 5)
        t.air("Link closed", r"(?i)LMP_REMOVE_e?SCO_LINK_REQ")
    return scenario


SCENARIOS = {"gap": gap, "sdp": sdp, "l2cap": l2cap, "l2cap-basic": l2cap_mode("1011", "none", "Basic"),
             "l2cap-ret": l2cap_mode("1013", "ret", "Retransmission"), "l2cap-fc": l2cap_mode("1015", "fc", "Flow control"),
             "l2cap-ertm": l2cap_mode("1017", "eret", "Enhanced Retransmission"),
             "l2cap-stream": l2cap_mode("1019", "stream", "Streaming"), "a2dp": a2dp, "avrcp": avrcp, "spp": spp, "hfp": hfp, "hfp-call": hfp_call, "hid": hid,
             "goep": goep, "pbap": pbap, "map": map_, "bip": bip("rfcomm"), "bip-l2cap": bip("l2cap"), "network": network,
             "voice": voice("cvsd"), "voice-wideband": voice("msbc")}
