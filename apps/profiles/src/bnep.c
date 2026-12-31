/* BNEP channel whose packets are given in hex, for `scripts/profiles.py`. */
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/conn.h>
#include <zephyr/bluetooth/l2cap.h>
#include <zephyr/shell/shell.h>
#include <zephyr/sys/util.h>

#include "common/bt_shell_private.h"
#include "host/shell/bt.h"

#define PSM 0x000f
/* The smallest that BNEP allows. */
#define MTU 1691

NET_BUF_POOL_FIXED_DEFINE(bnep_pool, 1, BT_L2CAP_SDU_BUF_SIZE(128), CONFIG_BT_CONN_TX_USER_DATA_SIZE, NULL);

static void connected(struct bt_l2cap_chan *chan)
{
	bt_shell_print("BNEP connected");
}

static void disconnected(struct bt_l2cap_chan *chan)
{
	bt_shell_print("BNEP disconnected");
}

static int received(struct bt_l2cap_chan *chan, struct net_buf *buf)
{
	bt_shell_print("BNEP received %u bytes", buf->len);
	return 0;
}

static const struct bt_l2cap_chan_ops ops = {
	.connected = connected,
	.disconnected = disconnected,
	.recv = received,
};

static struct bt_l2cap_br_chan bnep = {
	.chan.ops = &ops,
	.rx.mtu = MTU,
};

static int accept(struct bt_conn *conn, struct bt_l2cap_server *server, struct bt_l2cap_chan **chan)
{
	if (bnep.chan.conn) {
		return -ENOMEM;
	}
	*chan = &bnep.chan;
	return 0;
}

static struct bt_l2cap_server server = {
	.psm = PSM,
	.sec_level = BT_SECURITY_L2,
	.accept = accept,
};

static int cmd_register(const struct shell *sh, size_t argc, char **argv)
{
	int err = bt_l2cap_br_server_register(&server);

	shell_print(sh, err ? "Failed (%d)" : "BNEP registered", err);
	return err;
}

static int cmd_connect(const struct shell *sh, size_t argc, char **argv)
{
	return default_conn ? bt_l2cap_chan_connect(default_conn, &bnep.chan, PSM) : -ENOTCONN;
}

static int cmd_disconnect(const struct shell *sh, size_t argc, char **argv)
{
	return bt_l2cap_chan_disconnect(&bnep.chan);
}

static int cmd_send(const struct shell *sh, size_t argc, char **argv)
{
	uint8_t data[128];
	size_t len = hex2bin(argv[1], strlen(argv[1]), data, sizeof(data));
	struct net_buf *buf;
	int err;

	if (len == 0) {
		return -EINVAL;
	}
	buf = net_buf_alloc(&bnep_pool, K_SECONDS(1));
	if (!buf) {
		return -ENOBUFS;
	}
	net_buf_reserve(buf, BT_L2CAP_SDU_CHAN_SEND_RESERVE);
	net_buf_add_mem(buf, data, len);
	err = bt_l2cap_chan_send(&bnep.chan, buf);
	if (err < 0) {
		net_buf_unref(buf);
		shell_error(sh, "Failed (%d)", err);
	}
	return err < 0 ? err : 0;
}

SHELL_STATIC_SUBCMD_SET_CREATE(bnep_cmds,
	SHELL_CMD_ARG(register, NULL, "Accept channels", cmd_register, 1, 0),
	SHELL_CMD_ARG(connect, NULL, "Open a channel to the peer", cmd_connect, 1, 0),
	SHELL_CMD_ARG(disconnect, NULL, "Close the channel", cmd_disconnect, 1, 0),
	SHELL_CMD_ARG(send, NULL, "<packet in hex>", cmd_send, 2, 0),
	SHELL_SUBCMD_SET_END);

SHELL_CMD_REGISTER(bnep, &bnep_cmds, "BNEP packets", NULL);
