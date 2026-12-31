/* Sends a 1 kHz tone on the open call audio link, for `scripts/profiles.py`. */
#include <string.h>

#include <esp_bt.h>

#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/buf.h>
#include <zephyr/bluetooth/conn.h>
#include <zephyr/bluetooth/hci.h>
#include <zephyr/drivers/bluetooth.h>
#include <zephyr/shell/shell.h>
#include <zephyr/sys/byteorder.h>

#include "common/bt_shell_private.h"
#include "host/classic/sco_internal.h"
#include "host/shell/bt.h"

#define PACKET_MAX 120
/* Indicator, handle and length. */
#define HEAD 4

/* The tone in mSBC repeats after two frames of 7.5 ms. */
static const uint8_t msbc[2][57] = {
	{
		0xad, 0x00, 0x00, 0x4d, 0xbc, 0x00, 0x00, 0x00, 0xc5, 0x0e, 0x9b, 0x0e, 0xba, 0x59, 0x2c, 0x50,
		0xe9, 0xb0, 0xeb, 0xa5, 0x92, 0xc5, 0x0e, 0x9b, 0x0e, 0xba, 0x59, 0x2c, 0x50, 0xe9, 0xb0, 0xeb,
		0xa5, 0x92, 0xc5, 0x0e, 0x9b, 0x0e, 0xba, 0x59, 0x2c, 0x50, 0xe9, 0xb0, 0xeb, 0xa5, 0x92, 0xc5,
		0x0e, 0x9b, 0x0e, 0xba, 0x59, 0x2c, 0x50, 0xe9, 0xb0,
	},
	{
		0xad, 0x00, 0x00, 0x4d, 0xbc, 0x00, 0x00, 0x00, 0x3a, 0xe9, 0x64, 0xb1, 0x43, 0xa6, 0xc3, 0xae,
		0x96, 0x4b, 0x14, 0x3a, 0x6c, 0x3a, 0xe9, 0x64, 0xb1, 0x43, 0xa6, 0xc3, 0xae, 0x96, 0x4b, 0x14,
		0x3a, 0x6c, 0x3a, 0xe9, 0x64, 0xb1, 0x43, 0xa6, 0xc3, 0xae, 0x96, 0x4b, 0x14, 0x3a, 0x6c, 0x3a,
		0xe9, 0x64, 0xb1, 0x43, 0xa6, 0xc3, 0xae, 0x96, 0x48,
	},
};
/* The tone at 8 kHz. */
static const int16_t period[8] = {0, 5657, 8000, 5657, 0, -5657, -8000, -5657};
/* Sequence numbers of HFP 1.7.2 section 5.7.2. */
static const uint8_t sequence[4] = {0x08, 0x38, 0xc8, 0xf8};

NET_BUF_POOL_FIXED_DEFINE(voice_pool, 3, HEAD + PACKET_MAX, 0, NULL);
static K_SEM_DEFINE(tick, 0, 4);
static volatile bool running;
static bool wideband;
static uint16_t handle;
static uint32_t sent, refused, received;
static volatile uint8_t size;

/* The driver takes call audio for isochronous data and reports each packet as an error. Its arrival is the clock here. */
void __real_esp_vhci_host_register_callback(const esp_vhci_host_callback_t *callback);
static esp_vhci_host_callback_t driver, own;

static int receive(uint8_t *data, uint16_t len)
{
	if (data[0] != BT_HCI_H4_SCO) {
		return driver.notify_host_recv(data, len);
	}
	received++;
	size = MIN(data[3], PACKET_MAX);
	if (running) {
		k_sem_give(&tick);
	}
	return 0;
}

void __wrap_esp_vhci_host_register_callback(const esp_vhci_host_callback_t *callback)
{
	driver = *callback;
	own = driver;
	own.notify_host_recv = receive;
	__real_esp_vhci_host_register_callback(&own);
}

/* Of the endless series of frames, each with its header and padding to 60 bytes. */
static uint8_t frame_byte(uint32_t n)
{
	uint32_t frame = n / 60;

	switch (n % 60) {
	case 0:
		return 0x01;
	case 1:
		return sequence[frame % 4];
	case 59:
		return 0;
	default:
		return msbc[frame % 2][n % 60 - 2];
	}
}

static void voice(void *a, void *b, void *c)
{
	const struct device *hci = DEVICE_DT_GET(DT_CHOSEN(zephyr_bt_hci));
	uint32_t n = 0;

	while (true) {
		struct net_buf *buf;

		k_sem_take(&tick, K_FOREVER);
		if (!running) {
			continue;
		}
		buf = net_buf_alloc(&voice_pool, K_NO_WAIT);
		if (!buf) {
			continue;
		}
		net_buf_add_u8(buf, BT_HCI_H4_SCO);
		net_buf_add_le16(buf, handle);
		net_buf_add_u8(buf, size);
		for (int i = 0; i < size; i++, n++) {
			net_buf_add_u8(buf, wideband ? frame_byte(n) : (uint8_t)(period[n / 2 % 8] >> (n % 2 * 8)));
		}
		if (bt_hci_send(hci, buf)) {
			net_buf_unref(buf);
			refused++;
		} else {
			sent++;
		}
	}
}

