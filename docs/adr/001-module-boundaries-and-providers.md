# ADR-001: Module Boundaries and Separated AI Providers

- **Status:** Accepted
- **Decision:** Keep Knowledge Brain (`8001`), Inbox Agent (`8002`), and Meeting-to-Scope (`8003`) as independent deployable services communicating strictly over HTTP REST. Separate LLM generation (`gemini` for development, `mock` for deterministic offline tests, `claude` placeholder ready for `ANTHROPIC_API_KEY`) from local embedding generation (`sentence-transformers/all-MiniLM-L6-v2` / `mock`) so retrieval operates locally without paid embedding APIs.
