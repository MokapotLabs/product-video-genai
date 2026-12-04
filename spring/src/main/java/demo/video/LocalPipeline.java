package demo.video;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.ObjectNode;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.net.*;
import java.net.http.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

import static demo.video.FilesAndProcesses.*;
import static demo.video.Types.*;

final class LocalPipeline implements AutoCloseable {
    private static final Set<String> MEDIA_SETTINGS = Set.of("TTS_DRIVER", "ELEVENLABS_VOICE_ID", "ELEVENLABS_MODEL",
    "OLLAMA_BASE_URL", "OLLAMA_TTS_BASE_URL", "OLLAMA_TTS_MODEL", "OLLAMA_TTS_VOICE",
        "IMAGE_HOST_ALLOWLIST", "FFMPEG_BIN", "FFPROBE_BIN", "FONT_PATH", "DISPLAY_FONT_PATH");
    private static final HttpClient HTTP = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(2)).build();
    private final Map<String, String> settings;
    private final List<Process> children = new ArrayList<>();
    private HttpServer mock;
    private String engine;

    LocalPipeline(Map<String, String> settings) { this.settings = settings; }

    void start(Path directory) throws Exception {
        Files.createDirectories(directory);
        String tpf = executable(settings.getOrDefault("TPF_BIN", "tpf"));
        if (tpf == null) throw new IOException("Put a TPL-capable tpf CLI on PATH or set TPF_BIN to its executable.");
        Path jar = ProductVideo.jar();
        var ports = new LinkedHashSet<Integer>();
        while (ports.size() < 3) {
            try (var socket = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) { ports.add(socket.getLocalPort()); }
        }
        var uri = ports.stream().map(p -> "http://127.0.0.1:" + p).toList();
        var addresses = List.copyOf(ports);
        byte[] random = new byte[32];
        new SecureRandom().nextBytes(random);
        String secret = HexFormat.of().formatHex(random);
        startHost(jar, secret, addresses.get(0), "function", directory);
        startHost(jar, secret, addresses.get(1), "connector", directory);
        await(uri.get(0) + "/tpf/health", "OK", false);
        await(uri.get(1) + "/tpf/health", "OK", false);
        var llm = resolveLlm();
        Path runtime = runtimeSource(directory, llm);
        var command = new ArrayList<>(List.of(tpf, "dev", "-p", runtime.toString(), "--function-host", uri.get(0),
            "--connector-host", uri.get(1), "--data-dir", directory.resolve("dev-state").toString(),
            "--replay-dir", directory.resolve("replay").toString(), "--port", addresses.get(2).toString(), "--max-retries", "0"));
        if (!llm.key().isEmpty()) command.addAll(List.of("--connector-secret", "llm-api-key=" + llm.key()));
        String voiceKey = settings.getOrDefault("ELEVENLABS_API_KEY", "");
        if ("elevenlabs".equals(settings.getOrDefault("TTS_DRIVER", "elevenlabs")) && !voiceKey.isEmpty()) {
            command.addAll(List.of("--connector-secret", "elevenlabs-api-key=" + voiceKey));
        }
        children.add(FilesAndProcesses.start(command, directory, directory.resolve("engine.log"), Map.of("TPF_DEV_SECRET", secret)));
        engine = uri.get(2);
        await(engine + "/health", "UP", true);
    }

    private void startHost(Path jar, String secret, int port, String role, Path directory) throws IOException {
        var env = new HashMap<>(Map.of("TPF_FUNCTION_HOST_SECRET", secret));
        if ("connector".equals(role)) settings.forEach((key, value) -> {
            if (MEDIA_SETTINGS.contains(key)) env.put(key, value);
        });
        String java = Path.of(System.getProperty("java.home"), "bin", "java").toString();
        children.add(FilesAndProcesses.start(List.of(java, "-Djava.awt.headless=true", "-jar", jar.toString(),
            "host", role, Integer.toString(port)), EDITION, directory.resolve("spring-" + role + "-host.log"), env));
    }

    private void await(String url, String state, boolean replay) throws InterruptedException, IOException {
        long deadline = System.nanoTime() + Duration.ofSeconds(25).toNanos();
        while (System.nanoTime() < deadline) {
            if (children.stream().anyMatch(p -> !p.isAlive())) break;
            try {
                var response = HTTP.send(HttpRequest.newBuilder(URI.create(url)).timeout(Duration.ofSeconds(2)).build(),
                    HttpResponse.BodyHandlers.ofString());
                var health = JSON.readTree(response.body());
                if (state.equals(health.path("status").asText()) && (!replay || health.path("replayEnabled").asBoolean())) return;
            } catch (IOException ignored) {
                // A child may still be binding its socket.
            }
            Thread.sleep(100);
        }
        throw new IOException("A Spring or TPF process did not become ready. See the runtime logs.");
    }

    ObjectNode submit(String productJson, Job job) throws IOException, InterruptedException {
        var result = JSON.createObjectNode().put("jobId", job.id());
        if (productJson.getBytes(StandardCharsets.UTF_8).length > MAX_INPUT) {
            result.put("status", "invalid").put("error", "Product JSON exceeds 16 KiB.").putArray("telemetry");
            return result;
        }
        JsonNode execution = null;
        try {
            var envelope = Map.of("tenantId", "default", "executionKey", job.id(), "payload", new VideoRequest(job.id(), productJson));
            var request = HttpRequest.newBuilder(URI.create(engine + "/runs")).timeout(Duration.ofSeconds(240))
                .header("Content-Type", "application/json").POST(HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(envelope))).build();
            var response = HTTP.send(request, HttpResponse.BodyHandlers.ofString());
            if (response.statusCode() == 200) execution = JSON.readTree(response.body());
        } catch (IOException ignored) {
            // The last telemetry row is more useful than the transport failure to the API caller.
        }
        var telemetry = job.telemetry();
        result.set("telemetry", JSON.valueToTree(telemetry));
        JsonNode value = execution == null ? null : execution.get("result");
        if (value == null || !value.isObject() || !"SUCCEEDED".equals(execution.path("status").asText())) {
            boolean invalid = !telemetry.isEmpty() && "INVALID_PRODUCT".equals(telemetry.getFirst().path("errorCode").asText());
            String message = "Video generation failed before Spring stage telemetry was recorded. See the engine log.";
            if (invalid) {
                message = telemetry.getFirst().path("warning").asText();
            } else if (!telemetry.isEmpty()) {
                JsonNode last = telemetry.getLast();
                message = "failed".equals(last.path("status").asText())
                    ? "Video generation failed in " + last.path("stage").asText() + "."
                    : "Video generation stopped after " + last.path("stage").asText() + ". See the engine log.";
            }
            return result.put("status", invalid ? "invalid" : "failed").put("error", message);
        }
        String prefix = "/output/" + job.id() + "/";
        String video = value.path("video").asText();
        var warnings = new LinkedHashSet<String>();
        warnings.add(value.path("warning").asText(""));
        telemetry.forEach(row -> warnings.add(row.path("warning").asText("")));
        warnings.remove("");
        result.put("status", value.path("status").asText()).put("affiliateUrl", value.path("affiliateUrl").asText())
            .put("videoUrl", video.isEmpty() ? null : prefix + video)
            .put("videoPath", video.isEmpty() ? null : prefix.substring(1) + video)
            .put("warning", warnings.isEmpty() ? null : String.join(" ", warnings))
            .put("storyboardUrl", prefix + "storyboard.json").put("captionsUrl", prefix + "captions.srt")
            .put("renderCommandUrl", prefix + "render.sh").put("audioUrl", prefix + "voiceover.wav")
            .put("telemetryUrl", prefix + "telemetry.jsonl").put("executionId", execution.path("executionId").asText(null));
        result.putArray("slides").add(prefix + "slide-1.png").add(prefix + "slide-2.png").add(prefix + "slide-3.png");
        return result;
    }

    private record Llm(String protocol, String baseUri, String model, String key) {}

    private Llm resolveLlm() throws IOException {
        return switch (settings.getOrDefault("LLM_DRIVER", "ollama").toLowerCase(Locale.ROOT)) {
            case "ollama" -> llm("ollama", "http://127.0.0.1:11434", "gemma4:12b-it-qat", false);
            case "openai" -> llm("openai", "https://api.openai.com/v1", "gpt-4.1-mini", true);
            case "anthropic" -> llm("anthropic", "https://api.anthropic.com/v1", "claude-sonnet-4-5", true);
            case "mock" -> {
                mock = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
                mock.createContext("/v1/chat/completions", exchange -> {
                    try (exchange) {
                        if (!exchange.getRequestMethod().equals("POST") || !exchange.getRequestURI().getPath().equals("/v1/chat/completions")) {
                            exchange.sendResponseHeaders(404, -1);
                            return;
                        }
                        var request = JSON.readTree(exchange.getRequestBody().readNBytes(100_000));
                        // The mock server uses the same connector protocol as OpenAI and sees only the projected product.
                        var messages = request.path("messages");
                        for (var message : messages) {
                            if ("user".equals(message.path("role").asText())) {
                                var product = JSON.readValue(message.path("content").asText(), ProductDetails.class);
                                String content = JSON.writeValueAsString(Map.of("beats", ProductFunctions.mock(product)));
                                byte[] response = JSON.writeValueAsBytes(Map.of("choices", List.of(Map.of("message", Map.of("content", content)))));
                                exchange.getResponseHeaders().set("Content-Type", "application/json");
                                exchange.sendResponseHeaders(200, response.length);
                                exchange.getResponseBody().write(response);
                                return;
                            }
                        }
                        exchange.sendResponseHeaders(400, -1);
                    }
                });
                mock.start();
                yield new Llm("openai", "http://127.0.0.1:" + mock.getAddress().getPort() + "/v1", "product-video-mock", "");
            }
            default -> throw new IOException("Unknown LLM_DRIVER. Use ollama, openai, anthropic or mock.");
        };
    }

    private Llm llm(String protocol, String endpoint, String model, boolean requiresKey) {
        String prefix = protocol.toUpperCase(Locale.ROOT);
        return new Llm(protocol, settings.getOrDefault(prefix + "_BASE_URL", endpoint).replaceFirst("/+$", ""),
            settings.getOrDefault(prefix + "_MODEL", model), requiresKey ? settings.getOrDefault(prefix + "_API_KEY", "") : "");
    }

    private static Path runtimeSource(Path directory, Llm llm) throws IOException {
        String source = Files.readString(ROOT.resolve("pipeline.tpl"));
        for (var field : Map.of("protocol", llm.protocol(), "baseUri", llm.baseUri(), "model", llm.model()).entrySet()) {
            var assignment = Pattern.compile("(?m)^([ \\t]*" + field.getKey() + "[ \\t]*=[ \\t]*).*,$").matcher(source);
            if (!assignment.find()) throw new IOException("Could not set " + field.getKey() + " in runtime pipeline.tpl.");
            source = assignment.replaceFirst(Matcher.quoteReplacement(assignment.group(1) + JSON.writeValueAsString(field.getValue()) + ","));
        }
        return Files.writeString(directory.resolve("pipeline.tpl"), source);
    }

    @Override public synchronized void close() {
        for (var process : children.reversed()) {
            process.destroy();
            try {
                if (!process.waitFor(3, TimeUnit.SECONDS)) process.destroyForcibly();
            } catch (InterruptedException interrupted) {
                process.destroyForcibly();
                Thread.currentThread().interrupt();
            }
        }
        children.clear();
        if (mock != null) {
            mock.stop(0);
            mock = null;
        }
    }
}
