import fs from "node:fs";
import path from "node:path";
import type { IncomingMessage, ServerResponse } from "node:http";
import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

function evalResultsPlugin(): Plugin {
  const resultsDir = path.resolve(__dirname, "../tests/evals/results");
  const sampleMeetingFile = path.resolve(
    __dirname,
    "../data/samples/meetings/sample_discovery_meeting.json",
  );
  const scopeEvalFile = path.resolve(
    __dirname,
    "../tests/evals/datasets/meeting_to_scope_eval.json",
  );

  const handler = (req: IncomingMessage, res: ServerResponse, next: () => void) => {
    if (req.url === "/__samples/followups" && req.method === "GET") {
      try {
        if (!fs.existsSync(scopeEvalFile)) {
          res.writeHead(404, { "Content-Type": "application/json" });
          res.end(JSON.stringify({ detail: "Follow-up samples dataset not found." }));
          return;
        }
        const raw = JSON.parse(fs.readFileSync(scopeEvalFile, "utf-8")) as {
          cases?: Array<Record<string, unknown>>;
        };
        const followUps = (raw.cases ?? []).filter((c) => c.kind === "follow_up");
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ followUps }));
      } catch (error) {
        res.writeHead(500, { "Content-Type": "application/json" });
        res.end(
          JSON.stringify({
            detail: error instanceof Error ? error.message : "Failed to load follow-up samples.",
          }),
        );
      }
      return;
    }

    if (req.url === "/__samples/meeting" && req.method === "GET") {
      try {
        if (!fs.existsSync(sampleMeetingFile)) {
          res.writeHead(404, { "Content-Type": "application/json" });
          res.end(JSON.stringify({ detail: "Sample meeting file not found." }));
          return;
        }
        const raw = fs.readFileSync(sampleMeetingFile, "utf-8");
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ meetings: JSON.parse(raw) }));
      } catch (error) {
        res.writeHead(500, { "Content-Type": "application/json" });
        res.end(
          JSON.stringify({
            detail: error instanceof Error ? error.message : "Failed to read sample meeting.",
          }),
        );
      }
      return;
    }

    if (req.url !== "/__evals/summary" || req.method !== "GET") {
      next();
      return;
    }

    try {
      if (!fs.existsSync(resultsDir)) {
        res.writeHead(200, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ runs: [] }));
        return;
      }

      const files = fs
        .readdirSync(resultsDir)
        .filter((name) => name.endsWith(".json"))
        .sort()
        .reverse();

      const runs = files.map((fileName) => {
        const raw = fs.readFileSync(path.join(resultsDir, fileName), "utf-8");
        const parsed = JSON.parse(raw) as Record<string, unknown>;
        return {
          fileName,
          ...parsed,
        };
      });

      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ runs }));
    } catch (error) {
      res.writeHead(500, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({
          detail: error instanceof Error ? error.message : "Failed to read evaluation artifacts.",
        }),
      );
    }
  };

  return {
    name: "eval-results-middleware",
    configureServer(server) {
      server.middlewares.use(handler);
    },
    configurePreviewServer(server) {
      server.middlewares.use(handler);
    },
  };
}

export default defineConfig({
  plugins: [react(), evalResultsPlugin()],
  server: {
    host: "0.0.0.0",
    port: 5173,
  },
});
