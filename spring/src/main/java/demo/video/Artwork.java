package demo.video;

import java.awt.*;
import java.awt.font.FontRenderContext;
import java.awt.image.BufferedImage;
import java.io.IOException;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.URI;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import javax.imageio.ImageIO;

import static demo.video.FilesAndProcesses.*;
import static demo.video.Types.*;

final class Artwork {
    static final int WIDTH = 1080;
    static final int HEIGHT = 1920;
    private static final Color BG = new Color(0x171A16);
    private static final Color INK = new Color(0xF5EFE1);
    private static final Color MUTED = new Color(0xC6C7BA);
    private static final Color ACCENT = new Color(0xE2B977);
    private static final Map<List<String>, String> STUDIOS = Map.of(
        List.of("Meridian Coffee", "Burr Coffee Grinder"), "meridian",
        List.of("Breakline", "Drift 138 Kiteboard"), "breakline",
        List.of("Vela Padel", "Arc Carbon Padel Racket"), "vela");
    private static final FontRenderContext METRICS = new FontRenderContext(null, true, true);
    private final Map<String, String> options;

    Artwork(Map<String, String> options) { this.options = options; }

    FetchedProduct fetch(ProductDetails product, Job job, Telemetry event) throws IOException, InterruptedException {
        job.initialise();
        var images = new ArrayList<String>();
        event.adapter = "bundled-or-supplied";
        for (int i = 0; i < product.frames().size(); i++) {
            String image = product.frames().get(i).imageUrl();
            String name = "";
            if (!image.isEmpty()) {
                event.adapter = "https";
                name = "source-" + i + ".image";
                if (!download(image, job, name)) {
                    name = "";
                    event.warning = "One or more product images could not be fetched. Using fallback artwork.";
                }
            }
            images.add(name);
        }
        return new FetchedProduct(product, List.copyOf(images));
    }

    private boolean download(String url, Job job, String name) throws InterruptedException {
        URI uri = URI.create(url);
        String host = uri.getHost().toLowerCase(Locale.ROOT);
        if (!"https".equals(uri.getScheme()) || uri.getRawUserInfo() != null
            || !host.matches("[a-z0-9][a-z0-9.-]+") || (uri.getPort() != -1 && uri.getPort() != 443)
            || Arrays.stream(options.getOrDefault("IMAGE_HOST_ALLOWLIST", "").split(","))
                 .map(String::strip).noneMatch(host::equalsIgnoreCase)) return false;
        Path partial = job.path(name + ".partial");
        try {
            for (InetAddress address : InetAddress.getAllByName(host)) {
                if (!(address instanceof Inet4Address) || !publicIpv4(address.getAddress())) continue;
                run(List.of("curl", "-q", "--fail", "--silent", "--show-error", "--globoff", "--noproxy", "*",
                    "--proto", "=https", "--max-time", "4", "--max-filesize", "5000000",
                    "--resolve", host + ":443:" + address.getHostAddress(), "--output", partial.toString(), "--", url),
                    job.dir(), job.path("image-fetch.log"), 5);
                if (Files.size(partial) > 5_000_000 || readImage(partial) == null) return false;
                Files.move(partial, job.path(name), java.nio.file.StandardCopyOption.REPLACE_EXISTING);
                return true;
            }
        } catch (IOException | RuntimeException ignored) {
            // Missing or invalid product photos use the local artwork fallback.
        } finally {
            try { Files.deleteIfExists(partial); } catch (IOException ignored) {}
        }
        return false;
    }

    static boolean publicIpv4(byte[] bytes) {
        int a = Byte.toUnsignedInt(bytes[0]), b = Byte.toUnsignedInt(bytes[1]), c = Byte.toUnsignedInt(bytes[2]);
        return !(a == 0 || a == 10 || a == 127 || a >= 224 || (a == 100 && b >= 64 && b < 128)
            || (a == 169 && b == 254) || (a == 172 && b >= 16 && b < 32)
            || (a == 192 && (b == 168 || (b == 0 && (c == 0 || c == 2)) || (b == 88 && c == 99)))
            || (a == 198 && (b == 18 || b == 19 || (b == 51 && c == 100))) || (a == 203 && b == 0 && c == 113));
    }

