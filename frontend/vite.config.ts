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

  const readFollowUpsPayload = (): { status: number; body: string } => {
    if (!fs.existsSync(scopeEvalFile)) {
      return { status: 404, body: JSON.stringify({ detail: "Follow-up samples dataset not found." }) };
    }
    const raw = JSON.parse(fs.readFileSync(scopeEvalFile, "utf-8")) as {
      cases?: Array<Record<string, unknown>>;
    };
    const followUps = (raw.cases ?? []).filter((c) => c.kind === "follow_up");
    return { status: 200, body: JSON.stringify({ followUps }) };
  };

  const readMeetingPayload = (): { status: number; body: string } => {
    if (!fs.existsSync(sampleMeetingFile)) {
      return { status: 404, body: JSON.stringify({ detail: "Sample meeting file not found." }) };
    }
    const raw = fs.readFileSync(sampleMeetingFile, "utf-8");
    return { status: 200, body: JSON.stringify({ meetings: JSON.parse(raw) }) };
  };

  const readEvalsPayload = (): { status: number; body: string } => {
    if (!fs.existsSync(resultsDir)) {
      return { status: 200, body: JSON.stringify({ runs: [] }) };
    }
    const files = fs
      .readdirSync(resultsDir)
      .filter((name) => name.endsWith(".json"))
      .sort()
      .reverse();

    const runs = files.map((fileName) => {
      const raw = fs.readFileSync(path.join(resultsDir, fileName), "utf-8");
      const parsed = JSON.parse(raw) as Record<string, unknown>;
      return { fileName, ...parsed };
    });
    return { status: 200, body: JSON.stringify({ runs }) };
  };

  const sendPayload = (res: ServerResponse, payload: { status: number; body: string }) => {
    res.writeHead(payload.status, { "Content-Type": "application/json" });
    res.end(payload.body);
  };

  const handler = (req: IncomingMessage, res: ServerResponse, next: () => void) => {
    const pathname = (req.url ?? "").split("?")[0];
    if (req.method !== "GET") {
      next();
      return;
    }
    try {
      if (pathname === "/__samples/followups" || pathname === "/static-data/sample-followups.json") {
        sendPayload(res, readFollowUpsPayload());
        return;
      }
      if (pathname === "/__samples/meeting" || pathname === "/static-data/sample-meeting.json") {
        sendPayload(res, readMeetingPayload());
        return;
      }
      if (pathname === "/__evals/summary" || pathname === "/static-data/evals-summary.json") {
        sendPayload(res, readEvalsPayload());
        return;
      }
      next();
    } catch (error) {
      res.writeHead(500, { "Content-Type": "application/json" });
      res.end(
        JSON.stringify({
          detail: error instanceof Error ? error.message : "Failed to load static data.",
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
    generateBundle() {
      const evals = readEvalsPayload();
      const meetings = readMeetingPayload();
      const followUps = readFollowUpsPayload();
      this.emitFile({
        type: "asset",
        fileName: "static-data/evals-summary.json",
        source: evals.body,
      });
      if (meetings.status === 200) {
        this.emitFile({
          type: "asset",
          fileName: "static-data/sample-meeting.json",
          source: meetings.body,
        });
      }
      if (followUps.status === 200) {
        this.emitFile({
          type: "asset",
          fileName: "static-data/sample-followups.json",
          source: followUps.body,
        });
      }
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
