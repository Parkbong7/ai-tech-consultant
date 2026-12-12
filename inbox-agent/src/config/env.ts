export interface InboxAgentEnv {
  port: number;
  knowledgeBrainApiUrl: string;
  llmProvider: "mock" | "claude";
}

export const env: InboxAgentEnv = {
  port: Number(process.env.INBOX_AGENT_PORT ?? 8002),
  knowledgeBrainApiUrl: process.env.KNOWLEDGE_BRAIN_API_URL ?? "http://localhost:8001",
  llmProvider: (process.env.LLM_PROVIDER as "mock" | "claude") ?? "mock",
};
