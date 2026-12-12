import http from "node:http";
import { env } from "./config/env.js";

const server = http.createServer((req, res) => {
  if (req.url === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ status: "ok", service: "inbox-agent" }));
    return;
  }
  res.writeHead(501, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ detail: "Inbox Agent endpoints not yet implemented." }));
});

server.listen(env.port, () => {
  console.log(`inbox-agent listening on :${env.port}`);
});
