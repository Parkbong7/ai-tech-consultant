import { env } from "../config/env.js";

export interface KnowledgeSearchResult {
  article_id: string;
  source_url: string;
  snippet: string;
  score: number;
}

/**
 * HTTP client stub for consuming the Knowledge Brain REST API.
 */
export class KnowledgeBrainClient {
  constructor(private readonly baseUrl: string = env.knowledgeBrainApiUrl) {}

  async health(): Promise<boolean> {
    const res = await fetch(`${this.baseUrl}/health`);
    return res.ok;
  }

  async search(_query: string): Promise<KnowledgeSearchResult[]> {
    throw new Error("Knowledge Brain search integration not yet implemented.");
  }
}
