import asyncio

from app.providers.llm.base import LLMProvider
from app.retrieval.retriever import SemanticRetriever
from app.schemas.chat import AskResponse, SourceCitation
from app.schemas.retrieval import RetrievedChunk

INSUFFICIENT_EVIDENCE_MESSAGE = (
    "The knowledge base does not contain enough information to answer this question "
    "based on the available documentation."
)

GROUNDED_SYSTEM_PROMPT = (
    "You are an AI Technical Consultant assistant. Answer the user's question ONLY using "
    "the retrieved documentation excerpts provided in the prompt. "
    "Do NOT invent product features, settings, UI labels, or URLs. "
    "If the retrieved evidence does not contain enough information to answer the question, "
    "state clearly that the knowledge base does not contain enough information. "
    "Reference supporting excerpts inline like [1], [2]."
)

_INSUFFICIENT_MARKERS = (
    "does not contain enough information",
    "not enough information",
    "insufficient information",
    "cannot answer from the provided",
)


def _format_excerpt(text: str, max_len: int = 400) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= max_len:
        return cleaned
    return cleaned[: max_len - 3].rstrip() + "..."


def _build_prompt(question: str, chunks: list[RetrievedChunk]) -> str:
    blocks = []
    for idx, chunk in enumerate(chunks, start=1):
        blocks.append(
            f"[{idx}] Title: {chunk.title}\n"
            f"URL: {chunk.source_url}\n"
            f"Excerpt: {chunk.text}"
        )
    evidence_section = "\n\n".join(blocks)
    return f"Retrieved Evidence:\n{evidence_section}\n\nQuestion: {question}"


class RAGChatbotService:
    """Orchestrates retrieval-grounded answer generation with strict source citations."""

    def __init__(
        self,
        *,
        retriever: SemanticRetriever,
        llm_provider: LLMProvider,
        min_relevance_score: float = 0.25,
        default_top_k: int = 5,
    ) -> None:
        self.retriever = retriever
        self.llm_provider = llm_provider
        self.min_relevance_score = min_relevance_score
        self.default_top_k = default_top_k

    async def ask(self, question: str, *, top_k: int | None = None) -> AskResponse:
        cleaned_question = question.strip()
        if not cleaned_question:
            raise ValueError("Question must not be empty.")

        effective_top_k = top_k if top_k is not None else self.default_top_k
        search_response = await asyncio.to_thread(
            self.retriever.search,
            cleaned_question,
            top_k=effective_top_k,
        )

        qualified_chunks = [
            chunk
            for chunk in search_response.results
            if chunk.score >= self.min_relevance_score
        ]

        if not qualified_chunks:
            return AskResponse(
                question=cleaned_question,
                answer=INSUFFICIENT_EVIDENCE_MESSAGE,
                grounded=False,
                insufficient_evidence=True,
                provider=self.llm_provider.provider_name,
                model=self.llm_provider.model_name,
                citations=[],
            )

        prompt = _build_prompt(cleaned_question, qualified_chunks)
        answer_text = (
            await self.llm_provider.generate(prompt, system_prompt=GROUNDED_SYSTEM_PROMPT)
        ).strip()

        lower_answer = answer_text.lower()
        llm_declined = any(marker in lower_answer for marker in _INSUFFICIENT_MARKERS)

        citations = (
            []
            if llm_declined
            else [
                SourceCitation(
                    chunk_id=chunk.chunk_id,
                    article_id=chunk.article_id,
                    title=chunk.title,
                    source_url=chunk.source_url,
                    supporting_excerpt=_format_excerpt(chunk.text),
                    relevance_score=chunk.score,
                )
                for chunk in qualified_chunks
            ]
        )

        return AskResponse(
            question=cleaned_question,
            answer=answer_text,
            grounded=not llm_declined,
            insufficient_evidence=llm_declined,
            provider=self.llm_provider.provider_name,
            model=self.llm_provider.model_name,
            citations=citations,
        )
