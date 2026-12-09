// The KoSIT runner: checks one invoice per HTTP request with the KoSIT command line, started as a
// fresh Java process for every file, inside the pinned validator image (validator/Dockerfile).
//
// Why not KoSIT's own server mode (-D): it put schema errors on the wrong line and named the file
// after a request counter (docs/PERFORMANCE.md). This runs the exact command the one-off container
// runs, with the same paths, so the report is the same apart from its timestamp
// (tests/test_kosit_runner.py). The decision: docs/DECISIONS.md, 2026-12-09.
//
//   POST /validate  body: the invoice XML, at most MAX_BYTES
//                   200 {"exit": KoSIT's exit code, "report_xml": base64, "report_html": base64}
//                   400 empty body, 404 or 405 wrong path or method, 413 too large,
//                   500 KoSIT wrote no report, 504 KoSIT took longer than TIMEOUT_SECONDS
//   GET  /health    200 {"status": "UP"}
//
// One check at a time: the command always reads /in/invoice.xml and writes /out/invoice-report.*,
// two tmpfs mounts that are emptied before and after every check. Logs one JSON line per check
// (sizes, times, status codes), never the file or anything from it. The JDK only, no libraries.

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.Base64;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.regex.Pattern;
import java.util.stream.Stream;

public final class KositRunner {
    static final Path IN = Path.of("/in");
    static final Path OUT = Path.of("/out");
    static final Path INVOICE = IN.resolve("invoice.xml");
    static final Path REPORT_XML = OUT.resolve("invoice-report.xml");
    static final Path REPORT_HTML = OUT.resolve("invoice-report.html");

    // The image's ENTRYPOINT plus its argument (validator/Dockerfile): keep the two the same.
    static final List<String> COMMAND = List.of(
            Path.of(System.getProperty("java.home"), "bin", "java").toString(),
            "-Djansi.tmpdir=/jansi", "-jar", "/opt/kosit/validator.jar",
            "-s", "/opt/kosit/config/scenarios.xml", "-r", "/opt/kosit/config",
            "-o", OUT.toString(), "-h", INVOICE.toString());

    static final int PORT = setting("PORT", 8080);
    static final int MAX_BYTES = setting("MAX_BYTES", 10 * 1024 * 1024);
    static final int TIMEOUT_SECONDS = setting("TIMEOUT_SECONDS", 120);

    static final Pattern REQUEST_ID = Pattern.compile("[A-Za-z0-9._-]{1,64}");
    static final Object ONE_CHECK_AT_A_TIME = new Object();

    record Answer(int status, int exit, String json) {}

    private KositRunner() {}

    public static void main(String[] args) throws IOException {
        try {
            for (Path dir : List.of(IN, OUT)) {
                empty(dir);
                Path probe = Files.createFile(dir.resolve(".probe"));
                Files.delete(probe);
            }
        } catch (IOException e) {
            log("\"event\":\"stopped\",\"error\":\"/in and /out must be writable tmpfs mounts (uid=10001,mode=0700)\"");
            System.exit(1);
        }
        HttpServer server = HttpServer.create(new InetSocketAddress(PORT), 16);
        server.createContext("/", KositRunner::handle);
        // More threads than checks, so /health answers while a check runs; checks wait for each other.
        server.setExecutor(Executors.newFixedThreadPool(4));
        server.start();
        log("\"event\":\"started\",\"port\":" + PORT + ",\"max_bytes\":" + MAX_BYTES
                + ",\"timeout_seconds\":" + TIMEOUT_SECONDS);
    }

    static void handle(HttpExchange exchange) {
        try {
            String path = exchange.getRequestURI().getPath();
            String method = exchange.getRequestMethod();
            if (path.equals("/health")) {
                send(exchange, method.equals("GET") ? 200 : 405,
                        method.equals("GET") ? "{\"status\":\"UP\"}" : problem("method not allowed"));
            } else if (!path.equals("/validate")) {
                send(exchange, 404, problem("not found"));
            } else if (!method.equals("POST")) {
                send(exchange, 405, problem("method not allowed"));
            } else {
                validate(exchange);
            }
        } catch (IOException | RuntimeException e) {
            log("\"event\":\"error\",\"error\":\"" + e.getClass().getSimpleName() + "\"");
        } finally {
            exchange.close();
        }
    }

