package demo.video;

import tools.jackson.databind.JsonNode;
import java.io.IOException;
import java.nio.file.Files;
import java.util.*;
import javax.imageio.ImageIO;

import static demo.video.FilesAndProcesses.*;

final class OfflineCheck {
    private static final List<String> STAGES = List.of("Ingest And Validate Product", "Fetch Product Images",
        "Prepare Product Artwork", "Generate Short Script", "Validate Short Script", "Synthesize Voiceover", "Compose Vertical Video");
    private static final List<String> TELEMETRY = List.of("IngestAndValidateProductStep", "FetchProductImagesQuery",
        "PrepareProductArtworkCommand", "ValidateShortScriptStep", "SynthesizeVoiceoverCommand", "ComposeVerticalVideoCommand");

    static void verify(Job job, JsonNode result, Map<String, String> settings) throws Exception {
        require(names(result.path("telemetry"), "stage").equals(TELEMETRY)
            && names(result.path("telemetry"), "status").stream().allMatch("completed"::equals), "Expected six successful host stages.");
        JsonNode storyboard = JSON.readTree(job.path("storyboard.json").toFile());
        require("SAVE 24%".equals(storyboard.path("discount").asText())
            && storyboard.path("beats").size() == 3
            && storyboard.path("beats").get(0).path("endMs").asInt() == 3000
            && storyboard.path("beats").get(1).path("endMs").asInt() == 11000
            && storyboard.path("beats").get(2).path("endMs").asInt() == 15000, "Unexpected offline timeline.");
        for (int n = 1; n <= 3; n++) {
            var slide = ImageIO.read(job.path("slide-" + n + ".png").toFile());
            require(slide != null && slide.getWidth() == 1080 && slide.getHeight() == 1920, "Incorrect slide dimensions.");
        }
        if ("rendered".equals(result.path("status").asText())) {
            String probe = executable(settings.getOrDefault("FFPROBE_BIN", "ffprobe"));
            require(probe != null, "Install ffprobe to verify a rendered MP4.");
            run(List.of(probe, "-v", "error", "-show_streams", "-show_format", "-of", "json", "video.mp4"),
                job.dir(), job.path("ffprobe.json"), 10);
            JsonNode metadata = JSON.readTree(job.path("ffprobe.json").toFile());
            var streams = new HashMap<String, JsonNode>();
            metadata.path("streams").forEach(stream -> streams.put(stream.path("codec_type").asText(), stream));
            JsonNode video = streams.get("video"), audio = streams.get("audio");
            require(video != null && audio != null && "h264".equals(video.path("codec_name").asText())
                && "aac".equals(audio.path("codec_name").asText()) && video.path("width").asInt() == 1080
                && video.path("height").asInt() == 1920 && Math.abs(metadata.path("format").path("duration").asDouble() - 15) <= 0.1,
                "Unexpected MP4 codec, dimensions or duration.");
        } else {
            require("storyboard".equals(result.path("status").asText())
                && executable(settings.getOrDefault("FFMPEG_BIN", "ffmpeg")) == null, "FFmpeg is available but rendering fell back.");
            for (String file : List.of("voiceover.wav", "captions.srt", "render.sh")) {
                require(Files.size(job.path(file)) > 0, "Incomplete storyboard.");
            }
        }
        try (var files = Files.list(job.path("replay"))) {
            var replay = files.filter(p -> p.toString().endsWith(".json")).toList();
            require(replay.size() == 1, "Expected exactly one native TPF replay.");
            JsonNode trace = JSON.readTree(replay.getFirst().toFile());
            require("ProductVideo".equals(trace.path("pipeline").asText()) && "completed".equals(trace.path("status").asText())
                && names(trace.path("topology").path("steps"), "step").equals(STAGES), "Unexpected replay topology.");
            var transitions = trace.path("topology").path("transitions");
            require(names(transitions, "from").equals(STAGES.subList(0, 6)) && names(transitions, "to").equals(STAGES.subList(1, 7)),
                "Expected six ordered replay transitions.");
            var events = new HashSet<List<String>>();
            trace.path("events").forEach(event -> events.add(List.of(event.path("step").asText(), event.path("event").asText())));
            for (String step : STAGES) for (String event : List.of("start", "emit", "success")) {
                require(events.contains(List.of(step, event)), "Missing replay " + event + " for " + step + ".");
            }
        }
    }

    private static List<String> names(JsonNode nodes, String key) {
        var values = new ArrayList<String>();
        nodes.forEach(node -> values.add(node.path(key).asText()));
        return values;
    }

    private static void require(boolean expected, String message) throws IOException {
        if (!expected) throw new IOException(message);
    }
}
