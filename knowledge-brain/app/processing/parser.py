from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import hashlib
import re
from urllib.parse import urljoin

from lxml import etree, html as lxml_html

from app.schemas.article import ArticleHeading, ArticleListBlock


class ArticleExtractionError(RuntimeError):
    """Raised when an article HTML document cannot be parsed."""


class MissingContentError(ArticleExtractionError):
    """Raised when an article page yields no meaningful main content."""


_NOISE_TAGS = frozenset({"nav", "header", "footer", "aside", "script", "style", "noscript", "form", "iframe", "svg"})
_NOISE_ROLES = frozenset({"navigation", "banner", "contentinfo", "complementary", "search"})
_NOISE_TOKEN_RE = re.compile(
    r"(?:^|[-_])(nav|navbar|menu|footer|header|sidebar|breadcrumb|advert|advertisement|ads?|banner|cookie|voting|related[-_]?articles?|social|share)(?:$|[-_])",
    re.IGNORECASE,
)
_PROTECTED_TAGS = frozenset({"html", "body", "main", "article"})


@dataclass(frozen=True)
class RawExtractedImage:
    image_url: str
    alt_text: str
    caption: str | None = None


@dataclass(frozen=True)
class ExtractedArticleContent:
    title: str
    main_text: str
    headings: list[ArticleHeading]
    paragraphs: list[str]
    lists: list[ArticleListBlock]
    code_blocks: list[str]
    images: list[RawExtractedImage]
    html_last_modified: datetime | None = None


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _element_text(el: lxml_html.HtmlElement) -> str:
    return _clean_text(" ".join(el.itertext()))


def _parse_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(normalized)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(normalized)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _is_noise_element(el: lxml_html.HtmlElement) -> bool:
    tag = str(el.tag).lower()
    if tag in _PROTECTED_TAGS or el.get("id") == "article-body":
        return False
    if tag in _NOISE_TAGS:
        return True
    role = (el.get("role") or "").strip().lower()
    if role in _NOISE_ROLES:
        return True
    for attr in ("id", "class"):
        val = el.get(attr) or ""
        for token in val.split():
            if _NOISE_TOKEN_RE.search(token):
                return True
    return False


def _strip_noise(root: lxml_html.HtmlElement) -> None:
    to_remove: list[lxml_html.HtmlElement] = []
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if _is_noise_element(el):
            to_remove.append(el)
    for el in to_remove:
        parent = el.getparent()
        if parent is not None:
            parent.remove(el)


def _select_main_container(doc: lxml_html.HtmlElement) -> lxml_html.HtmlElement:
    for xpath_expr in (
        '//*[@id="article-body"]',
        "//article",
        "//main",
        '//*[@role="main"]',
        "//body",
    ):
        matches = doc.xpath(xpath_expr)
        if matches:
            return matches[0]
    return doc


def _extract_title(doc: lxml_html.HtmlElement) -> str:
    for h1 in doc.xpath("//h1"):
        text = _element_text(h1)
        if text:
            return text
    for title_el in doc.xpath("//title"):
        text = _element_text(title_el)
        if text:
            return text
    return ""


def _extract_last_modified(doc: lxml_html.HtmlElement) -> datetime | None:
    meta_selectors = (
        '//meta[@property="article:modified_time"]/@content',
        '//meta[@name="last-modified"]/@content',
        '//meta[@name="dcterms.modified"]/@content',
        "//time[@datetime]/@datetime",
    )
    for selector in meta_selectors:
        values = doc.xpath(selector)
        for val in values:
            parsed = _parse_datetime(str(val))
            if parsed is not None:
                return parsed
    return None


def compute_image_id(article_id: str, image_url: str) -> str:
    return hashlib.sha256(f"{article_id}:{image_url}".encode("utf-8")).hexdigest()[:16]


class ArticleHtmlParser:
    """Parses raw article HTML into structured content while stripping site chrome."""

    def parse(self, raw_bytes: bytes, *, source_url: str) -> ExtractedArticleContent:
        if not raw_bytes or not raw_bytes.strip():
            raise MissingContentError(f"Empty HTML document for {source_url}")

        decoded = raw_bytes.decode("utf-8", errors="replace")
        if "<" not in decoded or ">" not in decoded:
            raise ArticleExtractionError(f"Input for {source_url} does not contain valid HTML markup.")

        try:
            doc = lxml_html.fromstring(decoded)
        except (etree.ParserError, etree.XMLSyntaxError, ValueError) as exc:
            raise ArticleExtractionError(f"Malformed HTML for {source_url}: {exc}") from exc

        html_last_modified = _extract_last_modified(doc)
        _strip_noise(doc)

        title = _extract_title(doc)
        container = _select_main_container(doc)
        _strip_noise(container)

        # Preserve DOM order for headings across levels
        ordered_headings: list[ArticleHeading] = []
        for el in container.xpath(".//h1 | .//h2 | .//h3 | .//h4 | .//h5 | .//h6"):
            text = _element_text(el)
            if text:
                ordered_headings.append(ArticleHeading(level=int(el.tag[1]), text=text))

        paragraphs: list[str] = []
        for el in container.xpath(".//p"):
            text = _element_text(el)
            if text:
                paragraphs.append(text)

        lists: list[ArticleListBlock] = []
        for el in container.xpath(".//ul | .//ol"):
            items = [_element_text(li) for li in el.xpath("./li")]
            items = [item for item in items if item]
            if items:
                lists.append(ArticleListBlock(ordered=el.tag.lower() == "ol", items=items))

        code_blocks: list[str] = []
        for el in container.xpath(".//pre"):
            code_text = el.text_content().strip("\r\n")
            if code_text.strip():
                code_blocks.append(code_text)

        images: list[RawExtractedImage] = []
        seen_image_urls: set[str] = set()
        for img in container.xpath(".//img"):
            raw_src = (img.get("src") or img.get("data-src") or "").strip()
            if not raw_src:
                continue
            resolved_src = raw_src if raw_src.startswith("data:") else urljoin(source_url, raw_src)
            if resolved_src in seen_image_urls:
                continue
            seen_image_urls.add(resolved_src)
            alt_text = _clean_text(img.get("alt") or "")
            caption: str | None = None
            parent = img.getparent()
            while parent is not None and parent is not container:
                if str(parent.tag).lower() == "figure":
                    captions = parent.xpath("./figcaption")
                    if captions:
                        cap_text = _clean_text(captions[0].text_content())
                        caption = cap_text or None
                    break
                parent = parent.getparent()
            images.append(
                RawExtractedImage(
                    image_url=resolved_src,
                    alt_text=alt_text,
                    caption=caption,
                )
            )

        main_text = _element_text(container)
        if not main_text:
            raise MissingContentError(f"No main article content found in {source_url}")

        if not title:
            title = ordered_headings[0].text if ordered_headings else source_url

        return ExtractedArticleContent(
            title=title,
            main_text=main_text,
            headings=ordered_headings,
            paragraphs=paragraphs,
            lists=lists,
            code_blocks=code_blocks,
            images=images,
            html_last_modified=html_last_modified,
        )
