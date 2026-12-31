#include "bench.h"
#include <esp_bt.h>
#include <zephyr/bluetooth/hci.h>
#include <zephyr/sys/byteorder.h>

static int dbm(esp_power_level_t level)
{
	return ((int)level - ESP_PWR_LVL_N0) * 3;
}

int configure_tx_power(void)
{
	const esp_power_level_t target = ESP_PWR_LVL_P9;
	esp_power_level_t low, high;
	esp_err_t err = esp_bredr_tx_power_get(&low, &high);

	if (err == ESP_OK) {
		printk("BR TX default %d..%d dBm\n", dbm(low), dbm(high));
	}
	err = esp_bredr_tx_power_set(target, target);
	if (err == ESP_OK) {
		err = esp_bredr_tx_power_get(&low, &high);
	}
	if (err != ESP_OK) {
		printk("BR TX power setup failed: %d\n", err);
		return -EIO;
	}
	printk("BR TX configured %d..%d dBm\n", dbm(low), dbm(high));
	return (low == target && high == target) ? 0 : -EIO;
}

void report_tx_power(struct bt_conn *conn)
{
	struct bt_hci_cp_read_tx_power_level *cp;
	struct net_buf *cmd, *rsp;
	uint16_t handle;

	if (bt_hci_get_conn_handle(conn, &handle)) {
		return;
	}
	cmd = bt_hci_cmd_alloc(K_NO_WAIT);
	if (!cmd) {
		return;
	}
	cp = net_buf_add(cmd, sizeof(*cp));
	cp->handle = sys_cpu_to_le16(handle);
	cp->type = BT_TX_POWER_LEVEL_CURRENT;
	if (!bt_hci_cmd_send_sync(BT_HCI_OP_READ_TX_POWER_LEVEL, cmd, &rsp)) {
		const struct bt_hci_rp_read_tx_power_level *rp = (const void *)rsp->data;

		if (rsp->len >= sizeof(*rp) && !rp->status) {
			printk("BR TX link %d dBm\n", rp->tx_power_level);
		}
		net_buf_unref(rsp);
	}
}
