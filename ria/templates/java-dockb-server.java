package ria.app;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Doc KB BS server. Java standard library only. */
public class Server {
    private static final String TODAY = LocalDate.now().toString();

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

    private static Map<String, Object> ok(Object data) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("code", 0);
        payload.put("message", "ok");
        payload.put("data", data);
        return payload;
    }

    @SuppressWarnings("unchecked")
    private static Map<String, Object> asMap(Object value) {
        return value instanceof Map<?, ?> map ? (Map<String, Object>) map : new LinkedHashMap<>();
    }

    @SuppressWarnings("unchecked")
    private static List<Object> asList(Object value) {
        return value instanceof List<?> list ? (List<Object>) list : new ArrayList<>();
    }

    private static List<String> asStrings(Object value) {
        List<String> items = new ArrayList<>();
        for (Object item : asList(value)) {
            items.add(String.valueOf(item));
        }
        return items;
    }

    private static String text(Object value) {
        return value == null ? "" : String.valueOf(value);
    }

    private static Map<String, Object> seedWorkspace() {
        Map<String, Object> doc = new LinkedHashMap<>();
        doc.put("id", "DOC-01");
        doc.put("type", "流程");
        doc.put("title", "需求管理与原型设计概述");
        doc.put("owner", "产品组");
        doc.put("desc", "说明单仓库多项目管理台的定位、闭环步骤与原型组织方式。");
        doc.put("updatedAt", "2026-12-19");
        doc.put("kb", new ArrayList<>(List.of("KB-01")));
        doc.put("sections", new ArrayList<>(List.of("定位", "闭环步骤")));
        doc.put("body", "定位：单仓库维护多个业务项目原型。\n闭环步骤：登记原始需求、记录改造前基线、改造原型、回填全面理解。\n原始需求须逐字保留。");
        doc.put("suggestions", new ArrayList<>());
        doc.put("status", "fresh");
        Map<String, Object> kb = new LinkedHashMap<>();
        kb.put("id", "KB-01");
        kb.put("cat", "需求闭环");
        kb.put("title", "增量需求两段式记录");
        kb.put("points", "原始需求原文不改写；改造前记录基线快照；改造后沉淀全面理解与边界。");
        kb.put("requiredSections", new ArrayList<>(List.of("角色分工")));
        kb.put("requiredTerms", new ArrayList<>(List.of("原始需求")));
        kb.put("forbiddenTerms", new ArrayList<>());
        kb.put("canonical", new LinkedHashMap<>());
        kb.put("appliesToTypes", new ArrayList<>(List.of("流程", "需求")));
        Map<String, Object> workspace = new LinkedHashMap<>();
        workspace.put("docs", new ArrayList<>(List.of(doc)));
        workspace.put("kb", new ArrayList<>(List.of(kb)));
        workspace.put("history", new ArrayList<>());
        workspace.put("lastScanAt", "");
        return workspace;
    }

    private static Map<String, Object> saveWorkspace(Path dataFile, Map<String, Object> workspace) throws IOException {
        Files.createDirectories(dataFile.getParent());
        Files.writeString(dataFile, Json.stringify(workspace) + "\n", StandardCharsets.UTF_8);
        return workspace;
    }

    private static Map<String, Object> loadWorkspace(Path dataFile) throws IOException {
        if (!Files.isRegularFile(dataFile)) {
            return saveWorkspace(dataFile, seedWorkspace());
        }
        return asMap(Json.parse(Files.readString(dataFile, StandardCharsets.UTF_8)));
    }

    private static String nextId(String prefix, List<Object> items) {
        int max = 0;
        for (Object item : items) {
            String value = text(asMap(item).get("id"));
            if (value.startsWith(prefix + "-")) {
                try {
                    max = Math.max(max, Integer.parseInt(value.substring(prefix.length() + 1)));
                } catch (NumberFormatException ignored) {
                    // skip malformed ids
                }
            }
        }
        return prefix + "-" + String.format("%02d", max + 1);
    }

    private static void scanDoc(Map<String, Object> doc, List<Object> kbItems) {
        List<Object> suggestions = new ArrayList<>();
        String body = text(doc.get("body"));
        String docType = text(doc.get("type"));
        Set<String> sections = new LinkedHashSet<>(asStrings(doc.get("sections")));
        Set<String> linked = new LinkedHashSet<>(asStrings(doc.get("kb")));
        for (Object raw : kbItems) {
            Map<String, Object> kb = asMap(raw);
            List<String> applies = asStrings(kb.get("appliesToTypes"));
            if (!applies.isEmpty() && !applies.contains(docType)) {
                continue;
            }
            for (String section : asStrings(kb.get("requiredSections"))) {
                if (!sections.contains(section)) {
                    Map<String, Object> patch = new LinkedHashMap<>();
                    List<String> next = new ArrayList<>(sections);
                    next.add(section);
                    patch.put("sections", next);
                    suggestions.add(Map.of("title", "补充章节：" + section, "desc", "按知识「" + text(kb.get("title")) + "」补齐章节 " + section + "。", "patch", patch));
                }
            }
            for (String term : asStrings(kb.get("requiredTerms"))) {
                if (!body.contains(term)) {
                    suggestions.add(Map.of("title", "补齐术语：" + term, "desc", "正文缺少必备术语 " + term + "。", "patch", Map.of("body", body + "\n" + term)));
                }
            }
            for (String term : asStrings(kb.get("forbiddenTerms"))) {
                if (!term.isEmpty() && body.contains(term)) {
                    String replacement = text(asMap(kb.get("canonical")).get(term));
                    suggestions.add(Map.of("title", "替换禁用术语：" + term, "desc", "正文出现禁用术语 " + term + "。", "patch", Map.of("body", body.replace(term, replacement))));
                }
            }
            String kbId = text(kb.get("id"));
            if (!kbId.isEmpty() && !linked.contains(kbId)) {
                List<String> next = new ArrayList<>(linked);
                next.add(kbId);
                suggestions.add(Map.of("title", "补齐关联：" + text(kb.get("title")), "desc", "文档尚未关联对应知识条目。", "patch", Map.of("kb", next)));
            }
        }
        doc.put("suggestions", suggestions);
        doc.put("status", suggestions.isEmpty() ? "fresh" : "review");
    }

    private static Map<String, Object> scanAll(Path dataFile, Map<String, Object> workspace) throws IOException {
        for (Object raw : asList(workspace.get("docs"))) {
            scanDoc(asMap(raw), asList(workspace.get("kb")));
        }
        workspace.put("lastScanAt", TODAY);
        List<Object> history = asList(workspace.get("history"));
        history.add(0, Map.of("at", TODAY, "action", "扫描", "detail", "按知识库扫描优化"));
        workspace.put("history", history);
        return saveWorkspace(dataFile, workspace);
    }

    private static Map<String, Object> findById(List<Object> items, String id) {
        for (Object raw : items) {
            Map<String, Object> item = asMap(raw);
            if (id.equals(text(item.get("id")))) {
                return item;
            }
        }
        return null;
    }

    public static void main(String[] args) throws IOException {
        Path root = rootDir();
        Path appFile = root.resolve("index.html");
        Path dataFile = root.resolve("data").resolve("workspace.json");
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
                if ("GET".equals(method) && path.endsWith("/api/dockb/workspace")) {
                    sendJson(exchange, 200, ok(loadWorkspace(dataFile)));
                    return;
                }
                Map<String, Object> workspace = loadWorkspace(dataFile);
                Map<String, Object> payload = Map.of();
                if ("POST".equals(method) && (path.endsWith("/api/dockb/adopt") || path.endsWith("/api/dockb/docs") || path.endsWith("/api/dockb/kb") || path.endsWith("/api/dockb/kb/update") || path.endsWith("/api/dockb/kb/delete"))) {
                    String raw = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
                    payload = asMap(Json.parse(raw.isBlank() ? "{}" : raw));
                }
                if ("POST".equals(method) && path.endsWith("/api/dockb/scan")) {
                    sendJson(exchange, 200, ok(scanAll(dataFile, workspace)));
                    return;
                }
                if ("POST".equals(method) && path.endsWith("/api/dockb/adopt")) {
                    Map<String, Object> target = findById(asList(workspace.get("docs")), text(payload.get("docId")));
                    if (target == null) {
                        sendJson(exchange, 404, Map.of("code", 404, "message", "文档不存在"));
                        return;
                    }
                    Map<String, Object> suggestion = null;
                    for (Object raw : asList(target.get("suggestions"))) {
                        Map<String, Object> item = asMap(raw);
                        if (text(payload.get("title")).equals(text(item.get("title")))) {
                            suggestion = item;
                            break;
                        }
                    }
                    if (suggestion == null) {
                        sendJson(exchange, 404, Map.of("code", 404, "message", "建议不存在"));
                        return;
                    }
                    target.putAll(asMap(suggestion.get("patch")));
                    scanDoc(target, asList(workspace.get("kb")));
                    List<Object> history = asList(workspace.get("history"));
                    history.add(0, Map.of("at", TODAY, "action", "采纳", "detail", text(target.get("title")) + "：" + text(payload.get("title"))));
                    workspace.put("history", history);
                    sendJson(exchange, 200, ok(saveWorkspace(dataFile, workspace)));
                    return;
                }
                if ("POST".equals(method) && path.endsWith("/api/dockb/docs")) {
                    String title = text(payload.get("title")).trim();
                    String docType = text(payload.get("type")).trim();
                    if (title.isEmpty()) {
                        sendJson(exchange, 422, Map.of("code", 422, "message", "请输入文档名称"));
                        return;
                    }
                    if (docType.isEmpty()) {
                        sendJson(exchange, 422, Map.of("code", 422, "message", "请选择类型"));
                        return;
                    }
                    Map<String, Object> doc = new LinkedHashMap<>();
                    doc.put("id", nextId("DOC", asList(workspace.get("docs"))));
                    doc.put("type", docType);
                    doc.put("title", title);
                    doc.put("owner", text(payload.get("owner")).isBlank() ? "研发效能组" : text(payload.get("owner")));
                    doc.put("desc", text(payload.get("desc")).trim());
                    doc.put("updatedAt", TODAY);
                    doc.put("kb", payload.get("kb") instanceof List<?> ? payload.get("kb") : new ArrayList<>());
                    doc.put("sections", new ArrayList<>());
                    doc.put("body", text(payload.get("body")).trim());
                    doc.put("suggestions", new ArrayList<>());
                    doc.put("status", "review");
                    List<Object> docs = asList(workspace.get("docs"));
                    docs.add(doc);
                    workspace.put("docs", docs);
                    sendJson(exchange, 200, ok(scanAll(dataFile, workspace)));
                    return;
                }
                if ("POST".equals(method) && path.endsWith("/api/dockb/kb/update")) {
                    Map<String, Object> target = findById(asList(workspace.get("kb")), text(payload.get("id")));
                    if (target == null) {
                        sendJson(exchange, 404, Map.of("code", 404, "message", "知识条目不存在"));
                        return;
                    }
                    String title = text(payload.get("title")).trim();
                    if (title.isEmpty()) {
                        sendJson(exchange, 422, Map.of("code", 422, "message", "请输入知识标题"));
                        return;
                    }
                    target.put("title", title);
                    target.put("cat", text(payload.get("cat")).isBlank() ? target.get("cat") : text(payload.get("cat")).trim());
                    target.put("points", text(payload.get("points")).trim());
                    target.put("requiredSections", payload.get("requiredSections") instanceof List<?> ? payload.get("requiredSections") : new ArrayList<>());
                    target.put("requiredTerms", payload.get("requiredTerms") instanceof List<?> ? payload.get("requiredTerms") : new ArrayList<>());
                    target.put("forbiddenTerms", payload.get("forbiddenTerms") instanceof List<?> ? payload.get("forbiddenTerms") : new ArrayList<>());
                    target.put("appliesToTypes", payload.get("appliesToTypes") instanceof List<?> ? payload.get("appliesToTypes") : new ArrayList<>());
                    List<Object> history = asList(workspace.get("history"));
                    history.add(0, Map.of("at", TODAY, "action", "编辑知识", "detail", text(payload.get("id")) + " " + title));
                    workspace.put("history", history);
                    sendJson(exchange, 200, ok(scanAll(dataFile, workspace)));
                    return;
                }
                if ("POST".equals(method) && path.endsWith("/api/dockb/kb/delete")) {
                    String kbId = text(payload.get("id")).trim();
                    Map<String, Object> target = findById(asList(workspace.get("kb")), kbId);
                    if (target == null) {
                        sendJson(exchange, 404, Map.of("code", 404, "message", "知识条目不存在"));
                        return;
                    }
                    List<Object> nextKb = new ArrayList<>();
                    for (Object raw : asList(workspace.get("kb"))) {
                        if (!kbId.equals(text(asMap(raw).get("id")))) {
                            nextKb.add(raw);
                        }
                    }
                    workspace.put("kb", nextKb);
                    for (Object raw : asList(workspace.get("docs"))) {
                        Map<String, Object> doc = asMap(raw);
                        List<Object> linked = new ArrayList<>();
                        for (Object item : asList(doc.get("kb"))) {
                            if (!kbId.equals(String.valueOf(item))) {
                                linked.add(item);
                            }
                        }
                        doc.put("kb", linked);
                    }
                    List<Object> history = asList(workspace.get("history"));
                    history.add(0, Map.of("at", TODAY, "action", "删除知识", "detail", kbId + " " + text(target.get("title"))));
                    workspace.put("history", history);
                    sendJson(exchange, 200, ok(scanAll(dataFile, workspace)));
                    return;
                }
                if ("POST".equals(method) && path.endsWith("/api/dockb/kb")) {
                    String title = text(payload.get("title")).trim();
                    if (title.isEmpty()) {
                        sendJson(exchange, 422, Map.of("code", 422, "message", "请输入知识标题"));
                        return;
                    }
                    Map<String, Object> kb = new LinkedHashMap<>();
                    kb.put("id", nextId("KB", asList(workspace.get("kb"))));
                    kb.put("cat", text(payload.get("cat")).isBlank() ? "协同规范" : text(payload.get("cat")).trim());
                    kb.put("title", title);
                    kb.put("points", text(payload.get("points")).trim());
                    kb.put("requiredSections", new ArrayList<>());
                    kb.put("requiredTerms", new ArrayList<>());
                    kb.put("forbiddenTerms", new ArrayList<>());
                    kb.put("canonical", new LinkedHashMap<>());
                    kb.put("appliesToTypes", new ArrayList<>());
                    List<Object> items = asList(workspace.get("kb"));
                    items.add(kb);
                    workspace.put("kb", items);
                    sendJson(exchange, 200, ok(scanAll(dataFile, workspace)));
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
