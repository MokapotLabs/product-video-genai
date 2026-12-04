// Trim and pace 16-bit mono narration so each beat lands on whole video frames.
export const SAMPLE_RATE = 44100;
export const BYTES_PER_MILLISECOND = 88.2;
const WINDOW_BYTES = 882; // 10 ms of 16-bit mono audio.
const QUIET_POWER = 22500; // RMS approximately -47 dBFS.

function quiet(pcm: Buffer, offset: number, length: number): boolean {
  let power = 0;
  for (let i = offset; i + 1 < offset + length; i += 2) {
    const sample = pcm.readInt16LE(i);
    power += sample * sample;
  }
  return power < QUIET_POWER * Math.floor(length / 2);
}

export function editBeat(pcm: Buffer, last: boolean): Buffer {
  const size = pcm.length;
  if (size === 0 || size % 2 !== 0 || size > 60 * SAMPLE_RATE * 2) {
    throw new Error('Unexpected narration clip size.');
  }
  let firstSpeech = 0;
  while (firstSpeech < size && quiet(pcm, firstSpeech, Math.min(WINDOW_BYTES, size - firstSpeech))) {
    firstSpeech += WINDOW_BYTES;
  }
  if (firstSpeech >= size) {
    throw new Error('ElevenLabs returned a silent narration clip.');
  }
  let speechEnd = size;
  while (speechEnd - firstSpeech > WINDOW_BYTES && quiet(pcm, speechEnd - WINDOW_BYTES, WINDOW_BYTES)) {
    speechEnd -= WINDOW_BYTES;
  }

  // Keep a little room around breaths and word endings.
  const start = Math.max(0, firstSpeech - 4 * WINDOW_BYTES);
  const end = Math.min(size, speechEnd + 7 * WINDOW_BYTES);
  const speech = pcm.subarray(start, end);
  const withPause = speech.length + (last ? 26 : 9) * WINDOW_BYTES;
  const beatUnit = 10 * WINDOW_BYTES; // 100 ms is exactly three frames at 30 fps.
  const paddedSize = Math.ceil(withPause / beatUnit) * beatUnit;
  return Buffer.concat([speech, Buffer.alloc(paddedSize - speech.length)]);
}

export function wave(pcm: Buffer): Buffer {
  const header = Buffer.alloc(44);
  header.write('RIFF', 0, 'latin1');
  header.writeUInt32LE(pcm.length + 36, 4);
  header.write('WAVEfmt ', 8, 'latin1');
  header.writeUInt32LE(16, 16);
  header.writeUInt16LE(1, 20);
  header.writeUInt16LE(1, 22);
  header.writeUInt32LE(SAMPLE_RATE, 24);
  header.writeUInt32LE(SAMPLE_RATE * 2, 28);
  header.writeUInt16LE(2, 32);
  header.writeUInt16LE(16, 34);
  header.write('data', 36, 'latin1');
  header.writeUInt32LE(pcm.length, 40);
  return Buffer.concat([header, pcm]);
}
