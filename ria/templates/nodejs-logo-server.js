// Logo generator BS server. Node.js standard library only, no node_modules.
const http = require("http");
const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const appFile = path.join(root, "index.html");
const historyFile = path.join(root, "data", "logo_history.json");

function readJson(file, fallback) {
  try { return JSON.parse(fs.readFileSync(file, "utf8")); } catch (e) { return fallback; }
}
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
  if (req.method === "GET" && url.endsWith("/api/logo/history")) {
    send(res, 200, { code: 0, message: "ok", data: readJson(historyFile, { records: [] }) }, "application/json; charset=utf-8");
    return;
  }
  if (req.method === "POST" && url.endsWith("/api/logo/generate")) {
    let raw = "";
    req.on("data", (chunk) => { raw += chunk; });
    req.on("end", () => {
      let payload = {};
      try { payload = JSON.parse(raw || "{}"); } catch (e) {
        send(res, 422, { code: 422, message: "请求参数不正确" }, "application/json; charset=utf-8");
        return;
      }
      const brand = String(payload.brand || "").trim();
      if (!brand) {
        send(res, 422, { code: 422, message: "请输入品牌名称" }, "application/json; charset=utf-8");
        return;
      }
      const item = {
        seed: Math.abs(brand.length * 97),
        style: "letter",
        styleLabel: "字母标",
        name: brand,
        svg: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><rect width="200" height="200" rx="32" fill="#1e3a8a"/><text x="100" y="112" text-anchor="middle" font-size="72" fill="#fff">${brand[0]}</text></svg>`
      };
      const history = readJson(historyFile, { records: [] });
      history.records = [{ brand, count: 1 }, ...(history.records || [])];
      fs.mkdirSync(path.dirname(historyFile), { recursive: true });
      fs.writeFileSync(historyFile, JSON.stringify(history, null, 2) + "\n");
      send(res, 200, { code: 0, message: "ok", data: { brand, items: Array(6).fill(item), history: history.records } }, "application/json; charset=utf-8");
    });
    return;
  }
  send(res, 404, { code: 404, message: "页面不存在" }, "application/json; charset=utf-8");
}).listen(process.env.PORT || 8080);