    PreparedProduct prepare(FetchedProduct fetched, Job job, Telemetry event) throws IOException, FontFormatException {
        var product = fetched.product();
        String studio = STUDIOS.get(List.of(product.brand(), product.title()));
        var slides = new ArrayList<String>();
        var kinds = new java.util.HashSet<String>();
        Font display = loadFont(fontPath("display")), bold = loadFont(fontPath("bold")), regular = loadFont(fontPath("regular"));
        for (int i = 0; i < product.frames().size(); i++) {
            BufferedImage photo = null;
            String name = "source-" + i + ".image";
            if (name.equals(fetched.images().get(i))) {
                photo = readImage(job.path(name));
                if (photo == null) event.warning = "A fetched image could not be decoded. Using fallback artwork.";
            }
            boolean sample = photo == null && studio != null;
            if (sample) photo = readImage(ROOT.resolve("fixtures").resolve(studio).resolve("shot-" + (i + 1) + ".jpg"));
            kinds.add(photo == null ? "type" : sample ? "studio" : "product");
            slides.add(slide(product, i, photo, sample, display, bold, regular, job));
        }
        event.adapter = "java2d-" + (kinds.size() == 1 ? kinds.iterator().next() : "mixed-artwork");
        return new PreparedProduct(product, List.copyOf(slides));
    }

    Path fontPath(String style) throws IOException {
        boolean display = style.equals("display");
        String linux = switch (style) {
            case "bold" -> "DejaVuSans-Bold.ttf";
            case "display" -> "DejaVuSerif.ttf";
            default -> "DejaVuSans.ttf";
        };
        String mac = switch (style) {
            case "bold" -> "Arial Bold.ttf";
            case "display" -> "Georgia.ttf";
            default -> "Arial.ttf";
        };
        String configured = options.getOrDefault(display ? "DISPLAY_FONT_PATH" : "FONT_PATH", "");
        for (String file : List.of(configured, "/usr/share/fonts/truetype/dejavu/" + linux,
                "/System/Library/Fonts/Supplemental/" + mac)) {
            if (!file.isBlank() && Files.isRegularFile(Path.of(file)) && Files.isReadable(Path.of(file))) return Path.of(file);
        }
        throw new IOException("Install DejaVu Sans and Serif or configure readable TrueType fonts.");
    }

    static Font loadFont(Path file) throws IOException, FontFormatException {
        return Font.createFont(Font.TRUETYPE_FONT, file.toFile());
    }

    private static BufferedImage readImage(Path path) {
        try (var stream = ImageIO.createImageInputStream(path.toFile())) {
            var readers = ImageIO.getImageReaders(stream);
            if (!readers.hasNext()) return null;
            var reader = readers.next();
            try {
                reader.setInput(stream);
                if (!List.of("jpeg", "png", "webp").contains(reader.getFormatName().toLowerCase(Locale.ROOT))
                    || (long) reader.getWidth(0) * reader.getHeight(0) > 12_000_000) return null;
                return reader.read(0);
            } finally { reader.dispose(); }
        } catch (IOException | RuntimeException ignored) {
            return null;
        }
    }

    private static String slide(ProductDetails product, int i, BufferedImage photo, boolean studio,
                                Font display, Font bold, Font sans, Job job) throws IOException {
        var shot = new BufferedImage(WIDTH, HEIGHT, BufferedImage.TYPE_INT_RGB);
        var graphics = new BufferedImage(WIDTH, HEIGHT, BufferedImage.TYPE_INT_ARGB);
        Graphics2D layer = paint(graphics), backdrop = paint(shot);
        try {
            backdrop.setColor(BG);
            backdrop.fillRect(0, 0, WIDTH, HEIGHT);
            if (photo != null) drawPhoto(backdrop, photo, studio);
            else line(backdrop, display, product.specs().get(i == 2 ? 3 : i), 96, 969, 78, ACCENT, 860);
            line(layer, bold, product.brand().toUpperCase(Locale.ROOT), 96, 148, 26, INK, 860);
            layer.setColor(ACCENT);
            layer.fillRect(96, 183, 67, 4);
            headline(layer, display, i == 1 ? product.frames().get(i).label() : product.title());
            if (i == 0) {
                line(layer, bold, product.rating() + " / 5", 96, 1460, 44, INK, 245);
                line(layer, sans, "Customer rating", 96, 1510, 24, MUTED, 860);
            } else if (i == 2) {
                String price = product.price().replaceFirst("^EUR ", "€").replaceFirst("^USD ", "\\$")
                    .replaceFirst("^GBP ", "£");
                line(layer, display, price, 96, 1468, 92, INK, 750);
                line(layer, bold, product.badge(), 102, 1532, 24, ACCENT, 860);
            }
            int n = i + 1;
            writeImage(shot, "jpg", job.path("shot-" + n + ".jpg"));
            writeImage(graphics, "png", job.path("graphics-" + n + ".png"));
            backdrop.drawImage(graphics, 0, 0, null);
            if (i == 1) for (int j = 0; j < 3; j++) {
                line(backdrop, bold, product.specs().get(j), 96, 1400 + 62 * j, 29, INK, 840);
            }
            String name = "slide-" + n + ".png";
            writeImage(shot, "png", job.path(name));
            return name;
        } finally {
            layer.dispose();
            backdrop.dispose();
        }
    }

