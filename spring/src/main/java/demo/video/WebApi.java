package demo.video;

import java.io.IOException;
import java.nio.channels.AsynchronousFileChannel;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import java.util.regex.Pattern;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.core.io.buffer.DataBuffer;
import org.springframework.core.io.buffer.DefaultDataBufferFactory;
import org.springframework.core.io.buffer.DataBufferLimitException;
import org.springframework.core.io.buffer.DataBufferUtils;
import org.springframework.http.MediaType;
import org.springframework.http.HttpMethod;
import org.springframework.web.reactive.function.BodyInserters;
import org.springframework.web.server.WebFilter;
import org.springframework.web.reactive.function.server.*;
import reactor.core.publisher.Mono;
import reactor.core.scheduler.Schedulers;

import static demo.video.FilesAndProcesses.*;
import static org.springframework.web.reactive.function.server.RequestPredicates.*;

@Configuration
@Profile("web")
class WebApi {
    private static final Pattern OUTPUT = Pattern.compile("/output/([a-f0-9]{32})/(video\\.mp4|slide-[1-3]\\.png|captions\\.srt|render\\.sh|voiceover\\.wav|storyboard\\.json|telemetry\\.jsonl)");
    private static final Pattern RANGE = Pattern.compile("bytes=([0-9]{0,15})-([0-9]{0,15})");
    private static final Map<String, String> SAMPLES = Map.of(
        "/sample.json", "coffee-grinder.json", "/samples/coffee-grinder.json", "coffee-grinder.json",
        "/samples/kiteboard.json", "kiteboard.json", "/samples/padel-racket.json", "padel-racket.json");

    @Bean
    RouterFunction<ServerResponse> publicRoutes(LocalPipeline pipeline) {
        return RouterFunctions.route()
            .GET("/", request -> file(request, ROOT.resolve("web/demo.html"), MediaType.TEXT_HTML, false))
            .GET("/health", request -> json(200, Map.of("status", "ok")))
            .route(GET("/sample.json").or(GET("/samples/{file}")), request -> {
                String fixture = SAMPLES.get(request.path());
                return fixture == null ? error(404, "Not found.") : file(request, ROOT.resolve("fixtures").resolve(fixture), MediaType.APPLICATION_JSON, false);
            })
            .POST("/api/v1/videos/generate", request -> generate(pipeline, request))
            .route(path("/api/v1/videos/generate"), request -> ServerResponse.status(405).header("Allow", "POST")
                .contentType(MediaType.APPLICATION_JSON).bodyValue(Map.of("error", "Use POST for generation.")))
            .route(GET("/output/{job}/{name}").or(HEAD("/output/{job}/{name}")), WebApi::output)
            .route(all(), request -> error(404, "Not found."))
            .build();
    }

    @Bean
    WebFilter noSniff() {
        return (exchange, chain) -> {
            exchange.getResponse().getHeaders().set("X-Content-Type-Options", "nosniff");
            return chain.filter(exchange);
        };
    }

    private static Mono<ServerResponse> generate(LocalPipeline pipeline, ServerRequest request) {
        String content = request.headers().firstHeader("Content-Type");
        if (content == null || !content.split(";", 2)[0].strip().equalsIgnoreCase("application/json")) {
            return error(415, "Send application/json.");
        }
        return DataBufferUtils.join(request.bodyToFlux(DataBuffer.class), MAX_INPUT)
            .map(buffer -> {
                try { return buffer.toString(StandardCharsets.UTF_8); }
                finally { DataBufferUtils.release(buffer); }
            }).defaultIfEmpty("")
            .flatMap(product -> Mono.fromCallable(() -> pipeline.submit(product, Job.create())).subscribeOn(Schedulers.boundedElastic()))
            .flatMap(result -> json(switch (result.path("status").asText()) {
                case "invalid" -> 422;
                case "failed" -> 502;
                default -> 200;
            }, result))
            .onErrorResume(DataBufferLimitException.class, failure -> error(413, "Product JSON exceeds 16 KiB."))
            .onErrorResume(Exception.class, failure -> error(500, "Could not process the request."));
    }

    private static Mono<ServerResponse> output(ServerRequest request) {
        var match = OUTPUT.matcher(request.path());
        if (!match.matches()) return error(404, "Not found.");
        String name = match.group(2);
        Path path = new Job(match.group(1)).path(name);
        MediaType type = switch (name.substring(name.lastIndexOf('.') + 1)) {
            case "mp4" -> MediaType.valueOf("video/mp4");
            case "png" -> MediaType.IMAGE_PNG;
            case "wav" -> MediaType.valueOf("audio/wav");
            case "json" -> MediaType.APPLICATION_JSON;
            default -> MediaType.TEXT_PLAIN;
        };
        return file(request, path, type, true);
    }

    private static Mono<ServerResponse> file(ServerRequest request, Path path, MediaType type, boolean media) {
        return Mono.defer(() -> {
            try {
                if (!Files.isRegularFile(path) || Files.size(path) == 0) return error(404, "Not found.");
                long size = Files.size(path);
                long start = 0, end = size - 1;
                String range = media ? request.headers().firstHeader("Range") : null;
                if (range != null) {
                    var match = RANGE.matcher(range);
                    if (!match.matches() || match.group(1).isEmpty()
                        && (match.group(2).isEmpty() || Long.parseLong(match.group(2)) == 0)) {
                        return invalidRange(size, "Invalid byte range.");
                    }
                    if (match.group(1).isEmpty()) {
                        start = Math.max(0, size - Long.parseLong(match.group(2)));
                    } else {
                        start = Long.parseLong(match.group(1));
                        if (!match.group(2).isEmpty()) end = Math.min(end, Long.parseLong(match.group(2)));
                    }
                    if (start > end) return invalidRange(size, "Byte range is outside the media file.");
                }
                long length = end - start + 1;
                var response = ServerResponse.status(range == null ? 200 : 206).contentType(type).contentLength(length);
                if (media) response.header("Accept-Ranges", "bytes");
                if (range != null) response.header("Content-Range", "bytes " + start + "-" + end + "/" + size);
                if (request.method() == HttpMethod.HEAD) return response.build();
                var body = DataBufferUtils.readAsynchronousFileChannel(() -> AsynchronousFileChannel.open(path), start,
                    DefaultDataBufferFactory.sharedInstance, 65_536);
                return response.body(BodyInserters.fromDataBuffers(DataBufferUtils.takeUntilByteCount(body, length)));
            } catch (IOException failure) {
                return error(404, "Not found.");
            }
        }).subscribeOn(Schedulers.boundedElastic());
    }

    private static Mono<ServerResponse> invalidRange(long size, String message) {
        return ServerResponse.status(416).header("Content-Range", "bytes */" + size).contentType(MediaType.APPLICATION_JSON)
            .bodyValue(JSON.writeValueAsString(Map.of("error", message)));
    }

    private static Mono<ServerResponse> json(int status, Object body) {
        // Use the canonical JSON codec for the tree returned by TPF as well as error responses.
        try {
            return ServerResponse.status(status).header("Cache-Control", "no-store").contentType(MediaType.APPLICATION_JSON)
                .bodyValue(JSON.writeValueAsString(body));
        } catch (tools.jackson.core.JacksonException error) {
            return Mono.error(error);
        }
    }

    private static Mono<ServerResponse> error(int status, String message) { return json(status, Map.of("error", message)); }
}
