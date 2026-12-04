package demo.video;

import tools.jackson.databind.JsonNode;
import java.io.IOException;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

import static demo.video.FilesAndProcesses.*;

@SpringBootApplication
public class ProductVideo {
    public static void main(String[] args) throws Exception {
        if (args.length == 3 && args[0].equals("host") && List.of("function", "connector").contains(args[1])) {
            var host = new SpringApplication(ProductVideo.class);
            host.setAdditionalProfiles(args[1]);
            host.run("--server.address=127.0.0.1", "--server.port=" + args[2], "--spring.main.banner-mode=off");
            return;
        }
        try {
            runCommand(args);
        } catch (Exception failure) {
            System.err.println(failure.getMessage());
            System.exit(1);
        }
    }

    private static void runCommand(String[] args) throws Exception {
        if (args.length == 0 || !List.of("demo:run", "demo:verify", "serve").contains(args[0]) || args.length > 2
            || (args[0].equals("demo:verify") && args.length != 1)) {
            throw new IllegalArgumentException("Usage: bin/console demo:run [product.json] | demo:verify | serve [host:port]");
        }
        var config = settings();
        boolean serve = args[0].equals("serve"), verify = args[0].equals("demo:verify");
        if (verify) {
            config.put("LLM_DRIVER", "mock");
            config.put("TTS_DRIVER", "wav");
            config.remove("OPENAI_API_KEY");
            config.remove("ANTHROPIC_API_KEY");
            config.remove("ELEVENLABS_API_KEY");
            config.remove("IMAGE_HOST_ALLOWLIST");
        }
        var job = Job.create();
        var directory = serve ? EDITION.resolve("storage/runtime").resolve(job.id()) : job.dir();
        var pipeline = new LocalPipeline(config);
        Thread shutdown = new Thread(pipeline::close, "stop-local-pipeline");
        Runtime.getRuntime().addShutdownHook(shutdown);
        boolean webStarted = false;
        try {
            pipeline.start(directory);
            if (serve) {
                String address = args.length == 2 ? args[1] : "127.0.0.1:" + config.getOrDefault("PORT", "8080");
                var uri = URI.create("http://" + address);
                if (uri.getHost() == null || uri.getPort() < 0 || uri.getRawUserInfo() != null || !uri.getPath().isEmpty()) {
                    throw new IllegalArgumentException("Expected a web address in host:port form.");
                }
                var app = new SpringApplication(ProductVideo.class);
                app.setAdditionalProfiles("web");
                app.addInitializers(context -> context.getBeanFactory().registerSingleton("localPipeline", pipeline));
                app.run("--server.address=" + uri.getHost(), "--server.port=" + uri.getPort(),
                    "--tpf.host.enabled=false", "--spring.main.banner-mode=off");
                webStarted = true;
                return;
            }
            Path source = args.length == 2 ? Path.of(args[1]) : ROOT.resolve("fixtures/coffee-grinder.json");
            String product;
            try (var input = Files.newInputStream(source)) {
                product = new String(input.readNBytes(MAX_INPUT + 1), java.nio.charset.StandardCharsets.UTF_8);
            }
            JsonNode result = pipeline.submit(product, job);
            job.write("result.json", JSON.writerWithDefaultPrettyPrinter().writeValueAsString(result));
            for (var event : result.path("telemetry")) System.out.println(JSON.writeValueAsString(event));
            System.out.printf("Result: %s%nOutput: %s%n", result.path("status").asText(), job.dir());
            if (result.has("error")) throw new IOException(result.path("error").asText());
            if ("storyboard".equals(result.path("status").asText())) System.out.println(result.path("warning").asText());
            if (verify) {
                OfflineCheck.verify(job, result, config);
                System.out.println("PASS coffee-grinder-offline");
            }
        } catch (Exception failure) {
            if (Files.isDirectory(directory)) System.err.println("Runtime files: " + directory);
            throw failure;
        } finally {
            if (!webStarted) {
                Runtime.getRuntime().removeShutdownHook(shutdown);
                pipeline.close();
            }
        }
    }

    static Path jar() {
        return EDITION.resolve("target/product-video-spring.jar");
    }
}