    private static void writeImage(BufferedImage image, String format, Path path) throws IOException {
        if (!ImageIO.write(image, format, path.toFile())) throw new IOException("Could not encode " + format + " artwork.");
    }

    private static Graphics2D paint(BufferedImage image) {
        Graphics2D graphics = image.createGraphics();
        graphics.setRenderingHint(RenderingHints.KEY_TEXT_ANTIALIASING, RenderingHints.VALUE_TEXT_ANTIALIAS_ON);
        graphics.setRenderingHint(RenderingHints.KEY_FRACTIONALMETRICS, RenderingHints.VALUE_FRACTIONALMETRICS_ON);
        graphics.setRenderingHint(RenderingHints.KEY_INTERPOLATION, RenderingHints.VALUE_INTERPOLATION_BICUBIC);
        return graphics;
    }

    private static void drawPhoto(Graphics2D graphics, BufferedImage photo, boolean studio) {
        int height = 1060, top = 364;
        double scale = Math.min(960.0 / photo.getWidth(), (double) height / photo.getHeight());
        int w = studio ? WIDTH : Math.max(1, (int) Math.round(photo.getWidth() * scale));
        int h = studio ? height : Math.max(1, (int) Math.round(photo.getHeight() * scale));
        graphics.drawImage(photo, (WIDTH - w) / 2, top + (height - h) / 2, w, h, null);
        fade(graphics, top, 150, 1);
        fade(graphics, top + height - 1, 240, -1);
    }

    private static void fade(Graphics2D graphics, int edge, int length, int direction) {
        for (int i = 0; i < length; i++) {
            int alpha = (int) Math.round(255 * Math.pow(1.0 - (double) i / length, 2));
            graphics.setColor(new Color(BG.getRed(), BG.getGreen(), BG.getBlue(), alpha));
            graphics.fillRect(0, edge + i * direction, WIDTH, 1);
        }
    }

    private static void headline(Graphics2D graphics, Font font, String title) {
        if (width(font, title, 96) > 860) {
            int split = title.lastIndexOf(' ');
            while (split > 0 && width(font, title.substring(0, split), 96) > 860) split = title.lastIndexOf(' ', split - 1);
            if (split > 0) {
                line(graphics, font, title.substring(0, split), 89, 318, 72, INK, 870);
                line(graphics, font, title.substring(split + 1), 89, 422, 72, INK, 870);
                return;
            }
        }
        line(graphics, font, title, 89, 328, 72, INK, 870);
    }

    static int fit(Font font, String text, int size, int width) {
        while (size > 20 && width(font, text, size) > width) size--;
        return size;
    }

    private static void line(Graphics2D graphics, Font font, String text, int x, int y, int size, Color tint, int limit) {
        if (text.isEmpty()) return;
        while (size > 14 && width(font, text, size * 4f / 3) > limit) size--;
        graphics.setFont(font.deriveFont(size * 4f / 3));
        graphics.setColor(tint);
        graphics.drawString(text, x, y);
    }

    private static double width(Font font, String text, float pixels) {
        return font.deriveFont(pixels).getStringBounds(text, METRICS).getWidth();
    }
}
