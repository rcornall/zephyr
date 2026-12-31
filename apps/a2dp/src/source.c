#include "bench.h"

extern const uint8_t track[TRACK_SIZE];
BT_A2DP_SBC_SOURCE_EP(endpoint, A2DP_SBC_SAMP_FREQ_32000, A2DP_SBC_CH_MODE_JOINT,
		      A2DP_SBC_BLK_LEN_16, A2DP_SBC_SUBBAND_8, A2DP_SBC_ALLOC_MTHD_LOUDNESS,
		      2, 35, false);
BT_A2DP_SBC_EP_CFG(config, A2DP_SBC_SAMP_FREQ_32000, A2DP_SBC_CH_MODE_JOINT,
		   A2DP_SBC_BLK_LEN_16, A2DP_SBC_SUBBAND_8, A2DP_SBC_ALLOC_MTHD_LOUDNESS,
		   2, 35);

NET_BUF_POOL_DEFINE(tx_pool, 6, BT_L2CAP_BUF_SIZE(192), CONFIG_BT_CONN_TX_USER_DATA_SIZE, NULL);
NET_BUF_POOL_DEFINE(sdp_pool, 2, BT_L2CAP_BUF_SIZE(700), CONFIG_BT_CONN_TX_USER_DATA_SIZE, NULL);
static K_TIMER_DEFINE(pace, NULL, NULL);
static K_SEM_DEFINE(ready, 0, 1);
static atomic_t streaming;
static struct bt_a2dp_codec_ie caps;
static struct bt_a2dp_ep sink = {.codec_cap = &caps};
static struct bt_avdtp_sep_info seps[4];

struct bt_a2dp_ep *local_endpoint(void)
{
	return &endpoint;
}

static void stop(void)
{
	atomic_clear(&streaming);
	k_sem_give(&ready);
}

static void check(const char *step, int err)
{
	if (err) {
		printk("%s failed (%d)\n", step, err);
		stop();
	}
}

static void configured(struct bt_a2dp_stream *s)
{
	check("open", bt_a2dp_stream_establish(s));
}

static void established(struct bt_a2dp_stream *s)
{
	if (bt_a2dp_get_mtu(s) < 12 + 1 + PACKET_BYTES) {
		check("media MTU", -EMSGSIZE);
		return;
	}
	check("start", bt_a2dp_stream_start(s));
}

static void started(struct bt_a2dp_stream *s)
{
	atomic_set(&streaming, 1);
	k_sem_give(&ready);
}

static void released(struct bt_a2dp_stream *s)
{
	stop();
}

struct bt_a2dp_stream_ops stream_ops = {
	.configured = configured,
	.established = established,
	.started = started,
	.released = released,
	.suspended = released,
};

static uint8_t discover_ep(struct bt_a2dp *session, struct bt_a2dp_ep_info *info,
			   struct bt_a2dp_ep **out)
{
	if (info) {
		if (!caps.len && info->codec_type == BT_A2DP_SBC &&
		    info->sep_info->tsep == BT_AVDTP_SINK) {
			*out = &sink;
		}
		return BT_A2DP_DISCOVER_EP_CONTINUE;
	}
	if (caps.len != BT_A2DP_SBC_IE_LENGTH) {
		check("SBC discovery", -ENOENT);
	} else {
		check("configure", bt_a2dp_stream_config(session, &stream, &endpoint, &sink, &config));
	}
	return BT_A2DP_DISCOVER_EP_STOP;
}

static struct bt_a2dp_discover_param discovery = {
	.cb = discover_ep,
	.seps_info = seps,
	.sep_count = ARRAY_SIZE(seps),
	.avdtp_version = AVDTP_VERSION,
};

static void connected(struct bt_a2dp *session, int err)
{
	caps.len = 0;
	check("AVDTP", err ? err : bt_a2dp_discover(session, &discovery));
}

static void disconnected(struct bt_a2dp *session)
{
	stop();
}

struct bt_a2dp_cb callbacks = {.connected = connected, .disconnected = disconnected};

static uint8_t service(struct bt_conn *conn, struct bt_sdp_client_result *result,
		       const struct bt_sdp_discover_params *params)
{
	uint16_t psm;

	if (!result || !result->resp_buf ||
	    bt_sdp_get_proto_param(result->resp_buf, BT_SDP_PROTO_L2CAP, &psm) ||
	    psm != BT_UUID_AVDTP_VAL || !bt_a2dp_connect(conn)) {
		check("audio sink", -ENOTCONN);
	}
	return BT_SDP_DISCOVER_UUID_STOP;
}

static struct bt_sdp_discover_params sdp = {
	.type = BT_SDP_DISCOVER_SERVICE_SEARCH_ATTR,
	.func = service,
	.pool = &sdp_pool,
	.uuid = BT_UUID_DECLARE_16(BT_SDP_AUDIO_SINK_SVCLASS),
};

static void acl_connected(struct bt_conn *conn, uint8_t err)
{
	check("connect or SDP", err ? err : bt_sdp_discover(conn, &sdp));
}

static void acl_disconnected(struct bt_conn *conn, uint8_t reason)
{
	printk("Disconnected 0x%02x\n", reason);
	stop();
}

BT_CONN_CB_DEFINE(acl_callbacks) = {
	.connected = acl_connected,
	.disconnected = acl_disconnected,
};

static void play(void)
{
	const k_timeout_t interval = K_USEC(1000000 * PACKET_SAMPLES / SAMPLE_RATE);
	size_t pos = 0;
	uint32_t ts = 0, packets = 0;
	uint16_t seq = 0;
	unsigned int stalls = 0;

	printk("Streaming %u SBC frames, %u Hz joint stereo\n", TRACK_SIZE / FRAME_BYTES, SAMPLE_RATE);
	k_timer_start(&pace, interval, interval);
	while (atomic_get(&streaming)) {
		k_timer_status_sync(&pace);
		if (!atomic_get(&streaming)) {
			break;
		}
		struct net_buf *buf = bt_a2dp_stream_create_pdu(&tx_pool, K_NO_WAIT);

		if (!buf) {
			if (++stalls == 100) {
				printk("Media stalled\n");
				break;
			}
			continue;
		}
		stalls = 0;
		net_buf_add_u8(buf, FRAMES_PER_PACKET);
		size_t next = copy_packet(net_buf_add(buf, PACKET_BYTES), track, TRACK_SIZE, pos);
		int err = bt_a2dp_stream_send(&stream, buf, seq, ts);

		if (err < 0) {
			net_buf_unref(buf);
			printk("Send failed (%d)\n", err);
			break;
		}
		if (next < pos) {
			printk("Loop seq=%u ts=%u\n", seq, ts);
		}
		if (packets++ % 250 == 0) {
			printk("TX seq=%u ts=%u frame=%u\n", seq, ts, (unsigned int)(pos / FRAME_BYTES));
		}
		pos = next;
		seq++;
		ts += PACKET_SAMPLES;
	}
	k_timer_stop(&pace);
}

int run(const bt_addr_t *peer)
{
	for (;;) {
		k_sem_reset(&ready);
		atomic_clear(&streaming);
		struct bt_conn *conn = bt_conn_create_br(peer, BT_BR_CONN_PARAM(false));

		if (conn) {
			if (!k_sem_take(&ready, K_SECONDS(25)) && atomic_get(&streaming)) {
				report_tx_power(conn);
				play();
			}
			bt_conn_disconnect(conn, BT_HCI_ERR_REMOTE_USER_TERM_CONN);
			bt_conn_unref(conn);
		}
		k_sleep(K_SECONDS(2));
	}
	CODE_UNREACHABLE;
}
