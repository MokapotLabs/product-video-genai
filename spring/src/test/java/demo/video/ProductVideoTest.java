package demo.video;

import java.lang.reflect.ParameterizedType;
import java.lang.reflect.Type;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import org.junit.jupiter.api.Test;
import org.pipelineframework.spring.host.TpfBusinessRejectionException;

import static demo.video.FilesAndProcesses.*;
import static demo.video.Types.*;
import static org.junit.jupiter.api.Assertions.*;

class ProductVideoTest {
    @Test
    void javaRecordsMatchTheSharedContract() {
        var canonical = JSON.readTree(Path.of("target/contract/META-INF/pipeline/pipeline-contract.json").toFile())
            .path("canonicalTypes");
        var records = new HashSet<String>();
        for (Class<?> record : Types.class.getDeclaredClasses()) {
            String name = record.getSimpleName();
            records.add(name);
            var expected = new HashMap<String, String>();
            canonical.path(name).path("definition").path("fields").forEach(field -> {
                String type = field.path("type").path("id").asText();
                expected.put(field.path("name").asText(), field.path("repeated").asBoolean() ? "list<" + type + ">" : type);
            });
            var actual = new HashMap<String, String>();
            for (var field : record.getRecordComponents()) actual.put(field.getName(), canonicalType(field.getGenericType()));
            assertEquals(expected, actual, name);
        }
        var canonicalNames = new HashSet<String>();
        canonical.properties().forEach(type -> canonicalNames.add(type.getKey()));
        assertEquals(canonicalNames, records);
    }

    private static String canonicalType(Type type) {
        if (type instanceof ParameterizedType list && list.getRawType().equals(List.class)) {
            return "list<" + canonicalType(list.getActualTypeArguments()[0]) + ">";
        }
        if (type.equals(String.class)) return "string";
        if (type.equals(int.class)) return "int32";
        return ((Class<?>) type).getSimpleName();
    }

    @Test
    void validatesAnIndependentFixtureAndBuildsAnOfflineScript() throws Exception {
        var product = ProductFunctions.validate(new VideoRequest("fixture", Files.readString(ROOT.resolve("fixtures/padel-racket.json"))));
        assertEquals("Arc Carbon Padel Racket", product.title());
        assertEquals(3, ProductFunctions.validateBeats(ProductFunctions.mock(product)).size());
        assertThrows(TpfBusinessRejectionException.class, () -> ProductFunctions.validate(new VideoRequest("fixture", "{}")));
        assertThrows(IllegalArgumentException.class, () -> ProductFunctions.validateBeats(List.of(new ScriptBeat("Incomplete", "Caption"))));
    }

    @Test
    void trimsNarrationAndAlignsTheBeatToWholeVideoFrames() throws Exception {
        byte[] pcm = new byte[882 * 85];
        var buffer = ByteBuffer.wrap(pcm).order(ByteOrder.LITTLE_ENDIAN);
        for (int i = 882 * 20; i < 882 * 45; i += 2) buffer.putShort(i, (short) 1000);
        byte[] middle = Narration.editBeat(pcm, false), end = Narration.editBeat(pcm, true);
        assertEquals(882 * 50, middle.length);
        assertEquals(882 * 70, end.length);
        assertEquals(middle.length + 44, Narration.wave(middle).length);
        assertThrows(java.io.IOException.class, () -> Narration.editBeat(new byte[882], true));
    }
}
