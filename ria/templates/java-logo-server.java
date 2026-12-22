package ria.app;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Logo generator BS server. Java standard library only. */
public class Server {
    private static Path rootDir() {
        Path cwd = Path.of("").toAbsolutePath();
        if (Files.isRegularFile(cwd.resolve("index.html"))) {
            return cwd;
        }
        Path parent = cwd.getParent();
        if (parent != null && Files.isRegularFile(parent.resolve("index.html"))) {
            return parent;
        }
        return cwd;
    }

    private static void send(HttpExchange exchange, int status, String body, String type) throws IOException {
        byte[] data = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", type);
        exchange.sendResponseHeaders(status, data.length);
        try (OutputStream out = exchange.getResponseBody()) {
            out.write(data);
        }
    }

    private static void sendJson(HttpExchange exchange, int status, Object payload) throws IOException {
        send(exchange, status, Json.stringify(payload), "application/json; charset=utf-8");
    }

    private static Map<String, Object> loadHistory(Path historyFile) throws IOException {
        if (!Files.isRegularFile(historyFile)) {
            Map<String, Object> empty = new LinkedHashMap<>();
            empty.put("records", new ArrayList<>());
            return empty;
        }
        Object parsed = Json.parse(Files.readString(historyFile, StandardCharsets.UTF_8));
        if (parsed instanceof Map<?, ?> map) {
            @SuppressWarnings("unchecked")
            Map<String, Object> typed = (Map<String, Object>) map;
            typed.putIfAbsent("records", new ArrayList<>());
            return typed;
        }
        Map<String, Object> empty = new LinkedHashMap<>();
        empty.put("records", new ArrayList<>());
        return empty;
    }

    public static void main(String[] args) throws IOException {
        Path root = rootDir();
        Path appFile = root.resolve("index.html");
        Path historyFile = root.resolve("data").resolve("logo_history.json");
        int port = Integer.parseInt(System.getenv().getOrDefault("PORT", "8080"));
        HttpServer server = HttpServer.create(new InetSocketAddress("0.0.0.0", port), 0);
        server.createContext("/", exchange -> {
            String path = exchange.getRequestURI().getPath();
            String method = exchange.getRequestMethod();
            try {
                if ("GET".equals(method) && List.of("/", "/index.html", "/develop", "/develop/", "/app", "/app/").contains(path)) {
                    send(exchange, 200, Files.readString(appFile, StandardCharsets.UTF_8), "text/html; charset=utf-8");
                    return;
                }
                if ("GET".equals(method) && path.endsWith("/api/logo/history")) {
                    Map<String, Object> payload = new LinkedHashMap<>();
                    payload.put("code", 0);
                    payload.put("message", "ok");
                    payload.put("data", loadHistory(historyFile));
                    sendJson(exchange, 200, payload);
                    return;
                }
                if ("POST".equals(method) && path.endsWith("/api/logo/generate")) {
                    String raw = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                    Object parsed = Json.parse(raw.isBlank() ? "{}" : raw);
                    if (!(parsed instanceof Map<?, ?> body)) {
                        sendJson(exchange, 422, Map.of("code", 422, "message", "请求参数不正确"));
                        return;
                    }
                    String brand = String.valueOf(body.get("brand") == null ? "" : body.get("brand")).trim();
                    if (brand.isEmpty()) {
                        sendJson(exchange, 422, Map.of("code", 422, "message", "请输入品牌名称"));
                        return;
                    }
                    Map<String, Object> item = new LinkedHashMap<>();
                    item.put("seed", Math.abs(brand.hashCode()) % 100000);
                    item.put("style", "letter");
                    item.put("styleLabel", "字母标");
                    item.put("name", brand);
                    item.put(
                        "svg",
                        "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 200 200\"><rect width=\"200\" height=\"200\" rx=\"32\" fill=\"#1e3a8a\"/><text x=\"100\" y=\"112\" text-anchor=\"middle\" font-size=\"72\" fill=\"#fff\">"
                            + brand.substring(0, 1)
                            + "</text></svg>"
                    );
                    Map<String, Object> history = loadHistory(historyFile);
                    @SuppressWarnings("unchecked")
                    List<Object> records = history.get("records") instanceof List<?> list ? (List<Object>) list : new ArrayList<>();
                    Map<String, Object> row = new LinkedHashMap<>();
                    row.put("brand", brand);
                    row.put("count", 1);
                    records.add(0, row);
                    history.put("records", records);
                    Files.createDirectories(historyFile.getParent());
                    Files.writeString(historyFile, Json.stringify(history) + "\n", StandardCharsets.UTF_8);
                    List<Object> items = new ArrayList<>();
                    for (int i = 0; i < 6; i++) {
                        items.add(item);
                    }
                    Map<String, Object> data = new LinkedHashMap<>();
                    data.put("brand", brand);
                    data.put("items", items);
                    data.put("history", records);
                    Map<String, Object> payload = new LinkedHashMap<>();
                    payload.put("code", 0);
                    payload.put("message", "ok");
                    payload.put("data", data);
                    sendJson(exchange, 200, payload);
                    return;
                }
                sendJson(exchange, 404, Map.of("code", 404, "message", "页面不存在"));
            } catch (Exception exc) {
                sendJson(exchange, 422, Map.of("code", 422, "message", "请求参数不正确"));
            }
        });
        server.start();
    }

