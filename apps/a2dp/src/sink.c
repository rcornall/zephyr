#include "bench.h"
#include <zephyr/bluetooth/sbc.h>

BT_A2DP_SBC_SINK_EP(endpoint, A2DP_SBC_SAMP_FREQ_32000, A2DP_SBC_CH_MODE_JOINT,
		    A2DP_SBC_BLK_LEN_16, A2DP_SBC_SUBBAND_8, A2DP_SBC_ALLOC_MTHD_LOUDNESS,
		    2, 35, false);

struct bt_a2dp_ep *local_endpoint(void)
{
	return &endpoint;
}

struct packet {
	uint32_t timestamp;
	uint16_t seq;
	uint8_t frames[PACKET_BYTES];
};

static const bt_addr_t *source;
K_MSGQ_DEFINE(queue, sizeof(struct packet), 12, 4);
static atomic_t dropped;
static struct sbc_decoder decoder;

static enum bt_br_conn_req_rsp accept_peer(const bt_addr_t *addr, uint32_t cod)
{
	return bt_addr_eq(addr, source) ? BT_BR_CONN_REQ_ACCEPT_PERIPHERAL :
					   BT_BR_CONN_REQ_REJECT_ADDR;
}

static int configure(struct bt_a2dp *a2dp, struct bt_a2dp_ep *ep, struct bt_a2dp_codec_cfg *cfg,
		     struct bt_a2dp_stream **out, uint8_t *error)
{
	*out = &stream;
	*error = 0;
	return 0;
}

static void receive(struct bt_a2dp_stream *s, struct net_buf *buf, uint16_t seq, uint32_t ts)
{
	struct packet p = {.seq = seq, .timestamp = ts};

	if (buf->len != PACKET_BYTES + 1 || buf->data[0] != FRAMES_PER_PACKET) {
		atomic_inc(&dropped);
		return;
	}
	memcpy(p.frames, buf->data + 1, PACKET_BYTES);
	if (k_msgq_put(&queue, &p, K_NO_WAIT)) {
		atomic_inc(&dropped);
	}
}

struct bt_a2dp_cb callbacks = {.config_req = configure};
struct bt_a2dp_stream_ops stream_ops = {.recv = receive};

int run(const bt_addr_t *peer)
{
	struct packet p;
	uint16_t next_seq = 0;
	uint32_t next_ts = 0, gaps = 0, errors = 0, frames = 0, packets = 0;
	int16_t pcm[2 * FRAME_SAMPLES] __aligned(4);
	int err;

	source = peer;
	err = sbc_setup_decoder(&decoder);
	if (!err) {
		err = bt_br_set_connectable(true, accept_peer);
	}
	if (err) {
		return err;
	}
	printk("Listening for A2DP source\n");
	for (;;) {
		k_msgq_get(&queue, &p, K_FOREVER);
		if (p.seq == 0 && p.timestamp == 0) {
			struct bt_conn *conn = bt_conn_lookup_addr_br(peer);

			if (conn) {
				report_tx_power(conn);
				bt_conn_unref(conn);
			}
			sbc_setup_decoder(&decoder);
			printk("SBC stream started\n");
		} else if (p.seq != next_seq || p.timestamp != next_ts) {
			gaps++;
		}
		next_seq = p.seq + 1;
		next_ts = p.timestamp + PACKET_SAMPLES;
		const void *data = p.frames;
		uint32_t len = sizeof(p.frames);

		for (int i = 0; i < FRAMES_PER_PACKET; i++) {
			uint32_t bytes = sizeof(pcm);
			uint32_t before = len;

			if (sbc_decode(&decoder, &data, &len, pcm, &bytes) ||
			    bytes != sizeof(pcm) || before - len != FRAME_BYTES) {
				errors++;
				break;
			}
			frames++;
		}
		if (packets++ % 250 == 0) {
			printk("RX seq=%u ts=%u frames=%u gaps=%u dropped=%ld decode_errors=%u\n",
			       p.seq, p.timestamp, frames, gaps, (long)atomic_get(&dropped), errors);
		}
	}
	CODE_UNREACHABLE;
}
