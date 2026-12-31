/* The `keys` shell command prints the keys of all bonds in the form that btchan takes. */
#include <zephyr/bluetooth/bluetooth.h>
#include <zephyr/bluetooth/conn.h>
#include <zephyr/shell/shell.h>
#include <zephyr/sys/byteorder.h>
#include <zephyr/sys/util.h>

#include "host/keys.h"

#if defined(CONFIG_BT_CLASSIC)
#include <zephyr/bluetooth/classic/classic.h>

static void link_key(const struct bt_br_bond_info *info, void *data)
{
	const struct bt_keys_link_key *key = bt_keys_find_link_key(&info->addr);
	const struct shell *sh = data;
	char hex[2 * sizeof(key->val) + 1];
	char peer[BT_ADDR_STR_LEN];
	struct bt_br_oob local;

	if (!key || bt_br_oob_get_local(&local)) {
		return;
	}
	bin2hex(key->val, sizeof(key->val), hex, sizeof(hex));
	bt_addr_to_str(&info->addr, peer, sizeof(peer));
	shell_print(sh, "Link key %s:%s:%s", hex, bt_addr_str(&local.addr), peer);
}
#endif

#if defined(CONFIG_BT_SMP)
static void le_key(const struct shell *sh, const char *name, const uint8_t *val)
{
	uint8_t key[16];
	char hex[2 * sizeof(key) + 1];

	sys_memcpy_swap(key, val, sizeof(key));
	bin2hex(key, sizeof(key), hex, sizeof(hex));
	shell_print(sh, "%s %s", name, hex);
}

static void le_keys(struct bt_keys *keys, void *data)
{
	const struct shell *sh = data;

	if (keys->keys & (BT_KEYS_LTK_P256 | BT_KEYS_LTK)) {
		le_key(sh, "LTK", keys->ltk.val);
	}
#if !defined(CONFIG_BT_SMP_SC_PAIR_ONLY)
	if (keys->keys & BT_KEYS_PERIPH_LTK) {
		le_key(sh, "LTK", keys->periph_ltk.val);
	}
#endif
	if (keys->keys & BT_KEYS_IRK) {
		le_key(sh, "IRK", keys->irk.val);
	}
}
#endif

static int cmd_keys(const struct shell *sh, size_t argc, char **argv)
{
#if defined(CONFIG_BT_CLASSIC)
	bt_br_foreach_bond(link_key, (void *)sh);
#endif
#if defined(CONFIG_BT_SMP)
	bt_keys_foreach_type(BT_KEYS_ALL, le_keys, (void *)sh);
#endif
	shell_print(sh, "Keys done");
	return 0;
}

SHELL_CMD_REGISTER(keys, NULL, "Print the keys of all bonds", cmd_keys);
