package ria.app;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

/** Generic BS server. Java standard library only. */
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

    public static void main(String[] args) throws IOException {
        Path appFile = rootDir().resolve("index.html");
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
                if ("GET".equals(method) && (path.endsWith("/health") || path.endsWith("/api/health"))) {
                    send(exchange, 200, "{\"code\":0,\"message\":\"ok\",\"data\":{\"status\":\"ok\"}}", "application/json; charset=utf-8");
                    return;
                }
                send(exchange, 404, "{\"code\":404,\"message\":\"页面不存在\"}", "application/json; charset=utf-8");
            } catch (IOException exc) {
                send(exchange, 500, "{\"code\":500,\"message\":\"服务处理失败\"}", "application/json; charset=utf-8");
            }
        });
        server.start();
    }
}
