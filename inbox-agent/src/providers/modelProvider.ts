export class LLMProviderError extends Error {
  constructor(message: string, options?: { cause?: unknown }) {
    super(message, options);
    this.name = "LLMProviderError";
  }
}

export class LLMConfigurationError extends LLMProviderError {
  constructor(message: string) {
    super(message);
    this.name = "LLMConfigurationError";
  }
}

export class UnsupportedLLMProviderError extends LLMProviderError {
  constructor(providerName: string) {
    super(
      `LLM provider "${providerName}" is not implemented yet. Configure LLM_PROVIDER=gemini or LLM_PROVIDER=mock.`,
    );
    this.name = "UnsupportedLLMProviderError";
  }
}

export class LLMTimeoutError extends LLMProviderError {
  constructor(message: string) {
    super(message);
    this.name = "LLMTimeoutError";
  }
}

export interface LLMGenerateOptions {
  systemInstruction?: string;
  responseMimeType?: string;
  responseJsonSchema?: Record<string, unknown>;
  temperature?: number;
  timeoutMs?: number;
}

export interface LLMProvider {
  readonly providerName: string;
  readonly modelName: string;

  generateDraft(prompt: string, options?: LLMGenerateOptions): Promise<string>;
  generateJson<T>(
    prompt: string,
    options?: Omit<LLMGenerateOptions, "responseMimeType">,
  ): Promise<T>;
}
