#!/usr/bin/env node
// 官方 Coder 二进制没有静态资产覆盖入口时，用独立只读静态 overlay 服务替换
// 已构建的入口 JS/CSS；HTML/API/WS 仍由原 Coder 提供。不是网关 JS 字符串替换。
import http from "node:http";
import https from "node:https";
import fs from "node:fs";
import path from "node:path";

const upstream = new URL(process.env.CODER_UPSTREAM || "http://127.0.0.1:3000");
const overlay = path.resolve(process.env.OVERLAY_DIR || "out/assets");
const map = JSON.parse(fs.readFileSync(new URL("./overlay-map.json", import.meta.url), "utf8"));
const port = Number(process.env.PORT || 8088);
const request = upstream.protocol === "https:" ? https.request : http.request;
const MIME = { ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".map": "application/json", ".svg": "image/svg+xml", ".png": "image/png" };

function serveOverlay(url, res) {
  if (!url.pathname.startsWith("/assets/")) return false;
  const mapped = map[url.pathname] || path.basename(url.pathname);
  const file = path.join(overlay, mapped);
  if (!file.startsWith(overlay) || !fs.existsSync(file)) return false;
  const body = fs.readFileSync(file);
  res.writeHead(200, { "Content-Type": MIME[path.extname(file)] || "application/octet-stream", "Content-Length": body.length, "Cache-Control": "public, max-age=31536000, immutable" });
  res.end(body);
  return true;
}
function proxy(req, res) {
  const target = new URL(req.url, upstream);
  const headers = { ...req.headers, host: upstream.host };
  const options = { protocol: target.protocol, hostname: target.hostname, port: target.port, method: req.method, path: target.pathname + target.search, headers };
  if (target.protocol === "https:") options.rejectUnauthorized = process.env.CODER_TLS_INSECURE !== "true";
  const up = request(options, (ur) => {
    res.writeHead(ur.statusCode || 502, ur.headers);
    ur.pipe(res);
  });
  up.on("error", () => { if (!res.headersSent) res.writeHead(502); res.end(); });
  req.pipe(up);
}
const server = http.createServer((req, res) => {
  try {
    const url = new URL(req.url, `http://${req.headers.host || "localhost"}`);
    if ((req.method === "GET" || req.method === "HEAD") && serveOverlay(url, res)) return;
    proxy(req, res);
  } catch {
    res.writeHead(400); res.end();
  }
});
server.on("upgrade", (req, socket, head) => {
  const target = new URL(req.url, upstream);
  const options = { protocol: target.protocol, hostname: target.hostname, port: target.port, path: target.pathname + target.search, method: req.method, headers: { ...req.headers, host: upstream.host } };
  if (target.protocol === "https:") options.rejectUnauthorized = process.env.CODER_TLS_INSECURE !== "true";
  const up = request(options);
  up.on("upgrade", (ur, usocket, uhead) => {
    socket.write(`HTTP/1.1 101 Switching Protocols\r\n${Object.entries(ur.headers).map(([k, v]) => `${k}: ${v}`).join("\r\n")}\r\n\r\n`);
    if (uhead?.length) socket.write(uhead);
    usocket.pipe(socket); socket.pipe(usocket);
  });
  up.on("error", () => socket.destroy());
  up.end();
});
server.listen(port, "127.0.0.1", () => console.log(`coder portal-nav overlay on http://127.0.0.1:${port} -> ${upstream.origin}`));
