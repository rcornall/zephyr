#pragma once

#include <errno.h>
#include <zephyr/kernel.h>
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/classic/a2dp.h>
#include <zephyr/bluetooth/classic/a2dp_codec_sbc.h>
#include <zephyr/bluetooth/classic/classic.h>
#include <zephyr/bluetooth/classic/sdp.h>
#include <zephyr/bluetooth/conn.h>
#include "media.h"

struct bt_a2dp_ep *local_endpoint(void);
extern struct bt_a2dp_cb callbacks;
extern struct bt_a2dp_stream stream;
extern struct bt_a2dp_stream_ops stream_ops;

int configure_tx_power(void);
void report_tx_power(struct bt_conn *conn);
int run(const bt_addr_t *peer);