    static final class Json {
        private Json() {}

        static Object parse(String text) {
            return new Parser(text == null ? "" : text).parseValue();
        }

        static String stringify(Object value) {
            StringBuilder out = new StringBuilder();
            write(out, value);
            return out.toString();
        }

        private static void write(StringBuilder out, Object value) {
            if (value == null) {
                out.append("null");
            } else if (value instanceof String text) {
                out.append('"');
                for (int i = 0; i < text.length(); i++) {
                    char ch = text.charAt(i);
                    switch (ch) {
                        case '"' -> out.append("\\\"");
                        case '\\' -> out.append("\\\\");
                        case '\n' -> out.append("\\n");
                        case '\r' -> out.append("\\r");
                        case '\t' -> out.append("\\t");
                        default -> out.append(ch);
                    }
                }
                out.append('"');
            } else if (value instanceof Number || value instanceof Boolean) {
                out.append(value);
            } else if (value instanceof Map<?, ?> map) {
                out.append('{');
                boolean first = true;
                for (Map.Entry<?, ?> entry : map.entrySet()) {
                    if (!first) {
                        out.append(',');
                    }
                    first = false;
                    write(out, String.valueOf(entry.getKey()));
                    out.append(':');
                    write(out, entry.getValue());
                }
                out.append('}');
            } else if (value instanceof Iterable<?> items) {
                out.append('[');
                boolean first = true;
                for (Object item : items) {
                    if (!first) {
                        out.append(',');
                    }
                    first = false;
                    write(out, item);
                }
                out.append(']');
            } else {
                write(out, String.valueOf(value));
            }
        }

        private static final class Parser {
            private final String text;
            private int index;

            private Parser(String text) {
                this.text = text;
            }

            private Object parseValue() {
                skip();
                if (index >= text.length()) {
                    return null;
                }
                char ch = text.charAt(index);
                if (ch == '{') {
                    return parseObject();
                }
                if (ch == '[') {
                    return parseArray();
                }
                if (ch == '"') {
                    return parseString();
                }
                if (ch == 't' || ch == 'f' || ch == 'n') {
                    return parseLiteral();
                }
                return parseNumber();
            }

            private Map<String, Object> parseObject() {
                Map<String, Object> map = new LinkedHashMap<>();
                index++;
                skip();
                if (peek('}')) {
                    index++;
                    return map;
                }
                while (index < text.length()) {
                    skip();
                    String key = parseString();
                    skip();
                    if (peek(':')) {
                        index++;
                    }
                    map.put(key, parseValue());
                    skip();
                    if (peek(',')) {
                        index++;
                        continue;
                    }
                    if (peek('}')) {
                        index++;
                    }
                    break;
                }
                return map;
            }

            private List<Object> parseArray() {
                List<Object> items = new ArrayList<>();
                index++;
                skip();
                if (peek(']')) {
                    index++;
                    return items;
                }
                while (index < text.length()) {
                    items.add(parseValue());
                    skip();
                    if (peek(',')) {
                        index++;
                        continue;
                    }
                    if (peek(']')) {
                        index++;
                    }
                    break;
                }
                return items;
            }

            private String parseString() {
                if (!peek('"')) {
                    return "";
                }
                index++;
                StringBuilder out = new StringBuilder();
                while (index < text.length()) {
                    char ch = text.charAt(index++);
                    if (ch == '"') {
                        break;
                    }
                    if (ch == '\\' && index < text.length()) {
                        char next = text.charAt(index++);
                        out.append(switch (next) {
                            case 'n' -> '\n';
                            case 'r' -> '\r';
                            case 't' -> '\t';
                            default -> next;
                        });
                    } else {
                        out.append(ch);
                    }
                }
                return out.toString();
            }

            private Object parseLiteral() {
                if (text.startsWith("true", index)) {
                    index += 4;
                    return Boolean.TRUE;
                }
                if (text.startsWith("false", index)) {
                    index += 5;
                    return Boolean.FALSE;
                }
                if (text.startsWith("null", index)) {
                    index += 4;
                    return null;
                }
                return null;
            }

            private Number parseNumber() {
                int start = index;
                while (index < text.length() && "-+0123456789.eE".indexOf(text.charAt(index)) >= 0) {
                    index++;
                }
                String raw = text.substring(start, index);
                if (raw.contains(".") || raw.contains("e") || raw.contains("E")) {
                    return Double.parseDouble(raw);
                }
                return Long.parseLong(raw);
            }

            private void skip() {
                while (index < text.length() && Character.isWhitespace(text.charAt(index))) {
                    index++;
                }
            }

            private boolean peek(char ch) {
                return index < text.length() && text.charAt(index) == ch;
            }
        }
    }
}
