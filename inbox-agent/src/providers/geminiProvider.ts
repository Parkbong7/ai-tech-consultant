import { GoogleGenAI, type GenerateContentConfig } from "@google/genai";

import { env } from "../config/env.js";
import {
  LLMConfigurationError,
  LLMProviderError,
  LLMTimeoutError,
  type LLMGenerateOptions,
  type LLMProvider,
} from "./modelProvider.js";

export interface GeminiGenerateParams {
  model: string;
  contents: string;
  config?: GenerateContentConfig;
}

export interface GeminiModelsClient {
  generateContent(params: GeminiGenerateParams): Promise<{ text?: string | null }>;
}

export interface GeminiProviderOptions {
  apiKey?: string;
  modelName?: string;
  defaultTimeoutMs?: number;
  modelsClient?: GeminiModelsClient;
}

function stripJsonCodeFence(raw: string): string {
  const trimmed = raw.trim();
  const match = /^```(?:json)?\s*([\s\S]*?)\s*```$/i.exec(trimmed);
  return match ? match[1].trim() : trimmed;
}

function sanitizeMessage(message: string, secret: string): string {
  if (!secret) {
    return message;
  }
  return message.split(secret).join("[REDACTED]");
}

/**
 * Google Gemini LLM provider backed by the official @google/genai SDK.
 */
export class GeminiProvider implements LLMProvider {
  readonly providerName = "gemini";
  readonly modelName: string;
  private readonly apiKey: string;
  private readonly defaultTimeoutMs: number;
  private readonly injectedModelsClient?: GeminiModelsClient;
  private sdkClient?: GoogleGenAI;

  constructor(options: GeminiProviderOptions = {}) {
    this.apiKey = options.apiKey ?? env.geminiApiKey;
    this.modelName = options.modelName ?? env.geminiModel;
    this.defaultTimeoutMs = options.defaultTimeoutMs ?? 15_000;
    this.injectedModelsClient = options.modelsClient;
  }

  private getModelsClient(): GeminiModelsClient {
    if (this.injectedModelsClient) {
      return this.injectedModelsClient;
    }
    if (!this.apiKey) {
      throw new LLMConfigurationError("GEMINI_API_KEY is not configured for GeminiProvider.");
    }
    if (!this.sdkClient) {
      this.sdkClient = new GoogleGenAI({ apiKey: this.apiKey });
    }
    return this.sdkClient.models;
  }

  async generateDraft(prompt: string, options: LLMGenerateOptions = {}): Promise<string> {
    const cleanedPrompt = prompt.trim();
    if (!cleanedPrompt) {
      throw new LLMProviderError("Prompt must not be empty.");
    }
    if (!this.injectedModelsClient && !this.apiKey) {
      throw new LLMConfigurationError("GEMINI_API_KEY is not configured for GeminiProvider.");
    }

    const timeoutMs = options.timeoutMs ?? this.defaultTimeoutMs;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    const timeoutPromise = new Promise<never>((_resolve, reject) => {
      timer = setTimeout(() => {
        const timeoutErr = new LLMTimeoutError(
          `Gemini request timed out after ${timeoutMs}ms (model=${this.modelName}).`,
        );
        controller.abort(timeoutErr);
        reject(timeoutErr);
      }, timeoutMs);
    });

    const config: GenerateContentConfig = {
      temperature: options.temperature ?? 0.2,
      abortSignal: controller.signal,
    };
    if (options.systemInstruction) {
      config.systemInstruction = options.systemInstruction;
    }
    if (options.responseMimeType) {
      config.responseMimeType = options.responseMimeType;
    }
    if (options.responseJsonSchema) {
      config.responseJsonSchema = options.responseJsonSchema;
    }

    try {
      const models = this.getModelsClient();
      const response = await Promise.race([
        models.generateContent({
          model: this.modelName,
          contents: cleanedPrompt,
          config,
        }),
        timeoutPromise,
      ]);

      const text = typeof response?.text === "string" ? response.text.trim() : "";
      if (!text) {
        throw new LLMProviderError(`Gemini returned an empty response (model=${this.modelName}).`);
      }
      return text;
    } catch (err) {
      if (err instanceof LLMProviderError) {
        throw err;
      }
      if (
        controller.signal.aborted ||
        (err instanceof Error && (err.name === "AbortError" || err.name === "TimeoutError"))
      ) {
        throw new LLMTimeoutError(
          `Gemini request timed out after ${timeoutMs}ms (model=${this.modelName}).`,
        );
      }
      const rawMessage = err instanceof Error ? err.message : String(err);
      const safeMessage = sanitizeMessage(rawMessage, this.apiKey);
      throw new LLMProviderError(
        `Gemini API request failed (model=${this.modelName}): ${safeMessage}`,
        { cause: err },
      );
    } finally {
      if (timer !== undefined) {
        clearTimeout(timer);
      }
    }
  }

  async generateJson<T>(
    prompt: string,
    options: Omit<LLMGenerateOptions, "responseMimeType"> = {},
  ): Promise<T> {
    const raw = await this.generateDraft(prompt, {
      ...options,
      responseMimeType: "application/json",
    });

    const normalized = stripJsonCodeFence(raw);
    try {
      return JSON.parse(normalized) as T;
    } catch (err) {
      throw new LLMProviderError(
        `Gemini returned invalid JSON (model=${this.modelName}): ${
          err instanceof Error ? err.message : String(err)
        }`,
        { cause: err },
      );
    }
  }
}
