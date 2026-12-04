package demo.video;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.net.URI;
import java.net.http.*;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.channels.FileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.security.MessageDigest;
import java.time.Duration;
import java.util.*;

import static demo.video.FilesAndProcesses.*;
import static demo.video.Types.*;

final class Narration {
    static final int RATE = 44_100;
    private static final int WINDOW = 882;
    private static final int MAX_PCM = RATE * 2 * 60;
    private static final int[] DEFAULT_MS = {3000, 8000, 4000};
    private final Map<String, String> options;
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(4)).build();

    Narration(Map<String, String> options) { this.options = options; }

    VoicedProduct synthesize(ScriptedProduct script, Job job, Telemetry event, String key) throws Exception {
        String driver = options.getOrDefault("TTS_DRIVER", "elevenlabs");
        if (!Set.of("wav", "elevenlabs", "ollama").contains(driver)) throw new IllegalArgumentException("Unknown TTS_DRIVER.");
        String ffmpeg = executable(options.getOrDefault("FFMPEG_BIN", "ffmpeg"));
        int[] times = null;
        if (!"wav".equals(driver)) {
            if ("elevenlabs".equals(driver) && key.isEmpty()) event.warning = "Voiceover unavailable. Set an ElevenLabs API key with Text to Speech access.";
            else if (ffmpeg == null) event.warning = "Voiceover unavailable. FFmpeg is required to assemble the narration.";
            else {
                try { times = narrate(script, job, event, driver, key, ffmpeg); }
                catch (IOException | IllegalArgumentException failure) {
                    String detail = failure.getMessage() == null ? failure.getClass().getSimpleName() : failure.getMessage();
                    event.warning = "Voiceover unavailable. " + detail;
                }
            }
        }
        if (times == null) {
            event.adapter = "silent-wav";
            if (event.warning != null) event.warning += " The video uses captions without narration.";
            times = DEFAULT_MS;
            Files.write(job.path("voiceover.wav"), wave(new byte[15 * RATE * 2]));
        }
        int start = 0;
        var beats = new ArrayList<TimedBeat>();
        for (int i = 0; i < times.length; i++) {
            var beat = script.beats().get(i);
            beats.add(new TimedBeat(beat.narration(), beat.caption(), start, start + times[i]));
            start += times[i];
        }
        return new VoicedProduct(script.prepared(), "voiceover.wav", List.copyOf(beats));
    }

    private int[] narrate(ScriptedProduct script, Job job, Telemetry event, String driver, String key, String ffmpeg)
            throws Exception {
        String voice = options.getOrDefault("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM");
        String model = options.getOrDefault("ELEVENLABS_MODEL", "eleven_v4");
        boolean local = "ollama".equals(driver);
        if (!local && !voice.matches("[a-zA-Z0-9_-]+")) throw new IOException("Check the configured ElevenLabs voice ID.");
        var edited = new ByteArrayOutputStream();
        var cacheResults = new HashSet<String>();
        int[] times = new int[script.beats().size()];
        for (int i = 0; i < times.length; i++) {
            Path clip = job.path("beat-" + i + (local ? ".wav" : ".mp3")), pcm = job.path("beat-" + i + ".pcm");
            String text = script.beats().get(i).narration();
            if (local) {
                Files.write(clip, requestOllama(text));
            } else {
                cacheResults.add(cachedClip(voice, model, text, key, clip));
                event.cache = cacheResults.size() == 1 ? cacheResults.iterator().next() : "mixed";
            }
            try {
                run(List.of(ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", clip.toString(),
                    "-vn", "-ac", "1", "-ar", Integer.toString(RATE), "-f", "s16le", pcm.toString()),
                    job.dir(), job.path("voiceover-ffmpeg.log"), 8);
                if (Files.size(pcm) > MAX_PCM) throw new IOException("Unexpected narration clip size.");
                byte[] beat = editBeat(Files.readAllBytes(pcm), i == times.length - 1);
                edited.writeBytes(beat);
                times[i] = beat.length * 500 / RATE;
            } finally { Files.deleteIfExists(pcm); }
        }
        Files.write(job.path("voiceover.wav"), wave(edited.toByteArray()));
        event.adapter = driver;
        return times;
    }

    // One monitor prevents overlapping locks within this host. The file lock protects other processes.
    private synchronized String cachedClip(String voice, String model, String text, String key, Path destination)
            throws Exception {
        Path dir = Files.createDirectories(EDITION.resolve("storage/cache/tts"));
        String hash = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
            .digest((voice + model + text).getBytes(StandardCharsets.UTF_8)));
        Path audio = dir.resolve(hash + ".mp3");
        try (var lockFile = FileChannel.open(dir.resolve(hash + ".lock"), StandardOpenOption.CREATE, StandardOpenOption.WRITE);
             var lock = lockFile.lock()) {
            boolean hit = Files.isRegularFile(audio) && Files.size(audio) > 0;
            if (!hit) {
                byte[] data = request(voice, model, text, key);
                Path partial = Files.createTempFile(dir, hash, ".partial");
                try {
                    Files.write(partial, data);
                    Files.move(partial, audio, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                } finally { Files.deleteIfExists(partial); }
            }
            Files.copy(audio, destination, StandardCopyOption.REPLACE_EXISTING);
            return hit ? "hit" : "miss";
        }
    }

    private byte[] requestOllama(String text) throws IOException, InterruptedException {
        String base = options.getOrDefault("OLLAMA_TTS_BASE_URL",
            options.getOrDefault("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).replaceFirst("/+$", "");
        var payload = Map.of("model", options.getOrDefault("OLLAMA_TTS_MODEL", "phonon"),
            "voice", options.getOrDefault("OLLAMA_TTS_VOICE", "Freya"), "input", text, "response_format", "wav");
        var request = HttpRequest.newBuilder(URI.create(base + "/v1/audio/speech")).timeout(Duration.ofSeconds(15))
            .header("Content-Type", "application/json").header("Accept", "audio/wav")
            .POST(HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(payload))).build();
        var response = http.send(request, HttpResponse.BodyHandlers.ofInputStream());
        try (var body = response.body()) {
            if (response.statusCode() != 200) throw new IOException("Ollama speech returned HTTP " + response.statusCode() + ".");
            byte[] data = body.readNBytes(4_194_305);
            if (data.length <= 44 || data.length > 4_194_304
                || !"RIFF".equals(new String(data, 0, 4, StandardCharsets.US_ASCII))
                || !"WAVE".equals(new String(data, 8, 4, StandardCharsets.US_ASCII))) {
                throw new IOException("Ollama returned invalid WAV audio.");
            }
            return data;
        }
    }

    private byte[] request(String voice, String model, String text, String key) throws IOException, InterruptedException {
        URI endpoint = URI.create("https://api.elevenlabs.io/v1/text-to-speech/" + voice + "?output_format=mp3_44100_128");
        var request = HttpRequest.newBuilder(endpoint).timeout(Duration.ofSeconds(18))
            .header("Content-Type", "application/json").header("Accept", "audio/mpeg").header("xi-api-key", key)
            .POST(HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(Map.of("text", text, "model_id", model)))).build();
        var response = http.send(request, HttpResponse.BodyHandlers.ofInputStream());
        try (var body = response.body()) {
            if (response.statusCode() != 200) throw new IOException(switch (response.statusCode()) {
                case 401, 403 -> "Check the ElevenLabs API key and its Text to Speech permission.";
                case 404 -> "Check the configured ElevenLabs voice ID and model.";
                case 429 -> "Check remaining ElevenLabs credits and provider rate limits.";
                default -> "ElevenLabs returned HTTP " + response.statusCode() + ".";
            });
            byte[] data = body.readNBytes(5_000_001);
            if (data.length < 3 || data.length > 5_000_000
                || !((data[0] == 'I' && data[1] == 'D' && data[2] == '3')
                || ((data[0] & 0xFF) == 0xFF && (data[1] & 0xE0) == 0xE0))) {
                throw new IOException("ElevenLabs returned invalid audio.");
            }
            return data;
        }
    }

    static byte[] editBeat(byte[] bytes, boolean last) throws IOException {
        int size = bytes.length;
        if (size == 0 || size % 2 != 0 || size > MAX_PCM) throw new IOException("Unexpected narration clip size.");
        int first = 0;
        while (first < size && quiet(bytes, first, Math.min(WINDOW, size - first))) first += WINDOW;
        if (first >= size) throw new IOException("ElevenLabs returned a silent narration clip.");
        int end = size;
        while (end - first > WINDOW && quiet(bytes, end - WINDOW, WINDOW)) end -= WINDOW;
        int start = Math.max(0, first - 4 * WINDOW);
        end = Math.min(size, end + 7 * WINDOW);
        int paced = end - start + (last ? 26 : 9) * WINDOW;
        int unit = 10 * WINDOW;
        byte[] result = new byte[((paced + unit - 1) / unit) * unit];
        System.arraycopy(bytes, start, result, 0, end - start);
        return result;
    }

    private static boolean quiet(byte[] pcm, int offset, int length) {
        long power = 0;
        for (int i = offset; i < offset + length; i += 2) {
            int sample = (short) ((pcm[i] & 255) | (pcm[i + 1] << 8));
            power += (long) sample * sample;
        }
        return power < 22500L * (length / 2);
    }

    static byte[] wave(byte[] pcm) {
        return ByteBuffer.allocate(44 + pcm.length).order(ByteOrder.LITTLE_ENDIAN)
            .put(new byte[]{'R','I','F','F'}).putInt(36 + pcm.length)
            .put(new byte[]{'W','A','V','E','f','m','t',' '}).putInt(16).putShort((short) 1).putShort((short) 1)
            .putInt(RATE).putInt(RATE * 2).putShort((short) 2).putShort((short) 16)
            .put(new byte[]{'d','a','t','a'}).putInt(pcm.length).put(pcm).array();
    }
}
