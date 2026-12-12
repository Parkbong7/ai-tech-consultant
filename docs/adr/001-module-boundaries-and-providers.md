# ADR-001: Module Boundaries and Separated AI Providers

- **Status:** Accepted
- **Decision:** Keep Knowledge Brain, Inbox Agent, and Meeting-to-Scope as independent deployable services communicating strictly over HTTP REST. Separate LLM generation (`mock` / `claude`) from embedding generation (`sentence-transformers` / `mock`) so retrieval and local development operate without external LLM API keys.