    static void validate(HttpExchange exchange) throws IOException {
        long start = System.nanoTime();
        String id = exchange.getRequestHeaders().getFirst("X-Request-Id");
        if (id == null || !REQUEST_ID.matcher(id).matches()) {
            id = "-";
        }
        byte[] invoice = readAtMost(exchange, MAX_BYTES);
        Answer answer;
        if (invoice == null) {
            answer = new Answer(413, -1, problem("file too large"));
        } else if (invoice.length == 0) {
            answer = new Answer(400, -1, problem("empty body"));
        } else {
            try {
                answer = check(invoice);
            } catch (IOException e) {
                log("\"event\":\"error\",\"request_id\":\"" + id + "\",\"error\":\""
                        + e.getClass().getSimpleName() + "\"");
                answer = new Answer(500, -1, problem("runner failed"));
            }
        }
        send(exchange, answer.status(), answer.json());
        log("\"event\":\"check\",\"request_id\":\"" + id + "\",\"status\":" + answer.status()
                + ",\"bytes\":" + (invoice == null ? -1 : invoice.length) + ",\"kosit_exit\":" + answer.exit()
                + ",\"ms\":" + (System.nanoTime() - start) / 1_000_000);
    }

    /** Runs the KoSIT command on one file. Only one at a time: the paths are fixed. */
    static Answer check(byte[] invoice) throws IOException {
        synchronized (ONE_CHECK_AT_A_TIME) {
            empty(IN);
            empty(OUT);
            try {
                Files.write(INVOICE, invoice);
                Process kosit = new ProcessBuilder(COMMAND)
                        .directory(OUT.toFile())
                        .redirectOutput(ProcessBuilder.Redirect.DISCARD)
                        .redirectError(ProcessBuilder.Redirect.DISCARD)
                        .start();
                if (!finished(kosit)) {
                    return new Answer(504, -1, problem("timed out"));
                }
                int exit = kosit.exitValue();
                if (!Files.isRegularFile(REPORT_XML)) {
                    return new Answer(500, exit, problem("no report"));
                }
                byte[] html = Files.isRegularFile(REPORT_HTML) ? Files.readAllBytes(REPORT_HTML) : new byte[0];
                return new Answer(200, exit, "{\"exit\":" + exit
                        + ",\"report_xml\":\"" + base64(Files.readAllBytes(REPORT_XML))
                        + "\",\"report_html\":\"" + base64(html) + "\"}");
            } finally {
                empty(IN);
                empty(OUT);
            }
        }
    }

    /** False if KoSIT ran out of time; it is stopped before the files are touched again. */
    static boolean finished(Process kosit) {
        boolean interrupted = false;
        boolean done;
        try {
            done = kosit.waitFor(TIMEOUT_SECONDS, TimeUnit.SECONDS);
        } catch (InterruptedException e) {
            interrupted = true;
            done = false;
        }
        if (!done) {
            kosit.destroyForcibly();
            while (kosit.isAlive()) {
                try {
                    kosit.waitFor();
                } catch (InterruptedException e) {
                    interrupted = true;
                }
            }
        }
        if (interrupted) {
            Thread.currentThread().interrupt();
        }
        return done;
    }

    /** The request body, or null if it is longer than max bytes. */
    static byte[] readAtMost(HttpExchange exchange, int max) throws IOException {
        String length = exchange.getRequestHeaders().getFirst("Content-Length");
        if (length != null && length.trim().matches("\\d{1,18}") && Long.parseLong(length.trim()) > max) {
            return null;
        }
        try (InputStream body = exchange.getRequestBody()) {
            byte[] data = body.readNBytes(max + 1);
            return data.length > max ? null : data;
        }
    }

    /** Deletes everything inside dir, keeps dir. */
    static void empty(Path dir) throws IOException {
        List<Path> inside;
        try (Stream<Path> walk = Files.walk(dir)) {
            inside = walk.filter(p -> !p.equals(dir)).sorted(Comparator.reverseOrder()).toList();
        }
        for (Path p : inside) {
            Files.deleteIfExists(p);
        }
    }

    static void send(HttpExchange exchange, int status, String json) throws IOException {
        byte[] bytes = json.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length);
        try (OutputStream out = exchange.getResponseBody()) {
            out.write(bytes);
        }
    }

    static String base64(byte[] data) {
        return Base64.getEncoder().encodeToString(data);
    }

    /** Fixed texts only: nothing from the request ever goes into an answer. */
    static String problem(String text) {
        return "{\"error\":\"" + text + "\"}";
    }

    static void log(String fields) {
        System.out.println("{\"time\":\"" + Instant.now() + "\"," + fields + "}");
        System.out.flush();
    }

    static int setting(String name, int fallback) {
        String value = System.getenv(name);
        if (value == null || value.isBlank()) {
            return fallback;
        }
        if (value.trim().matches("[1-9]\\d{0,8}")) {
            return Integer.parseInt(value.trim());
        }
        throw new IllegalArgumentException(name + " must be a whole number from 1 to 999999999");
    }
}
