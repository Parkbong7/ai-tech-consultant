from dataclasses import dataclass
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from app.ingestion.retry import RetryConfig, retry_async


class RobotsFetchError(RuntimeError):
    """Raised when robots.txt cannot be fetched due to transport or server error."""


@dataclass(frozen=True)
class RobotsPolicy:
    origin: str
    parser: RobotFileParser
    crawl_delay_seconds: float | None = None

    def can_fetch(self, user_agent: str, url: str) -> bool:
        return self.parser.can_fetch(user_agent, url)


def _extract_origin(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def _parse_crawl_delay_fallback(lines: list[str], user_agent: str) -> float | None:
    """Parse fractional or integer Crawl-delay values when stdlib RobotFileParser ignores floats."""
    ua_lower = user_agent.lower()
    in_matching_block = False
    matched_specific = False
    wildcard_delay: float | None = None
    specific_delay: float | None = None

    for raw_line in lines:
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, val = [part.strip() for part in line.split(":", 1)]
        key_lower = key.lower()
        if key_lower == "user-agent":
            agent_val = val.lower()
            if agent_val == "*":
                in_matching_block = True
                matched_specific = False
            elif agent_val and agent_val in ua_lower:
                in_matching_block = True
                matched_specific = True
            else:
                in_matching_block = False
                matched_specific = False
        elif key_lower == "crawl-delay" and in_matching_block:
            try:
                parsed = float(val)
                if matched_specific:
                    specific_delay = parsed
                else:
                    wildcard_delay = parsed
            except ValueError:
                continue

    return specific_delay if specific_delay is not None else wildcard_delay


class RobotsChecker:
    """Fetches, caches, and evaluates robots.txt directives asynchronously via httpx."""

    def __init__(
        self,
        *,
        user_agent: str,
        timeout_seconds: float = 15.0,
        retry_config: RetryConfig | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.retry_config = retry_config or RetryConfig()
        self.transport = transport
        self._cache: dict[str, RobotsPolicy] = {}

    async def get_policy(self, url: str) -> RobotsPolicy:
        origin = _extract_origin(url)
        if origin in self._cache:
            return self._cache[origin]

        robots_url = f"{origin}/robots.txt"
        parser = RobotFileParser()
        parser.set_url(robots_url)

        async def _fetch_robots() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=self.transport,
                timeout=httpx.Timeout(self.timeout_seconds),
                follow_redirects=True,
                headers={"User-Agent": self.user_agent},
            ) as client:
                response = await client.get(robots_url)
                if response.status_code >= 500 or response.status_code == 429:
                    response.raise_for_status()
                return response

        try:
            response = await retry_async(_fetch_robots, config=self.retry_config)
        except Exception as exc:
            raise RobotsFetchError(f"Failed to fetch robots.txt from {robots_url}: {exc}") from exc

        if response.status_code in (401, 403):
            parser.disallow_all = True
            crawl_delay = None
        elif response.status_code >= 400:
            parser.allow_all = True
            crawl_delay = None
        else:
            lines = response.text.splitlines()
            parser.parse(lines)
            raw_delay = parser.crawl_delay(self.user_agent)
            crawl_delay = (
                float(raw_delay)
                if raw_delay is not None
                else _parse_crawl_delay_fallback(lines, self.user_agent)
            )

        policy = RobotsPolicy(origin=origin, parser=parser, crawl_delay_seconds=crawl_delay)
        self._cache[origin] = policy
        return policy

    async def can_fetch(self, url: str) -> bool:
        policy = await self.get_policy(url)
        return policy.can_fetch(self.user_agent, url)

    async def get_crawl_delay(self, url: str) -> float | None:
        policy = await self.get_policy(url)
        return policy.crawl_delay_seconds
