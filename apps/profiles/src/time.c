/* A fixed time for the Current Time Service, which has no default. */
#include <zephyr/sys/util.h>
#include <zephyr/bluetooth/services/cts.h>
#include <zephyr/init.h>
#include <zephyr/sys/byteorder.h>

static int current_time(struct bt_cts_time_format *time)
{
	*time = (struct bt_cts_time_format){
		.year = sys_cpu_to_le16(2026), .mon = 12, .mday = 30, .hours = 13, .min = 37, .sec = 42, .wday = 3,
	};
	return 0;
}

static int local_time(struct bt_cts_local_time *time)
{
	*time = (struct bt_cts_local_time){ .timezone_offset = -20 };
	return 0;
}

static const struct bt_cts_cb callbacks = {
	.fill_current_cts_time = current_time,
	.fill_current_cts_local_time = local_time,
};

static int time_init(void)
{
	return bt_cts_init(&callbacks);
}

SYS_INIT(time_init, APPLICATION, 50);
