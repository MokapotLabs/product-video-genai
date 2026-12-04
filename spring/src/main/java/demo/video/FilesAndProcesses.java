package demo.video;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import tools.jackson.databind.DeserializationFeature;
import java.io.IOException;
import java.lang.management.ManagementFactory;
import java.lang.management.MemoryType;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.*;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;
import org.pipelineframework.spring.host.TpfBusinessRejectionException;

final class FilesAndProcesses {
    static final ObjectMapper JSON = tools.jackson.databind.json.JsonMapper.builder()
        .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS, DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS).build();
    static final Path EDITION = Path.of("").toAbsolutePath();
    static final Path ROOT = EDITION.getParent();
    static final int MAX_INPUT = 16_384;
    private static final Pattern SETTING = Pattern.compile("^([A-Z][A-Z0-9_]*)=(.*)$");
    private static final Set<String> PROCESS_ENV = Set.of("PATH", "HOME", "LANG", "TMPDIR", "TMP", "TEMP",
        "SystemRoot", "SSL_CERT_FILE", "SSL_CERT_DIR", "CURL_CA_BUNDLE");

    private FilesAndProcesses() {}

    static Map<String, String> settings() throws IOException {
        var settings = new HashMap<String, String>();
        Path dotenv = ROOT.resolve(".env");
        if (Files.isRegularFile(dotenv)) {
            for (String line : Files.readAllLines(dotenv)) {
                var match = SETTING.matcher(line.strip());
                if (match.matches()) settings.put(match.group(1), match.group(2).strip());
            }
        }
        settings.putAll(System.getenv());
        return settings;
    }

    static String executable(String name) {
        if (name.isBlank() || "off".equals(name)) return null;
        if (name.contains("/")) return Files.isExecutable(Path.of(name)) ? Path.of(name).toAbsolutePath().toString() : null;
        for (String entry : System.getenv().getOrDefault("PATH", "").split(java.io.File.pathSeparator)) {
            Path file = Path.of(entry).resolve(name);
            if (Files.isRegularFile(file) && Files.isExecutable(file)) return name;
        }
        return null;
    }

    static Process start(List<String> args, Path directory, Path log, Map<String, String> environment) throws IOException {
        Files.createDirectories(log.getParent());
        var builder = new ProcessBuilder(args).directory(directory.toFile()).redirectErrorStream(true)
            .redirectOutput(ProcessBuilder.Redirect.appendTo(log.toFile()));
        builder.environment().keySet().retainAll(PROCESS_ENV);
        builder.environment().putAll(environment);
        var process = builder.start();
        process.getOutputStream().close();
        return process;
    }

    static void run(List<String> args, Path directory, Path log, int seconds) throws IOException, InterruptedException {
        Process process = start(args, directory, log, Map.of());
        try {
            if (!process.waitFor(seconds, TimeUnit.SECONDS)) throw new IOException("Media command timed out.");
            if (process.exitValue() != 0) throw new IOException("Media command failed.");
        } finally {
            if (process.isAlive()) process.destroyForcibly();
        }
    }

    record Job(String id) {
        Job {
            if (id == null || !id.matches("[a-f0-9]{32}")) throw new IllegalArgumentException("Invalid job ID.");
        }

        static Job create() { return new Job(UUID.randomUUID().toString().replace("-", "")); }

        Path dir() { return EDITION.resolve("output").resolve(id); }
        Path path(String name) {
            if (!name.matches("[a-zA-Z0-9_.-]+") || name.equals(".") || name.equals("..")) {
                throw new IllegalArgumentException("Invalid job artefact.");
            }
            return dir().resolve(name);
        }
        Path initialise() throws IOException { return Files.createDirectories(dir()); }

        void write(String name, String content) throws IOException {
            initialise();
            Files.writeString(path(name), content);
        }

        List<JsonNode> telemetry() throws IOException {
            Path file = path("telemetry.jsonl");
            if (!Files.isRegularFile(file)) return List.of();
            var events = new ArrayList<JsonNode>();
            for (String line : Files.readAllLines(file)) {
                if (!line.isBlank()) events.add(JSON.readTree(line));
            }
            return events;
        }
    }

    @FunctionalInterface
    interface Work<T> { T run(Telemetry event) throws Exception; }

    static final class Telemetry {
        String adapter = "local";
        String cache;
        String output;
        String warning;

        static <T> T measure(Job job, String name, String stepId, int index, Work<T> work) throws Exception {
            long start = System.nanoTime();
            var row = JSON.createObjectNode();
            row.put("stage", name).put("stepId", stepId).put("stepIndex", index).put("status", "completed");
            row.putNull("errorCode");
            var event = new Telemetry();
            try {
                return work.run(event);
            } catch (Exception failure) {
                row.put("status", "failed");
                if (failure instanceof TpfBusinessRejectionException rejection) {
                    row.put("errorCode", rejection.code());
                    event.warning = rejection.getMessage();
                } else {
                    event.warning = "Stage could not complete.";
                }
                throw failure;
            } finally {
                long peak = ManagementFactory.getMemoryPoolMXBeans().stream()
                    .filter(pool -> pool.getType() == MemoryType.HEAP)
                    .mapToLong(pool -> pool.getPeakUsage().getUsed()).sum();
                row.put("adapter", event.adapter).put("cache", event.cache)
                    .put("durationMs", Math.round((System.nanoTime() - start) / 10_000.0) / 100.0)
                    .put("peakMemoryBytes", peak).put("outputPath", event.output)
                    .put("outputUrl", event.output == null ? null : "/" + event.output).put("warning", event.warning);
                job.initialise();
                Files.writeString(job.path("telemetry.jsonl"), JSON.writeValueAsString(row) + "\n",
                    StandardOpenOption.CREATE, StandardOpenOption.APPEND);
            }
        }
    }
}
