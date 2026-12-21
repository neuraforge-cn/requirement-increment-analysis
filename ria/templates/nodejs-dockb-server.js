// Doc KB BS server. Node.js standard library only, no node_modules.
const http = require("http");
const fs = require("fs");
const path = require("path");

const root = path.resolve(__dirname, "..");
const appFile = path.join(root, "index.html");
const dataFile = path.join(root, "data", "workspace.json");
const today = new Date().toISOString().slice(0, 10);

function seedWorkspace() {
  return {
    docs: [{
      id: "DOC-01", type: "流程", title: "需求管理与原型设计概述", owner: "产品组",
      desc: "说明单仓库多项目管理台的定位、闭环步骤与原型组织方式。",
      updatedAt: "2026-12-19", kb: ["KB-01"], sections: ["定位", "闭环步骤"],
      body: "定位：单仓库维护多个业务项目原型。\n闭环步骤：登记原始需求、记录改造前基线、改造原型、回填全面理解。\n原始需求须逐字保留。",
      suggestions: [], status: "fresh"
    }],
    kb: [{
      id: "KB-01", cat: "需求闭环", title: "增量需求两段式记录",
      points: "原始需求原文不改写；改造前记录基线快照；改造后沉淀全面理解与边界。",
      requiredSections: ["角色分工"], requiredTerms: ["原始需求"], forbiddenTerms: [], canonical: {}, appliesToTypes: ["流程", "需求"]
    }],
    history: [],
    lastScanAt: ""
  };
}
function saveWorkspace(workspace) {
  fs.mkdirSync(path.dirname(dataFile), { recursive: true });
  fs.writeFileSync(dataFile, JSON.stringify(workspace, null, 2) + "\n");
  return workspace;
}
function loadWorkspace() {
  try { return JSON.parse(fs.readFileSync(dataFile, "utf8")); } catch (e) { return saveWorkspace(seedWorkspace()); }
}
function nextId(prefix, items) {
  const numbers = (items || []).map(item => {
    const matched = String(item.id || "").match(new RegExp("^" + prefix + "-(\\d+)$"));
    return matched ? Number(matched[1]) : 0;
  });
  return prefix + "-" + String(Math.max(0, ...numbers) + 1).padStart(2, "0");
}
function scanDoc(doc, kbItems) {
  const suggestions = [];
  const body = String(doc.body || "");
  const sections = new Set(doc.sections || []);
  const linked = new Set(doc.kb || []);
  (kbItems || []).forEach(kb => {
    const applies = kb.appliesToTypes || [];
    if (applies.length && !applies.includes(doc.type)) return;
    (kb.requiredSections || []).forEach(section => {
      if (!sections.has(section)) suggestions.push({ title: "补充章节：" + section, desc: "按知识「" + kb.title + "」补齐章节 " + section + "。", patch: { sections: [...sections, section] } });
    });
    (kb.requiredTerms || []).forEach(term => {
      if (!body.includes(term)) suggestions.push({ title: "补齐术语：" + term, desc: "正文缺少必备术语 " + term + "。", patch: { body: body + "\n" + term } });
    });
    if (kb.id && !linked.has(kb.id)) suggestions.push({ title: "补齐关联：" + kb.title, desc: "文档尚未关联对应知识条目。", patch: { kb: [...linked, kb.id] } });
  });
  doc.suggestions = suggestions;
  doc.status = suggestions.length ? "review" : "fresh";
}
function scanAll(workspace) {
  (workspace.docs || []).forEach(doc => scanDoc(doc, workspace.kb || []));
  workspace.lastScanAt = today;
  workspace.history = [{ at: today, action: "扫描", detail: "按知识库扫描优化" }, ...(workspace.history || [])];
  return saveWorkspace(workspace);
}
function send(res, status, payload, type) {
  const body = Buffer.from(typeof payload === "string" ? payload : JSON.stringify(payload));
  res.writeHead(status, { "Content-Type": type, "Content-Length": body.length });
  res.end(body);
}
function readBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", chunk => { raw += chunk; });
    req.on("end", () => {
      try { resolve(JSON.parse(raw || "{}")); } catch (e) { reject(e); }
    });
  });
}

