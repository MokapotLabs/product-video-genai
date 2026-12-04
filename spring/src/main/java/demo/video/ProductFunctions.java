package demo.video;

import tools.jackson.core.JacksonException;
import tools.jackson.databind.JsonNode;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.Pattern;
import org.pipelineframework.spring.host.TpfBusinessRejectionException;
import org.pipelineframework.spring.host.TpfFunction;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Service;

import static demo.video.FilesAndProcesses.*;
import static demo.video.Types.*;

@Service
@Profile("function")
public class ProductFunctions {
    private static final Pattern AMOUNT = Pattern.compile("(0|[1-9][0-9]{0,6})(\\.[0-9]{1,2})?");
    private static final Pattern CONTROL = Pattern.compile("[\\x00-\\x1f\\x7f]");
    private static final Map<String, String> UNITS = Map.of("EUR", "euro", "USD", "US dollar",
        "GBP", "British pound", "CAD", "Canadian dollar", "AUD", "Australian dollar", "CHF", "Swiss franc");
    private static final int[] WORDS = {8, 21, 10};
    private static final int[] BYTES = {100, 175, 115};

    @TpfFunction(stepId = "ingest-and-validate-product")
    public ProductDetails ingest(VideoRequest request) throws Exception {
        return Telemetry.measure(new Job(request.jobId()), "IngestAndValidateProductStep",
            "ingest-and-validate-product", 0, event -> validate(request));
    }

    @TpfFunction(stepId = "validate-short-script")
    public ScriptedProduct validateScript(ScriptedProduct script) throws Exception {
        return Telemetry.measure(new Job(script.prepared().product().jobId()), "ValidateShortScriptStep",
            "validate-short-script", 4, event -> {
                try {
                    event.adapter = "tpf-llm-query";
                    return new ScriptedProduct(script.prepared(), validateBeats(script.beats()));
                } catch (IllegalArgumentException invalid) {
                    event.adapter = "mock-fallback";
                    event.warning = "Model script did not meet formatting rules; fell back to the sample script. " + invalid.getMessage();
                    return new ScriptedProduct(script.prepared(), mock(script.prepared().product()));
                }
            });
    }

    static ProductDetails validate(VideoRequest request) {
        JsonNode data;
        try {
            data = JSON.readTree(request.productJson());
        } catch (JacksonException error) {
            throw reject("Provide a valid product JSON object.");
        }
        if (data == null || !data.isObject()) throw reject("Provide a product JSON object.");
        String title = label(data.path("title"), "title", 72);
        String brand = label(data.path("brand"), "brand", 38);
        String currency = label(data.path("currency"), "currency", 3).toUpperCase(Locale.ROOT);
        if (!UNITS.containsKey(currency)) throw reject("currency must be EUR, USD, GBP, CAD, AUD or CHF.");
        long price = cents(data.path("price"));
        JsonNode originalNode = data.path("originalPrice");
        long original = originalNode.isMissingNode() || originalNode.isNull() ? price : cents(originalNode);
        long discount = original > price ? ((original - price) * 100 + original / 2) / original : 0;
        JsonNode rating = data.path("rating");
        if (!rating.isNumber() || rating.decimalValue().signum() < 0 || rating.decimalValue().compareTo(BigDecimal.valueOf(5)) > 0) {
            throw reject("rating must be a number from 0 to 5.");
        }
        JsonNode specs = data.path("specs");
        if (!specs.isArray() || specs.size() != 4) throw reject("Provide four specs.");
        var labels = new ArrayList<String>();
        specs.forEach(spec -> labels.add(label(spec, "spec", 40)));
        JsonNode frames = data.path("frames");
        var shots = new ArrayList<Frame>();
        if (frames.isMissingNode() || frames.isNull()) {
            shots.addAll(Collections.nCopies(3, new Frame(title, "")));
        } else {
            if (!frames.isArray() || frames.size() != 3) throw reject("Provide three frames or omit frames to generate slides.");
            for (var frame : frames) {
                if (!frame.isObject()) throw reject("Each frame must be an object with a label and optional imageUrl.");
                var image = frame.get("imageUrl");
                shots.add(new Frame(label(frame.path("label"), "frame label", 45),
                    image == null || image.isNull() ? "" : url(image)));
            }
        }
        return new ProductDetails(request.jobId(), title, brand, String.format(Locale.ROOT, "%s %d.%02d",
            currency, price / 100, price % 100), discount == 0 ? "" : "SAVE " + discount + "%",
            rating.decimalValue().setScale(1, RoundingMode.HALF_UP).toPlainString(), List.copyOf(labels),
            List.copyOf(shots), url(data.path("affiliateUrl")));
    }

    static List<ScriptBeat> validateBeats(List<ScriptBeat> beats) {
        if (beats == null || beats.size() != 3) throw new IllegalArgumentException("Invalid script beats.");
        var normalised = new ArrayList<ScriptBeat>();
        for (int i = 0; i < beats.size(); i++) {
            var beat = beats.get(i);
            if (beat == null || !line(beat.narration(), BYTES[i]) || !line(beat.caption(), 64)
                || !Pattern.compile("(?<!\\.)[.!?]$").matcher(beat.narration().trim()).find()
                || beat.narration().trim().split("(?U)\\s+").length > WORDS[i]) {
                throw new IllegalArgumentException("Invalid script beat text.");
            }
            normalised.add(new ScriptBeat(beat.narration().trim(), beat.caption().trim()));
        }
        return List.copyOf(normalised);
    }

    static List<ScriptBeat> mock(ProductDetails product) {
        String[] parts = product.price().split(" ", 2);
        String amount = parts[1].replaceFirst("\\.00$", "");
        String price = amount + " " + UNITS.get(parts[0]) + (amount.equals("1") ? "" : "s");
        return List.of(new ScriptBeat("Meet the " + product.title() + ".", product.frames().getFirst().label()),
            new ScriptBeat(String.join(". ", product.specs().subList(0, 3)) + ".", product.specs().get(3)),
            new ScriptBeat("See the offer at " + price + ".", "See the offer"));
    }

    private static long cents(JsonNode amount) {
        if ((!amount.isNumber() && !amount.isTextual()) || !AMOUNT.matcher(amount.asText()).matches()) {
            throw reject("Prices must be nonnegative amounts with at most two decimal places.");
        }
        return new BigDecimal(amount.asText()).movePointRight(2).longValueExact();
    }

    private static boolean line(String text, int limit) {
        return text != null && !text.trim().isEmpty() && text.getBytes(StandardCharsets.UTF_8).length <= limit
            && !CONTROL.matcher(text).find();
    }

    private static String label(JsonNode value, String field, int limit) {
        String text = value.isTextual() ? value.stringValue() : null;
        if (text == null || CONTROL.matcher(text).find() || !line(text.trim(), limit)) {
            throw reject(field + " must be a single line of up to " + limit + " bytes.");
        }
        return text.trim();
    }

    private static String url(JsonNode value) {
        String text = value.isTextual() ? value.stringValue() : null;
        if (text != null && text.length() <= 2048 && text.matches("[\\x21-\\x7e]+")) {
            try {
                URI uri = URI.create(text);
                if ("https".equals(uri.getScheme()) && uri.getHost() != null && uri.getRawUserInfo() == null) return text;
            } catch (IllegalArgumentException ignored) {
                // Invalid URI shares the same rejection as a disallowed scheme.
            }
        }
        throw reject("Product and image URLs must use HTTPS and omit credentials.");
    }

    private static TpfBusinessRejectionException reject(String message) {
        return new TpfBusinessRejectionException("INVALID_PRODUCT", message);
    }
}
