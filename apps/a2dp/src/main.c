/*
 * SDP record adapted from Zephyr samples/bluetooth/classic/a2dp_sink.
 * Copyright 2024-2025 NXP
 * SPDX-License-Identifier: Apache-2.0
 */
#include "bench.h"
#include "peers.h"
#include "host/keys.h"
#include <zephyr/drivers/gpio.h>

#ifdef CONFIG_BT_A2DP_SOURCE
#define SERVICE BT_SDP_AUDIO_SOURCE_SVCLASS
#define ROLE BT_AVDTP_SOURCE
#define PEER SINK_ADDR
#define BLINK K_MSEC(100)
#else
#define SERVICE BT_SDP_AUDIO_SINK_SVCLASS
#define ROLE BT_AVDTP_SINK
#define PEER SOURCE_ADDR
#define BLINK K_MSEC(1000)
#endif

#define A2DP_VERSION 0x0104

static struct bt_sdp_attribute attrs[] = {
	BT_SDP_NEW_SERVICE,
	BT_SDP_LIST(
		BT_SDP_ATTR_SVCLASS_ID_LIST,
		BT_SDP_TYPE_SIZE_VAR(BT_SDP_SEQ8, 3),
		BT_SDP_DATA_ELEM_LIST(
		{
			BT_SDP_TYPE_SIZE(BT_SDP_UUID16),
			BT_SDP_ARRAY_16(SERVICE)
		},
		)
	),
	BT_SDP_LIST(
		BT_SDP_ATTR_PROTO_DESC_LIST,
		BT_SDP_TYPE_SIZE_VAR(BT_SDP_SEQ8, 16),
		BT_SDP_DATA_ELEM_LIST(
		{
			BT_SDP_TYPE_SIZE_VAR(BT_SDP_SEQ8, 6),
			BT_SDP_DATA_ELEM_LIST(
			{
				BT_SDP_TYPE_SIZE(BT_SDP_UUID16),
				BT_SDP_ARRAY_16(BT_SDP_PROTO_L2CAP)
			},
			{
				BT_SDP_TYPE_SIZE(BT_SDP_UINT16),
				BT_SDP_ARRAY_16(BT_UUID_AVDTP_VAL)
			},
			)
		},
		{
			BT_SDP_TYPE_SIZE_VAR(BT_SDP_SEQ8, 6),
			BT_SDP_DATA_ELEM_LIST(
			{
				BT_SDP_TYPE_SIZE(BT_SDP_UUID16),
				BT_SDP_ARRAY_16(BT_UUID_AVDTP_VAL)
			},
			{
				BT_SDP_TYPE_SIZE(BT_SDP_UINT16),
				BT_SDP_ARRAY_16(AVDTP_VERSION)
			},
			)
		},
		)
	),
	BT_SDP_LIST(
		BT_SDP_ATTR_PROFILE_DESC_LIST,
		BT_SDP_TYPE_SIZE_VAR(BT_SDP_SEQ8, 8),
		BT_SDP_DATA_ELEM_LIST(
		{
			BT_SDP_TYPE_SIZE_VAR(BT_SDP_SEQ8, 6),
			BT_SDP_DATA_ELEM_LIST(
			{
				BT_SDP_TYPE_SIZE(BT_SDP_UUID16),
				BT_SDP_ARRAY_16(BT_SDP_ADVANCED_AUDIO_SVCLASS)
			},
			{
				BT_SDP_TYPE_SIZE(BT_SDP_UINT16),
				BT_SDP_ARRAY_16(A2DP_VERSION)
			},
			)
		},
		)
	),
	BT_SDP_SERVICE_NAME(CONFIG_BT_DEVICE_NAME),
	BT_SDP_SUPPORTED_FEATURES(0x0001U),
};

static struct bt_sdp_record record = BT_SDP_RECORD(attrs);

struct bt_a2dp_stream stream;

static const struct gpio_dt_spec led = GPIO_DT_SPEC_GET(DT_ALIAS(led0), gpios);

static void blink(struct k_timer *timer)
{
	gpio_pin_toggle_dt(&led);
}

static K_TIMER_DEFINE(blink_timer, blink, NULL);

/* KEY:ADDR:ADDR as taken by btchan --link-key. The key is in HCI octet order. */
static void print_link_key(struct bt_conn *conn)
{
	const struct bt_keys_link_key *key = bt_keys_find_link_key(bt_conn_get_dst_br(conn));
	char hex[2 * sizeof(key->val) + 1];
	struct bt_br_oob local;

	if (!key || bt_br_oob_get_local(&local)) {
		return;
	}
	bin2hex(key->val, sizeof(key->val), hex, sizeof(hex));
	printk("Link key %s:%s:%s\n", hex, bt_addr_str(&local.addr), PEER);
}

static void security_changed(struct bt_conn *conn, bt_security_t level, enum bt_security_err err)
{
	printk("BR security L%u status=%u\n", level, err);
	if (!err) {
		print_link_key(conn);
	}
}

BT_CONN_CB_DEFINE(security_callbacks) = {
	.security_changed = security_changed,
};

int main(void)
{
	static bt_addr_t peer;
	struct bt_br_oob local;
	int err;

	if (!gpio_pin_configure_dt(&led, GPIO_OUTPUT_ACTIVE)) {
		k_timer_start(&blink_timer, BLINK, BLINK);
	}

	err = bt_enable(NULL);
	if (!err) {
		err = configure_tx_power();
	}
	if (!err) {
		err = bt_br_oob_get_local(&local);
	}
	if (!err) {
		printk("%s %s peer %s\n", bt_get_name(), bt_addr_str(&local.addr), PEER);
		err = bt_addr_from_str(PEER, &peer);
	}
	if (!err) {
		err = bt_sdp_register_service(&record);
	}
	if (!err) {
		err = bt_a2dp_register_ep(local_endpoint(), BT_AVDTP_AUDIO, ROLE);
	}
	if (!err) {
		bt_a2dp_stream_cb_register(&stream, &stream_ops);
		err = bt_a2dp_register_cb(&callbacks);
	}
	if (!err) {
		err = run(&peer);
	}
	printk("A2DP stopped (%d)\n", err);
	return err;
}
