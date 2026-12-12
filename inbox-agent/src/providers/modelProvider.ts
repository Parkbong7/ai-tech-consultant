export interface LLMProvider {
  generateDraft(prompt: string): Promise<string>;
}
