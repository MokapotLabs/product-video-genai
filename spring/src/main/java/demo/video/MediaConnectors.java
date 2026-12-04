package demo.video;

import java.util.Map;
import org.pipelineframework.spring.host.*;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Service;

import static demo.video.FilesAndProcesses.*;
import static demo.video.Types.*;

@Service
@Profile("connector")
public class MediaConnectors {
    private final Map<String, String> options = System.getenv();
    private final Artwork artwork = new Artwork(options);
    private final Narration narration = new Narration(options);
    private final Composition composition = new Composition(options, artwork);

    @TpfQueryConnector(operation = "images.fetch")
    public TpfQueryResult<FetchedProduct> images(ProductDetails product) throws Exception {
        var job = new Job(product.jobId());
        return TpfQueryResult.found(Telemetry.measure(job, "FetchProductImagesQuery", "fetch-product-images", 1,
            event -> artwork.fetch(product, job, event)));
    }

    @TpfCommandConnector(operation = "artwork.prepare")
    public TpfCommandResult<PreparedProduct> artwork(FetchedProduct fetched) throws Exception {
        return command(fetched.product(), "PrepareProductArtworkCommand", "prepare-product-artwork", "artwork.prepare", 2,
            (job, event) -> artwork.prepare(fetched, job, event));
    }

    @TpfCommandConnector(operation = "voiceover.synthesize")
    public TpfCommandResult<VoicedProduct> voiceover(ScriptedProduct scripted, TpfCommandContext context) throws Exception {
        return command(scripted.prepared().product(), "SynthesizeVoiceoverCommand", "synthesize-voiceover", "voiceover.synthesize", 5,
            (job, event) -> narration.synthesize(scripted, job, event, context.secret("elevenlabs-api-key").orElse("")));
    }

    @TpfCommandConnector(operation = "video.compose")
    public TpfCommandResult<VideoResult> video(VoicedProduct voiced) throws Exception {
        return command(voiced.prepared().product(), "ComposeVerticalVideoCommand", "compose-vertical-video", "video.compose", 6,
            (job, event) -> composition.render(voiced, job, event));
    }

    @FunctionalInterface
    private interface Command<T> { T run(Job job, Telemetry event) throws Exception; }

    private static <T> TpfCommandResult<T> command(ProductDetails product, String name, String stepId, String operation, int index,
                                                   Command<T> work) throws Exception {
        var job = new Job(product.jobId());
        return TpfCommandResult.succeeded(Telemetry.measure(job, name, stepId, index, event -> work.run(job, event)),
            job.id() + "/" + operation);
    }
}
