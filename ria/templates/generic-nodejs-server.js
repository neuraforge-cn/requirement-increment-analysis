// Generic BS server. Node.js standard library only, no node_modules.
const http = require("http");
const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const appFile = path.join(root, "index.html");

function send(res, status, payload, type) {
  const body = Buffer.from(typeof payload === "string" ? payload : JSON.stringify(payload));
  res.writeHead(status, { "Content-Type": type, "Content-Length": body.length });
  res.end(body);
}

http.createServer((req, res) => {
  const url = req.url.split("?")[0];
  if (req.method === "GET" && ["/", "/index.html", "/develop", "/develop/", "/app", "/app/"].includes(url)) {
    send(res, 200, fs.readFileSync(appFile, "utf8"), "text/html; charset=utf-8");
    return;
  }
  if (req.method === "GET" && (url.endsWith("/health") || url.endsWith("/api/health"))) {
    send(res, 200, { code: 0, message: "ok", data: { status: "ok" } }, "application/json; charset=utf-8");
    return;
  }
  send(res, 404, { code: 404, message: "页面不存在" }, "application/json; charset=utf-8");
}).listen(process.env.PORT || 8080);