http.createServer(async (req, res) => {
  const url = req.url.split("?")[0];
  if (req.method === "GET" && ["/", "/index.html", "/develop", "/develop/", "/app", "/app/"].includes(url)) {
    send(res, 200, fs.readFileSync(appFile, "utf8"), "text/html; charset=utf-8");
    return;
  }
  if (req.method === "GET" && url.endsWith("/api/dockb/workspace")) {
    send(res, 200, { code: 0, message: "ok", data: loadWorkspace() }, "application/json; charset=utf-8");
    return;
  }
  try {
    const workspace = loadWorkspace();
    if (req.method === "POST" && url.endsWith("/api/dockb/scan")) {
      send(res, 200, { code: 0, message: "ok", data: scanAll(workspace) }, "application/json; charset=utf-8");
      return;
    }
    if (req.method === "POST" && url.endsWith("/api/dockb/adopt")) {
      const payload = await readBody(req);
      const target = (workspace.docs || []).find(item => item.id === payload.docId);
      if (!target) { send(res, 404, { code: 404, message: "文档不存在" }, "application/json; charset=utf-8"); return; }
      const suggestion = (target.suggestions || []).find(item => item.title === payload.title);
      if (!suggestion) { send(res, 404, { code: 404, message: "建议不存在" }, "application/json; charset=utf-8"); return; }
      Object.assign(target, suggestion.patch || {});
      scanDoc(target, workspace.kb || []);
      workspace.history = [{ at: today, action: "采纳", detail: target.title + "：" + payload.title }, ...(workspace.history || [])];
      send(res, 200, { code: 0, message: "ok", data: saveWorkspace(workspace) }, "application/json; charset=utf-8");
      return;
    }
    if (req.method === "POST" && url.endsWith("/api/dockb/docs")) {
      const payload = await readBody(req);
      const title = String(payload.title || "").trim();
      const docType = String(payload.type || "").trim();
      if (!title) { send(res, 422, { code: 422, message: "请输入文档名称" }, "application/json; charset=utf-8"); return; }
      if (!docType) { send(res, 422, { code: 422, message: "请选择类型" }, "application/json; charset=utf-8"); return; }
      workspace.docs = [...(workspace.docs || []), { id: nextId("DOC", workspace.docs), type: docType, title, owner: payload.owner || "研发效能组", desc: String(payload.desc || "").trim(), updatedAt: today, kb: Array.isArray(payload.kb) ? payload.kb : [], sections: [], body: String(payload.body || "").trim(), suggestions: [], status: "review" }];
      send(res, 200, { code: 0, message: "ok", data: scanAll(workspace) }, "application/json; charset=utf-8");
      return;
    }
    if (req.method === "POST" && url.endsWith("/api/dockb/kb/update")) {
      const payload = await readBody(req);
      const target = (workspace.kb || []).find(item => item.id === payload.id);
      if (!target) { send(res, 404, { code: 404, message: "知识条目不存在" }, "application/json; charset=utf-8"); return; }
      const title = String(payload.title || "").trim();
      if (!title) { send(res, 422, { code: 422, message: "请输入知识标题" }, "application/json; charset=utf-8"); return; }
      Object.assign(target, { title, cat: String(payload.cat || "").trim() || target.cat, points: String(payload.points || "").trim(), requiredSections: Array.isArray(payload.requiredSections) ? payload.requiredSections : [], requiredTerms: Array.isArray(payload.requiredTerms) ? payload.requiredTerms : [], forbiddenTerms: Array.isArray(payload.forbiddenTerms) ? payload.forbiddenTerms : [], appliesToTypes: Array.isArray(payload.appliesToTypes) ? payload.appliesToTypes : [] });
      workspace.history = [{ at: today, action: "编辑知识", detail: payload.id + " " + title }, ...(workspace.history || [])];
      send(res, 200, { code: 0, message: "ok", data: scanAll(workspace) }, "application/json; charset=utf-8");
      return;
    }
    if (req.method === "POST" && url.endsWith("/api/dockb/kb/delete")) {
      const payload = await readBody(req);
      const target = (workspace.kb || []).find(item => item.id === payload.id);
      if (!target) { send(res, 404, { code: 404, message: "知识条目不存在" }, "application/json; charset=utf-8"); return; }
      workspace.kb = (workspace.kb || []).filter(item => item.id !== payload.id);
      (workspace.docs || []).forEach(doc => { doc.kb = (doc.kb || []).filter(id => id !== payload.id); });
      workspace.history = [{ at: today, action: "删除知识", detail: payload.id + " " + target.title }, ...(workspace.history || [])];
      send(res, 200, { code: 0, message: "ok", data: scanAll(workspace) }, "application/json; charset=utf-8");
      return;
    }
    if (req.method === "POST" && url.endsWith("/api/dockb/kb")) {
      const payload = await readBody(req);
      const title = String(payload.title || "").trim();
      if (!title) { send(res, 422, { code: 422, message: "请输入知识标题" }, "application/json; charset=utf-8"); return; }
      workspace.kb = [...(workspace.kb || []), { id: nextId("KB", workspace.kb), cat: String(payload.cat || "").trim() || "协同规范", title, points: String(payload.points || "").trim(), requiredSections: Array.isArray(payload.requiredSections) ? payload.requiredSections : [], requiredTerms: Array.isArray(payload.requiredTerms) ? payload.requiredTerms : [], forbiddenTerms: Array.isArray(payload.forbiddenTerms) ? payload.forbiddenTerms : [], canonical: {}, appliesToTypes: Array.isArray(payload.appliesToTypes) ? payload.appliesToTypes : [] }];
      send(res, 200, { code: 0, message: "ok", data: scanAll(workspace) }, "application/json; charset=utf-8");
      return;
    }
  } catch (e) {
    send(res, 422, { code: 422, message: "请求参数不正确" }, "application/json; charset=utf-8");
    return;
  }
  send(res, 404, { code: 404, message: "页面不存在" }, "application/json; charset=utf-8");
}).listen(process.env.PORT || 8080);
