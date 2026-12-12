import { env, type InboxAgentEnv } from "../config/env.js";
import { GeminiProvider } from "./geminiProvider.js";
import { MockLLMProvider } from "./mockProvider.js";
import { UnsupportedLLMProviderError, type LLMProvider } from "./modelProvider.js";

/**
 * Selects the configured LLM provider without silently substituting unimplemented providers.
 */
export function createLLMProvider(appEnv: InboxAgentEnv = env): LLMProvider {
  switch (appEnv.llmProvider) {
    case "mock":
      return new MockLLMProvider();
    case "gemini":
      return new GeminiProvider({
        apiKey: appEnv.geminiApiKey,
        modelName: appEnv.geminiModel,
      });
    case "claude":
      throw new UnsupportedLLMProviderError("claude");
    default:
      throw new UnsupportedLLMProviderError(String(appEnv.llmProvider));
  }
}
