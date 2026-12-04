package demo.video;

import java.util.List;

/** Java representations of the canonical records in pipeline.tpl. */
public final class Types {
    private Types() {}

    public record VideoRequest(String jobId, String productJson) {}
    public record Frame(String label, String imageUrl) {}
    public record ProductDetails(String jobId, String title, String brand, String price, String badge,
                                 String rating, List<String> specs, List<Frame> frames, String affiliateUrl) {}
    public record FetchedProduct(ProductDetails product, List<String> images) {}
    public record PreparedProduct(ProductDetails product, List<String> slides) {}
    public record ScriptBeat(String narration, String caption) {}
    public record ScriptedProduct(PreparedProduct prepared, List<ScriptBeat> beats) {}
    public record TimedBeat(String narration, String caption, int startMs, int endMs) {}
    public record VoicedProduct(PreparedProduct prepared, String audio, List<TimedBeat> beats) {}
    public record VideoResult(String jobId, String status, String video, String affiliateUrl, String warning) {}
}
