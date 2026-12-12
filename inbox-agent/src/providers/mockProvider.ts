import type { LLMProvider } from "./modelProvider.js";

export class MockLLMProvider implements LLMProvider {
  async generateDraft(prompt: string): Promise<string> {
    return `[mock-draft] ${prompt}`;
  }
}
