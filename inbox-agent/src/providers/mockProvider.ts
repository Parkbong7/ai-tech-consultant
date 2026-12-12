import {
  LLMProviderError,
  type LLMGenerateOptions,
  type LLMProvider,
} from "./modelProvider.js";

export interface MockLLMProviderOptions {
  modelName?: string;
  fixedResponse?: string;
}

export class MockLLMProvider implements LLMProvider {
  readonly providerName = "mock";
  readonly modelName: string;
  private readonly fixedResponse?: string;

  constructor(options: MockLLMProviderOptions = {}) {
    this.modelName = options.modelName ?? "mock-draft-v1";
    this.fixedResponse = options.fixedResponse;
  }

  async generateDraft(prompt: string, _options?: LLMGenerateOptions): Promise<string> {
    if (this.fixedResponse !== undefined) {
      return this.fixedResponse;
    }
    return `[mock-draft] ${prompt}`;
  }

  async generateJson<T>(
    prompt: string,
    options?: Omit<LLMGenerateOptions, "responseMimeType">,
  ): Promise<T> {
    const raw = await this.generateDraft(prompt, {
      ...options,
      responseMimeType: "application/json",
    });
    try {
      return JSON.parse(raw) as T;
    } catch (err) {
      throw new LLMProviderError(
        `MockLLMProvider returned invalid JSON: ${err instanceof Error ? err.message : String(err)}`,
        { cause: err },
      );
    }
  }
}
