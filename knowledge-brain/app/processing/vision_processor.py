"""Interface placeholder for interpreting screenshots and linking visual context to articles."""

from dataclasses import dataclass


@dataclass(frozen=True)
class VisualExtraction:
    image_id: str
    article_id: str
    source_url: str
    image_url: str
    summary: str


class VisionProcessor:
    """Interprets screenshots/diagrams and binds extracted metadata to the parent article."""

    async def interpret(
        self,
        *,
        image_id: str,
        article_id: str,
        source_url: str,
        image_url: str,
    ) -> VisualExtraction:
        raise NotImplementedError("Vision processing is not yet implemented.")
