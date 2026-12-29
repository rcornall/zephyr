#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <oi_codec_sbc.h>
#include "../src/media.h"

int main(int argc, char **argv)
{
	assert(argc == 2);
	FILE *f = fopen(argv[1], "rb");
	assert(f);
	fseek(f, 0, SEEK_END);
	long size = ftell(f);
	assert(size >= PACKET_BYTES && size % FRAME_BYTES == 0);
	rewind(f);
	uint8_t *audio = malloc(size);
	assert(audio && fread(audio, 1, size, f) == (size_t)size);
	fclose(f);

	OI_CODEC_SBC_DECODER_CONTEXT decoder;
	OI_CODEC_SBC_CODEC_DATA_STEREO workspace;
	assert(OI_CODEC_SBC_DecoderReset(&decoder, workspace.data, sizeof(workspace), 2, 2, 0) == 0);

	size_t pos = 0;
	size_t frames = 0;
	unsigned int loops = 0;
	while (loops < 3) {
		uint8_t packet[PACKET_BYTES];
		size_t next = copy_packet(packet, audio, size, pos);
		const uint8_t *data = packet;
		uint32_t bytes = sizeof(packet);
		for (int i = 0; i < FRAMES_PER_PACKET; i++) {
			int16_t pcm[2 * FRAME_SAMPLES];
			uint32_t out = sizeof(pcm);

			assert(!memcmp(data, audio + frames * FRAME_BYTES % size, FRAME_BYTES));
			assert(OI_CODEC_SBC_DecodeFrame(&decoder, &data, &bytes, pcm, &out) == 0);
			assert(out == sizeof(pcm));
			frames++;
		}
		assert(bytes == 0);
		loops += next < pos;
		pos = next;
	}
	printf("%zu SBC frames decoded in %zu packets, %u loops\n", frames,
	       frames / FRAMES_PER_PACKET, loops);
	free(audio);
}
