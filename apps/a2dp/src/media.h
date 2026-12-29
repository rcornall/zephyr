#pragma once

#include <stddef.h>
#include <stdint.h>
#include <string.h>

#define FRAME_BYTES 45
#define FRAME_SAMPLES 128
#define FRAMES_PER_PACKET 3
#define PACKET_BYTES (FRAME_BYTES * FRAMES_PER_PACKET)
#define PACKET_SAMPLES (FRAME_SAMPLES * FRAMES_PER_PACKET)
#define SAMPLE_RATE 32000

static inline size_t copy_packet(uint8_t *out, const uint8_t *audio, size_t size, size_t pos)
{
	size_t tail = size - pos;

	if (tail > PACKET_BYTES) {
		memcpy(out, audio + pos, PACKET_BYTES);
		return pos + PACKET_BYTES;
	}
	memcpy(out, audio + pos, tail);
	memcpy(out + tail, audio, PACKET_BYTES - tail);
	return PACKET_BYTES - tail;
}
