import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

export type LLMProviderName = "mock" | "gemini" | "claude";

export interface InboxAgentEnv {
  port: number;
  knowledgeBrainApiUrl: string;
  llmProvider: LLMProviderName;
  geminiApiKey: string;
  geminiModel: string;
  inboxFeedbackFile: string;
  sampleEmailsFile: string;
}

const VALID_PROVIDERS = new Set<LLMProviderName>(["mock", "gemini", "claude"]);
export const DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite";

function stripQuotes(value: string): string {
  const trimmed = value.trim();
  if (
    trimmed.length >= 2 &&
    ((trimmed.startsWith('"') && trimmed.endsWith('"')) ||
      (trimmed.startsWith("'") && trimmed.endsWith("'")))
  ) {
    return trimmed.slice(1, -1);
  }
  return trimmed;
}

/**
 * Loads KEY=VALUE pairs from an existing .env file into targetEnv without overwriting
 * variables that are already defined.
 */
export function loadDotEnvFile(
  envPath: string,
  targetEnv: Record<string, string | undefined> = process.env,
): boolean {
  if (!fs.existsSync(envPath)) {
    return false;
  }
  const content = fs.readFileSync(envPath, "utf-8");
  for (const rawLine of content.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) {
      continue;
    }
    const normalized = line.startsWith("export ") ? line.slice(7).trim() : line;
    const eqIndex = normalized.indexOf("=");
    if (eqIndex <= 0) {
      continue;
    }
    const key = normalized.slice(0, eqIndex).trim();
    const rawValue = normalized.slice(eqIndex + 1);
    if (!key || targetEnv[key] !== undefined) {
      continue;
    }
    targetEnv[key] = stripQuotes(rawValue);
  }
  return true;
}

function resolveRootEnvCandidates(): string[] {
  const currentDir = path.dirname(fileURLToPath(import.meta.url));
  return [
    path.resolve(process.cwd(), ".env"),
    path.resolve(process.cwd(), "..", ".env"),
    path.resolve(currentDir, "..", "..", "..", ".env"),
  ];
}

function resolveDefaultFeedbackFile(): string {
  const currentDir = path.dirname(fileURLToPath(import.meta.url));
  return path.resolve(currentDir, "..", "..", "..", "data", "sync", "inbox_feedback.json");
}

function resolveDefaultSampleEmailsFile(): string {
  const currentDir = path.dirname(fileURLToPath(import.meta.url));
  return path.resolve(
    currentDir,
    "..",
    "..",
    "..",
    "data",
    "samples",
    "emails",
    "sample_emails.json",
  );
}

export function loadEnv(
  sourceEnv: Record<string, string | undefined> = process.env,
  options: { loadRootDotEnv?: boolean } = {},
): InboxAgentEnv {
  const { loadRootDotEnv = true } = options;
  if (loadRootDotEnv) {
    for (const candidate of resolveRootEnvCandidates()) {
      if (loadDotEnvFile(candidate, sourceEnv)) {
        break;
      }
    }
  }

  const rawPort = Number(sourceEnv.PORT ?? sourceEnv.INBOX_AGENT_PORT ?? 8002);
  const port = Number.isFinite(rawPort) && rawPort > 0 ? rawPort : 8002;

  const rawProvider = (sourceEnv.LLM_PROVIDER ?? "gemini").trim().toLowerCase();
  const llmProvider: LLMProviderName = VALID_PROVIDERS.has(rawProvider as LLMProviderName)
    ? (rawProvider as LLMProviderName)
    : "gemini";

  return {
    port,
    knowledgeBrainApiUrl: (sourceEnv.KNOWLEDGE_BRAIN_API_URL ?? "http://localhost:8001").replace(
      /\/+$/,
      "",
    ),
    llmProvider,
    geminiApiKey: sourceEnv.GEMINI_API_KEY ?? sourceEnv.GOOGLE_API_KEY ?? "",
    geminiModel: (sourceEnv.GEMINI_MODEL ?? DEFAULT_GEMINI_MODEL).trim() || DEFAULT_GEMINI_MODEL,
    inboxFeedbackFile:
      (sourceEnv.INBOX_FEEDBACK_FILE ?? "").trim() || resolveDefaultFeedbackFile(),
    sampleEmailsFile:
      (sourceEnv.INBOX_SAMPLE_EMAILS_FILE ?? "").trim() || resolveDefaultSampleEmailsFile(),
  };
}

export const env: InboxAgentEnv = loadEnv();
