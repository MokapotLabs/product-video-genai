package demo.video;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.*;

import static demo.video.FilesAndProcesses.*;
import static demo.video.Types.*;

final class Composition {
    private final Map<String, String> options;
    private final Artwork artwork;

    Composition(Map<String, String> options, Artwork artwork) {
        this.options = options;
        this.artwork = artwork;
    }

    VideoResult render(VoicedProduct voiced, Job job, Telemetry event) throws Exception {
        var product = voiced.prepared().product();
        String ffmpeg = executable(options.getOrDefault("FFMPEG_BIN", "ffmpeg"));
        var args = new ArrayList<>(List.of(ffmpeg == null ? "ffmpeg" : ffmpeg, "-hide_banner", "-loglevel", "warning",
            "-nostdin", "-y", "-filter_complex_threads", "2"));
        var fontFile = artwork.fontPath("regular");
        var boldFile = artwork.fontPath("bold");
        var font = Artwork.loadFont(fontFile);
        var bold = Artwork.loadFont(boldFile);
        var filters = new ArrayList<String>();
        var story = JSON.createObjectNode();
        story.put("title", product.title()).put("offer", product.price()).put("discount", product.badge())
            .put("affiliateUrl", product.affiliateUrl()).put("audio", voiced.audio());
        var storyboard = story.putArray("beats");
        var srt = new ArrayList<String>();
        for (int i = 0; i < voiced.beats().size(); i++) {
            var beat = voiced.beats().get(i);
            int number = i + 1;
            String shot = "shot-" + number + ".jpg", graphics = "graphics-" + number + ".png";
            args.addAll(List.of("-i", shot, "-i", graphics));
            String caption = "caption-" + number + ".txt";
            job.write(caption, beat.caption());
            int size = Artwork.fit(font, beat.caption(), 32, 800);
            int frames = frameAt(beat.endMs()) - frameAt(beat.startMs());
            String progress = "(0.5-0.5*cos(PI*on/" + Math.max(1, frames - 1) + "))";
            String zoom = (i == 2 ? "1.084-0.064*" : "1.020+0.064*") + progress;
            filters.add("[%d:v]scale=1620:2880,zoompan=z='%s':x='iw/2-iw/zoom/2%s22*%s':y='ih/2-ih/zoom/2':d=%d:s=1080x1920:fps=30,setsar=1,format=yuv420p[shot%d]"
                .formatted(i * 2, zoom, i == 1 ? "-" : "+", progress, frames, i));
            var layer = new StringBuilder("[shot%d][%d:v]overlay=eof_action=repeat:shortest=0,drawtext=fontfile=caption-font.ttf:textfile=%s:expansion=none:fontcolor=0xDED9CB:fontsize=%d:x=96:y=1608"
                .formatted(i, i * 2 + 1, caption, size));
            if (i == 1) for (int j = 0; j < 3; j++) {
                String text = "—  " + product.specs().get(j);
                String file = "benefit-" + j + ".txt";
                job.write(file, text);
                String reveal = String.format(Locale.ROOT, "%.3f", j == 0 ? 0.1 : (beat.endMs() - beat.startMs()) * j / 3000.0);
                layer.append(",drawtext=fontfile=bold-font.ttf:textfile=%s:expansion=none:fontcolor=0xF5EFE1:fontsize=%d:y=%d:x='96+20*max(0,1-(t-%s)/0.28)':alpha='clip((t-%s)/0.28,0,1)'"
                    .formatted(file, Artwork.fit(bold, text, 39, 840), 1360 + 62 * j, reveal, reveal));
            }
            filters.add(layer + ",format=yuv420p[v" + i + "]");
            srt.add(number + "\n" + timestamp(beat.startMs()) + " --> " + timestamp(beat.endMs()) + "\n" + beat.caption());
            storyboard.addObject().put("slide", voiced.prepared().slides().get(i)).put("shot", shot).put("graphics", graphics)
                .put("startMs", beat.startMs()).put("endMs", beat.endMs())
                .put("caption", beat.caption()).put("narration", beat.narration());
        }
        filters.add("[v0][v1][v2]concat=n=3:v=1:a=0[v]");
        Files.copy(fontFile, job.path("caption-font.ttf"), StandardCopyOption.REPLACE_EXISTING);
        Files.copy(boldFile, job.path("bold-font.ttf"), StandardCopyOption.REPLACE_EXISTING);
        args.addAll(List.of("-i", voiced.audio(), "-filter_complex", String.join(";", filters),
            "-map", "[v]", "-map", voiced.beats().size() * 2 + ":a:0", "-c:v", "libx264", "-threads", "2",
            "-preset", "fast", "-crf", "17", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart", "video.mp4"));
        job.write("render.sh", "#!/bin/sh\nset -eu\ncd \"$(dirname \"$0\")\"\n"
            + String.join(" ", args.stream().map(Composition::shellQuote).toList()) + "\n");
        job.write("captions.srt", String.join("\n\n", srt) + "\n");
        job.write("storyboard.json", JSON.writerWithDefaultPrettyPrinter().writeValueAsString(story));
        event.adapter = "storyboard";
        String warning = "FFmpeg is unavailable. The storyboard contains the render command, slides, captions and voiceover.";
        if (ffmpeg != null) {
            String partial = "video.partial.mp4";
            args.set(args.size() - 1, partial);
            try {
                run(args, job.dir(), job.path("ffmpeg.log"), 100);
                Files.move(job.path(partial), job.path("video.mp4"), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                event.adapter = "ffmpeg";
                event.output = "output/" + job.id() + "/video.mp4";
                return new VideoResult(job.id(), "rendered", "video.mp4", product.affiliateUrl(), "");
            } catch (IOException error) {
                Files.deleteIfExists(job.path(partial));
                warning = "FFmpeg could not finish rendering. See ffmpeg.log and the storyboard bundle.";
            }
        }
        event.warning = warning;
        return new VideoResult(job.id(), "storyboard", "", product.affiliateUrl(), warning);
    }

    static String shellQuote(String arg) { return "'" + arg.replace("'", "'\\''") + "'"; }
    private static int frameAt(int ms) { return (ms * 30 + 999) / 1000; }
    private static String timestamp(int ms) {
        return String.format(Locale.ROOT, "%02d:%02d:%02d,%03d", ms / 3600000, ms / 60000 % 60, ms / 1000 % 60, ms % 1000);
    }
}
