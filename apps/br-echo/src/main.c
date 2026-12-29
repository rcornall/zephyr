#include <errno.h>
#include <string.h>
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/classic/classic.h>
#include <zephyr/bluetooth/classic/l2cap_br.h>
#include <zephyr/bluetooth/conn.h>
#include <zephyr/bluetooth/l2cap.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/byteorder.h>

#define RESPONDER "btchan-echo"
#define MAX_PAYLOAD 40

NET_BUF_POOL_FIXED_DEFINE(pool, 3, BT_L2CAP_BR_ECHO_REQ_RESERVE + MAX_PAYLOAD,
			  CONFIG_BT_CONN_TX_USER_DATA_SIZE, NULL);

static size_t payload(uint8_t *data, uint32_t seq)
{
	size_t len = (seq & 1) ? MAX_PAYLOAD : 12;

	memcpy(data, "BTAN", 4);
	sys_put_le32(seq, data + 4);
	for (size_t i = 8; i < len; ++i) {
		data[i] = (uint8_t)(i + seq);
	}
	return len;
}

static bool check_packet(const struct net_buf *buf)
{
	uint8_t expected[MAX_PAYLOAD];

	if (buf->len < 8) {
		return false;
	}
	uint32_t seq = sys_get_le32(buf->data + 4);
	size_t len = payload(expected, seq);
	bool valid = buf->len == len && !memcmp(buf->data, expected, len);

	printk("%u rx seq=%u len=%u %s\n", k_uptime_get_32(), seq, buf->len,
	       valid ? "ok" : "bad payload");
	return valid;
}

static void connected(struct bt_conn *conn, uint8_t err)
{
	struct bt_conn_info info;

	if (err) {
		printk("Connection failed 0x%02x\n", err);
	} else if (!bt_conn_get_info(conn, &info) && info.type == BT_CONN_TYPE_BR) {
		printk("BR/EDR connected to %s\n", bt_addr_str(info.br.dst));
	}
}

static void disconnected(struct bt_conn *conn, uint8_t reason)
{
	printk("Disconnected 0x%02x\n", reason);
}

BT_CONN_CB_DEFINE(callbacks) = {
	.connected = connected,
	.disconnected = disconnected,
};

#ifdef CONFIG_ECHO_INITIATOR
static struct bt_br_discovery_result results[8];
static K_SEM_DEFINE(inquiry_done, 0, 1);
static K_TIMER_DEFINE(echo_timer, NULL, NULL);
static size_t result_count;

static void inquiry_complete(const struct bt_br_discovery_result *devices, size_t count)
{
	result_count = count;
	k_sem_give(&inquiry_done);
}

static struct bt_br_discovery_cb discovery = { .timeout = inquiry_complete };

static struct bt_conn *find_peer(void)
{
	const struct bt_br_discovery_param param = { .length = 4 };
	int err = bt_br_discovery_start(&param, results, ARRAY_SIZE(results));

	if (err) {
		printk("Inquiry failed %d\n", err);
		return NULL;
	}
	printk("Looking for %s\n", RESPONDER);
	k_sem_take(&inquiry_done, K_FOREVER);
	for (size_t i = 0; i < result_count; ++i) {
		const uint8_t *eir = results[i].eir;

		/* The responder puts its name first in the inquiry response. */
		if (eir[0] == sizeof(RESPONDER) &&
		    (eir[1] == BT_DATA_NAME_COMPLETE || eir[1] == BT_DATA_NAME_SHORTENED) &&
		    !memcmp(eir + 2, RESPONDER, sizeof(RESPONDER) - 1)) {
			printk("Paging %s\n", bt_addr_str(&results[i].addr));
			return bt_conn_create_br(&results[i].addr, BT_BR_CONN_PARAM_DEFAULT);
		}
	}
	return NULL;
}

static void response(struct bt_conn *conn, struct net_buf *buf)
{
	check_packet(buf);
}

static struct bt_l2cap_br_echo_cb echo = { .rsp = response };

static int run(void)
{
	const k_timeout_t period = K_USEC(12500);
	uint32_t seq = 0;

	bt_br_discovery_cb_register(&discovery);
	for (;;) {
		struct bt_conn *conn = find_peer();
		struct bt_conn_info info;

		if (!conn) {
			k_sleep(K_SECONDS(1));
			continue;
		}
		k_timer_start(&echo_timer, period, period);
		while (k_timer_status_sync(&echo_timer)) {
			if (bt_conn_get_info(conn, &info)) {
				break;
			}
			if (info.state == BT_CONN_STATE_CONNECTING) {
				continue;
			}
			if (info.state != BT_CONN_STATE_CONNECTED) {
				break;
			}
			struct net_buf *buf = net_buf_alloc(&pool, K_NO_WAIT);

			if (!buf) {
				continue;
			}
			net_buf_reserve(buf, BT_L2CAP_BR_ECHO_REQ_RESERVE);
			uint8_t data[MAX_PAYLOAD];
			size_t len = payload(data, seq);

			net_buf_add_mem(buf, data, len);
			int err = bt_l2cap_br_echo_req(conn, buf);

			if (err) {
				net_buf_unref(buf);
				if (err != -EBUSY) {
					printk("Request failed %d\n", err);
				}
			} else {
				printk("%u tx seq=%u len=%u\n", k_uptime_get_32(), seq++, len);
			}
		}
		k_timer_stop(&echo_timer);
		bt_conn_unref(conn);
		k_sleep(K_SECONDS(1));
	}
	CODE_UNREACHABLE;
}
#else
static void request(struct bt_conn *conn, uint8_t id, struct net_buf *buf)
{
	if (!check_packet(buf)) {
		return;
	}
	struct net_buf *reply = net_buf_alloc(&pool, K_NO_WAIT);

	if (!reply) {
		printk("No echo buffer\n");
		return;
	}
	net_buf_reserve(reply, BT_L2CAP_BR_ECHO_RSP_RESERVE);
	net_buf_add_mem(reply, buf->data, buf->len);
	int err = bt_l2cap_br_echo_rsp(conn, id, reply);

	if (err) {
		net_buf_unref(reply);
		printk("Reply failed %d\n", err);
	}
}

static struct bt_l2cap_br_echo_cb echo = { .req = request };

static int run(void)
{
	const struct bt_data name = BT_DATA(BT_DATA_NAME_COMPLETE, RESPONDER,
					    sizeof(RESPONDER) - 1);
	int err = bt_br_write_eir(&name, 1, false);

	if (!err) {
		err = bt_br_set_connectable(true, NULL);
	}
	if (!err) {
		err = bt_br_set_discoverable(true, false);
	}
	return err;
}
#endif

int main(void)
{
	int err = bt_enable(NULL);

	if (!err) {
		err = bt_l2cap_br_echo_cb_register(&echo);
	}
	if (!err) {
		struct bt_br_oob local;

		if (!bt_br_oob_get_local(&local)) {
			printk("%s %s\n", bt_get_name(), bt_addr_str(&local.addr));
		}
		err = run();
	}
	if (err) {
		printk("BR/EDR setup failed %d\n", err);
	}
	return err;
}