K_THREAD_DEFINE(voice_thread, 1024, voice, NULL, NULL, NULL, 5, 0, 0);

static void find(struct bt_conn *conn, void *data)
{
	if (bt_hci_get_conn_handle(conn, &handle) == 0) {
		*(bool *)data = true;
	}
}

static int cmd_on(const struct shell *sh, size_t argc, char **argv)
{
	bool found = false;

	bt_conn_foreach(BT_CONN_TYPE_SCO, find, &found);
	if (!found) {
		shell_error(sh, "No call audio link");
		return -ENOTCONN;
	}
	wideband = strcmp(argv[1], "msbc") == 0;
	sent = refused = 0;
	running = true;
	shell_print(sh, "Voice on, %u packets of %u bytes received so far", received, size);
	return 0;
}

/* Zephyr lets the controllers take 3-EV5 packets, which the ESP32 then sends empty. With 2-EV3 its controller crashes. */
int __real_bt_hci_cmd_send_sync(uint16_t opcode, struct net_buf *buf, struct net_buf **rsp);

int __wrap_bt_hci_cmd_send_sync(uint16_t opcode, struct net_buf *buf, struct net_buf **rsp)
{
	if (opcode == BT_HCI_OP_SETUP_SYNC_CONN) {
		struct bt_hci_cp_setup_sync_conn *cp = (void *)buf->data;

		cp->pkt_type = sys_cpu_to_le16(HCI_PKT_TYPE_ESCO_EV3 | HCI_PKT_TYPE_ESCO_2EV3 | HCI_PKT_TYPE_ESCO_3EV3 |
					       HCI_PKT_TYPE_ESCO_2EV5 | HCI_PKT_TYPE_ESCO_3EV5);
		cp->max_latency = sys_cpu_to_le16(13);
		cp->retrans_effort = 2;
	}
	return __real_bt_hci_cmd_send_sync(opcode, buf, rsp);
}

static void connected(struct bt_sco_chan *chan)
{
	bt_shell_print("Voice link connected");
}

static void disconnected(struct bt_sco_chan *chan, uint8_t reason)
{
	bt_shell_print("Voice link disconnected (0x%02x)", reason);
}

static const struct bt_sco_chan_ops ops = {
	.connected = connected,
	.disconnected = disconnected,
};
static struct bt_sco_chan chan = {.ops = &ops};

static int accept(const struct bt_sco_accept_info *info, struct bt_sco_chan **into)
{
	*into = &chan;
	return 0;
}

static struct bt_sco_server server = {
	.sec_level = BT_SECURITY_L1,
	.accept = accept,
};

static void codec(const char *name)
{
	wideband = strcmp(name, "msbc") == 0;
	/* 16-bit samples to CVSD, or 8 bits transparent: with 16 bits the controller leaves out every other byte. */
	chan.voice_setting = wideband ? 0x43 : 0x60;
}

static int cmd_listen(const struct shell *sh, size_t argc, char **argv)
{
	int err = bt_sco_server_register(&server);

	codec(argv[1]);
	shell_print(sh, err ? "Failed (%d)" : "Voice link accepted from now on", err);
	return err;
}

static int cmd_open(const struct shell *sh, size_t argc, char **argv)
{
	struct bt_conn *sco;

	if (!default_conn) {
		return -ENOTCONN;
	}
	codec(argv[1]);
	sco = bt_conn_create_sco(bt_conn_get_dst_br(default_conn), &chan);
	if (!sco) {
		return -EIO;
	}
	bt_conn_unref(sco);
	return 0;
}

static int cmd_close(const struct shell *sh, size_t argc, char **argv)
{
	return chan.sco ? bt_conn_disconnect(chan.sco, BT_HCI_ERR_REMOTE_USER_TERM_CONN) : -ENOTCONN;
}

static int cmd_off(const struct shell *sh, size_t argc, char **argv)
{
	running = false;
	shell_print(sh, "Voice off, %u sent, %u refused", sent, refused);
	return 0;
}

SHELL_STATIC_SUBCMD_SET_CREATE(voice_cmds,
	SHELL_CMD_ARG(on, NULL, "<cvsd|msbc>", cmd_on, 2, 0),
	SHELL_CMD_ARG(listen, NULL, "<cvsd|msbc> Accept a link without a profile", cmd_listen, 2, 0),
	SHELL_CMD_ARG(open, NULL, "<cvsd|msbc> Open a link without a profile", cmd_open, 2, 0),
	SHELL_CMD_ARG(close, NULL, "Close it", cmd_close, 1, 0),
	SHELL_CMD_ARG(off, NULL, "Stop", cmd_off, 1, 0),
	SHELL_SUBCMD_SET_END);

SHELL_CMD_REGISTER(voice, &voice_cmds, "1 kHz tone on the call audio link", NULL);
