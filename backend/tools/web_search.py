"""Multi-tier live web search cascade, intent router & clean webpage extractor.

Modeled after the proven ``qwen-chat`` search router:
1. ``should_perform_web_search(query)`` deterministically detects queries that
   need live internet data (news, weather, prices, scores, latest releases,
   2025/2026 facts — in English, Hindi, Marathi, and Telugu).
2. ``search_web_cascade(query)`` tries:
   - Serper.dev (Google Search API, if keyring key configured)
   - Tavily AI Search (if keyring key configured)
   - Key-free ``ddgs`` (bing → yahoo → brave → auto)
   - Key-free ``html.duckduckgo.com`` direct fallback
3. Safety rails: ``open_url`` / ``fetch_webpage`` allow ONLY ``http://`` and
   ``https://`` schemes (blocking ``javascript:``, ``file:``, ``data:``, etc.).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time
import webbrowser
from typing import Any, Literal
from urllib.parse import parse_qs, unquote, urlparse

import httpx
from pydantic import BaseModel, Field

from backend.system.secrets import get_vault
from backend.tools.registry import ToolDefinition, ToolRegistry

# 90-second in-memory TTL cache prevents duplicate Serper/Tavily quota burn & saves ~2s
_SEARCH_CACHE: dict[tuple[str, int], tuple[float, dict[str, Any]]] = {}
_SEARCH_CACHE_TTL_SEC = 90.0


def _cache_get(clean_q: str, max_results: int) -> dict[str, Any] | None:
    key = (clean_q.lower(), max_results)
    hit = _SEARCH_CACHE.get(key)
    if hit is None:
        return None
    exp, payload = hit
    if time.monotonic() >= exp:
        _SEARCH_CACHE.pop(key, None)
        return None
    return {**payload, "cached": True}


def _cache_put(clean_q: str, max_results: int, payload: dict[str, Any]) -> None:
    if payload.get("count", 0) <= 0:
        return
    if len(_SEARCH_CACHE) > 64:
        now = time.monotonic()
        for k, (exp, _) in list(_SEARCH_CACHE.items()):
            if exp <= now:
                _SEARCH_CACHE.pop(k, None)
    _SEARCH_CACHE[(clean_q.lower(), max_results)] = (time.monotonic() + _SEARCH_CACHE_TTL_SEC, payload)

_GREETINGS = frozenset(
    {
        "hi",
        "hello",
        "hey",
        "sup",
        "yo",
        "good morning",
        "good afternoon",
        "good evening",
        "how are you",
        "what's up",
        "whats up",
        "who are you",
        "what can you do",
        "test",
        "ping",
        "ok",
        "okay",
        "cool",
        "thanks",
        "thank you",
        "bye",
        "goodbye",
        "help",
        "tell me a joke",
    }
)

_SEARCH_TRIGGERS = (
    "search",
    "look up",
    "google",
    "find out",
    "browse",
    "check online",
    "latest",
    "recent",
    "today's news",
    "todays news",
    "yesterday",
    "current",
    "breaking",
    "news",
    "update",
    "updates",
    "headline",
    "headlines",
    "price",
    "cost of",
    "who won",
    "score",
    "match",
    "weather",
    "temperature",
    "forecast",
    "stock",
    "market",
    "nifty",
    "sensex",
    "bitcoin",
    "crypto",
    "exchange rate",
    "release date",
    "changelog",
    "new features",
    "version of",
    "2025",
    "2026",
    "who is the current",
    "right now",
    # Hindi / Marathi / Telugu live-info triggers
    "ताज़ा",
    "ताजा",
    "खबर",
    "खबरें",
    "समाचार",
    "मौसम",
    "भाव",
    "कीमत",
    "बातमी",
    "बातम्या",
    "हवामान",
    "వార్త",
    "వార్తలు",
    "వాతావరణం",
    "ధర",
    "తాజా",
    "సెర్చ్",
    "सर्च",
    "शोध",
)

_FILLER_PREFIX_RE = re.compile(
    r"^\s*(?:(?:hey|ok|okay|hi|mama|baba|please|can you|could you|tell me|give me|show me|find me|what(?:'s| is| are)\s+the|check)[\s,]+)+",
    re.IGNORECASE,
)


def should_perform_web_search(query: str) -> bool:
    """Deterministically decide whether a prompt needs live web grounding."""
    if not query or not isinstance(query, str):
        return False
    clean = query.strip().lower().strip(".,!?")
    if not clean or len(clean) <= 3 or clean in _GREETINGS:
        return False
    return any(kw in clean for kw in _SEARCH_TRIGGERS)


def clean_search_query(raw: str) -> str:
    """Strip conversational wake/filler prefixes for crisp search engine queries."""
    cleaned = _FILLER_PREFIX_RE.sub("", raw.strip()).strip(" .,!?")
    return cleaned if len(cleaned) >= 3 else raw.strip()


class WebSearchArgs(BaseModel):
    query: str = Field(..., min_length=2, max_length=240, description="Search query for latest web information")
    max_results: int = Field(default=5, ge=1, le=8)


class FetchWebpageArgs(BaseModel):
    url: str = Field(..., min_length=8, max_length=512, description="HTTP/HTTPS URL to read")
    max_chars: int = Field(default=2400, ge=200, le=5000)


class OpenUrlArgs(BaseModel):
    url: str = Field(..., min_length=4, max_length=512, description="HTTP/HTTPS URL to open in browser")
    browser: Literal["default", "chrome", "edge"] = Field(
        default="default",
        description="Optional browser target: 'default', 'chrome', or 'edge'",
    )


def _validate_http_url(raw: str) -> str:
    candidate = raw.strip()
    scheme_match = re.match(r"^([a-zA-Z][a-zA-Z0-9+.-]*):", candidate)
    if scheme_match and scheme_match.group(1).lower() not in ("http", "https"):
        raise ValueError(f"Only http:// and https:// URLs are allowed (got '{raw}').")
    if "://" not in candidate:
        candidate = f"https://{candidate}"
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Only http:// and https:// URLs are allowed (got '{raw}').")
    return candidate


def _try_serper(query: str, max_results: int, api_key: str) -> list[dict[str, str]]:
    with httpx.Client(timeout=3.5) as client:
        resp = client.post(
            "https://google.serper.dev/search",
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            json={"q": query, "num": max_results},
        )
        resp.raise_for_status()
        data = resp.json()
    out: list[dict[str, str]] = []
    for item in (data.get("organic") or [])[:max_results]:
        title = str(item.get("title") or "").strip()
        body = str(item.get("snippet") or "").strip()
        href = str(item.get("link") or "").strip()
        if title or body:
            out.append({"title": title[:160], "snippet": body[:360], "url": href[:320]})
    return out


def _try_tavily(query: str, max_results: int, api_key: str) -> list[dict[str, str]]:
    with httpx.Client(timeout=3.5) as client:
        resp = client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": api_key,
                "query": query,
                "search_depth": "basic",
                "max_results": max_results,
            },
        )
        resp.raise_for_status()
        data = resp.json()
    out: list[dict[str, str]] = []
    for item in (data.get("results") or [])[:max_results]:
        title = str(item.get("title") or "").strip()
        body = str(item.get("content") or "").strip()
        href = str(item.get("url") or "").strip()
        if title or body:
            out.append({"title": title[:160], "snippet": body[:360], "url": href[:320]})
    return out


def _try_ddg_html(query: str, max_results: int) -> list[dict[str, str]]:
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml",
    }
    with httpx.Client(timeout=3.5, follow_redirects=True) as client:
        resp = client.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers=headers,
        )
        resp.raise_for_status()
        html = resp.text

    out: list[dict[str, str]] = []
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        for block in soup.select(".result")[:max_results]:
            a_tag = block.select_one("a.result__a")
            snip_tag = block.select_one(".result__snippet")
            title = a_tag.get_text(" ", strip=True) if a_tag else ""
            snippet = snip_tag.get_text(" ", strip=True) if snip_tag else ""
            href = str(a_tag.get("href") or "") if a_tag else ""
            if "uddg=" in href:
                qs = parse_qs(urlparse(href).query)
                if qs.get("uddg"):
                    href = unquote(qs["uddg"][0])
            if title or snippet:
                out.append({"title": title[:160], "snippet": snippet[:360], "url": href[:320]})
    except ImportError:
        pass
    return out


_NEWS_QUERY_RE = re.compile(
    r"\b(news|headlines?|breaking|latest updates?|current affairs|today'?s news)\b|खबर|खबरें|समाचार|बातमी|बातम्या|వార్త|వార్తలు",
    re.IGNORECASE,
)


def is_news_query(query: str) -> bool:
    """Return True when the user asks specifically for news/breaking headlines."""
    return bool(query and _NEWS_QUERY_RE.search(query))


def _try_ddgs_news(query: str, max_results: int) -> list[dict[str, str]]:
    from ddgs import DDGS

    out: list[dict[str, str]] = []
    with DDGS() as ddgs:
        raw = ddgs.news(query, max_results=max_results)
    for item in raw or []:
        title = str(item.get("title") or "").strip()
        body = str(item.get("body") or item.get("excerpt") or "").strip()
        source = str(item.get("source") or "").strip()
        date_str = str(item.get("date") or "").strip()[:10]
        href = str(item.get("url") or item.get("href") or "").strip()
        if title:
            meta = " · ".join(p for p in (source, date_str) if p)
            snippet = f"[{meta}] {body}" if meta and body else (meta or body)
            out.append({"title": title[:180], "snippet": snippet[:340], "url": href[:320]})
    return out


def search_web_cascade(query: str, max_results: int = 5) -> dict[str, Any]:
    """Multi-tier search cascade with 90s TTL cache (API keys optional, free fallback)."""
    clean_q = clean_search_query(query)
    cached = _cache_get(clean_q, max_results)
    if cached is not None:
        return cached
    vault = get_vault()
    results: list[dict[str, str]] = []
    provider_used = "none"
    errors: list[str] = []
    wants_news = is_news_query(query)

    # 1. Serper.dev (Google Search API) if key saved in Windows Credential Manager
    serper_key = vault.get_search_key("serper")
    if serper_key:
        try:
            if wants_news:
                with httpx.Client(timeout=3.5) as client:
                    resp = client.post(
                        "https://google.serper.dev/news",
                        headers={"X-API-KEY": serper_key, "Content-Type": "application/json"},
                        json={"q": clean_q, "num": max_results},
                    )
                    resp.raise_for_status()
                    data = resp.json()
                for item in (data.get("news") or [])[:max_results]:
                    title = str(item.get("title") or "").strip()
                    snip = str(item.get("snippet") or "").strip()
                    src = str(item.get("source") or "").strip()
                    dt = str(item.get("date") or "").strip()
                    meta = " · ".join(p for p in (src, dt) if p)
                    if title:
                        results.append(
                            {
                                "title": title[:180],
                                "snippet": f"[{meta}] {snip}" if meta else snip[:340],
                                "url": str(item.get("link") or "")[:320],
                            }
                        )
                if results:
                    provider_used = "Serper (Google News)"
            else:
                results = _try_serper(clean_q, max_results, serper_key)
                if results:
                    provider_used = "Serper (Google)"
        except Exception as exc:
            errors.append(f"serper:{type(exc).__name__}")

    # 2. Tavily AI Search if key saved
    if not results:
        tavily_key = vault.get_search_key("tavily")
        if tavily_key:
            try:
                results = _try_tavily(clean_q, max_results, tavily_key)
                if results:
                    provider_used = "Tavily AI"
            except Exception as exc:
                errors.append(f"tavily:{type(exc).__name__}")

    # 3. Free key-free ddgs.news() for breaking-news headlines (timestamped real stories!)
    if not results and wants_news:
        try:
            results = _try_ddgs_news(clean_q, max_results)
            if results:
                provider_used = "Live News (DDGS)"
        except Exception as exc:
            errors.append(f"ddgs_news:{type(exc).__name__}")

    # 4. Free key-free ddgs.text() (bing -> yahoo -> brave -> auto)
    if not results:
        try:
            from ddgs import DDGS

            for backend in ("bing", "yahoo", "brave", "auto"):
                try:
                    with DDGS() as ddgs:
                        candidate = ddgs.text(clean_q, max_results=max_results, backend=backend)
                    if candidate:
                        for item in candidate:
                            title = str(item.get("title") or "").strip()
                            body = str(item.get("body") or "").strip()
                            href = str(item.get("href") or item.get("url") or "").strip()
                            if title or body:
                                results.append(
                                    {"title": title[:160], "snippet": body[:360], "url": href[:320]}
                                )
                        if results:
                            provider_used = f"Web ({backend.title()})"
                            break
                except Exception as exc:
                    errors.append(f"{backend}:{type(exc).__name__}")
        except ImportError:
            errors.append("ddgs:missing")

    # 5. Free key-free DuckDuckGo HTML fallback (exact qwen-chat fallback)
    if not results:
        try:
            results = _try_ddg_html(clean_q, max_results)
            if results:
                provider_used = "DuckDuckGo (HTML)"
        except Exception as exc:
            errors.append(f"ddg_html:{type(exc).__name__}")

    # Omit /go/v1/... proxy redirect paths from LLM context so small models never hallucinate fake URLs
    context_lines: list[str] = []
    for i, r in enumerate(results[:max_results]):
        if r["url"].startswith(("http://", "https://")):
            context_lines.append(f"[{i + 1}] {r['title']}: {r['snippet']} ({r['url']})")
        else:
            context_lines.append(f"[{i + 1}] {r['title']}: {r['snippet']}")
    context = "\n".join(context_lines)
    payload: dict[str, Any] = {
        "query": clean_q,
        "provider": provider_used,
        "count": len(results),
        "results": results[:max_results],
        "context": context,
    }
    if not results and errors:
        payload["errors"] = errors
    _cache_put(clean_q, max_results, payload)
    return payload


async def search_web_cascade_async(
    query: str,
    max_results: int = 5,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Async pooled search reusing shared httpx.AsyncClient (no cold TLS handshake!)."""
    import asyncio

    clean_q = clean_search_query(query)
    cached = _cache_get(clean_q, max_results)
    if cached is not None:
        return cached

    vault = get_vault()
    wants_news = is_news_query(query)
    results: list[dict[str, str]] = []
    provider_used = "none"
    errors: list[str] = []

    if client is not None:
        serper_key = vault.get_search_key("serper")
        if serper_key:
            try:
                endpoint = "https://google.serper.dev/news" if wants_news else "https://google.serper.dev/search"
                resp = await client.post(
                    endpoint,
                    headers={"X-API-KEY": serper_key, "Content-Type": "application/json"},
                    json={"q": clean_q, "num": max_results},
                    timeout=3.5,
                )
                resp.raise_for_status()
                data = resp.json()
                items = (data.get("news") if wants_news else data.get("organic")) or []
                for item in items[:max_results]:
                    title = str(item.get("title") or "").strip()
                    snip = str(item.get("snippet") or "").strip()
                    src = str(item.get("source") or "").strip()
                    dt = str(item.get("date") or "").strip()
                    meta = " · ".join(p for p in (src, dt) if p)
                    if title or snip:
                        results.append(
                            {
                                "title": title[:180],
                                "snippet": f"[{meta}] {snip}" if meta else snip[:360],
                                "url": str(item.get("link") or "")[:320],
                            }
                        )
                if results:
                    provider_used = "Serper (Google News)" if wants_news else "Serper (Google)"
            except Exception as exc:
                errors.append(f"serper:{type(exc).__name__}")

        if not results:
            tavily_key = vault.get_search_key("tavily")
            if tavily_key:
                try:
                    resp = await client.post(
                        "https://api.tavily.com/search",
                        json={
                            "api_key": tavily_key,
                            "query": clean_q,
                            "search_depth": "basic",
                            "max_results": max_results,
                        },
                        timeout=3.5,
                    )
                    resp.raise_for_status()
                    data = resp.json()
                    for item in (data.get("results") or [])[:max_results]:
                        title = str(item.get("title") or "").strip()
                        body = str(item.get("content") or "").strip()
                        if title or body:
                            results.append(
                                {
                                    "title": title[:160],
                                    "snippet": body[:360],
                                    "url": str(item.get("url") or "")[:320],
                                }
                            )
                    if results:
                        provider_used = "Tavily AI"
                except Exception as exc:
                    errors.append(f"tavily:{type(exc).__name__}")

    if results:
        context_lines = [
            f"[{i + 1}] {r['title']}: {r['snippet']} ({r['url']})"
            if r["url"].startswith(("http://", "https://"))
            else f"[{i + 1}] {r['title']}: {r['snippet']}"
            for i, r in enumerate(results[:max_results])
        ]
        payload: dict[str, Any] = {
            "query": clean_q,
            "provider": provider_used,
            "count": len(results),
            "results": results[:max_results],
            "context": "\n".join(context_lines),
        }
        _cache_put(clean_q, max_results, payload)
        return payload

    # Fall back to key-free DDGS News / Bing / Yahoo / Brave / DDG HTML in worker thread
    return await asyncio.to_thread(search_web_cascade, query, max_results)


def _web_search(args: WebSearchArgs) -> dict[str, Any]:
    return search_web_cascade(args.query, max_results=args.max_results)


async def _fetch_webpage(args: FetchWebpageArgs) -> dict[str, Any]:
    url = _validate_http_url(args.url)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
        )
    }
    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        resp = await client.get(url, headers=headers)
        resp.raise_for_status()
        html = resp.text[:400_000]

    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript", "header", "footer", "nav", "svg"]):
            tag.decompose()
        title = (soup.title.string or "").strip()[:160] if soup.title else ""
        text = " ".join(soup.get_text(" ", strip=True).split())
    except ImportError:
        title = ""
        text = re.sub(r"<[^>]+>", " ", html)
        text = " ".join(text.split())

    return {
        "url": str(resp.url),
        "title": title,
        "text": text[: args.max_chars],
    }


def _find_browser_exe(browser: str) -> str | None:
    if browser == "chrome":
        candidates = ("chrome.exe",)
        paths = (
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
        )
    elif browser == "edge":
        candidates = ("msedge.exe",)
        paths = (
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        )
    else:
        return None
    for name in candidates:
        found = shutil.which(name)
        if found:
            return found
    for p in paths:
        if os.path.exists(p):
            return p
    return None


def _open_url(args: OpenUrlArgs) -> dict[str, Any]:
    url = _validate_http_url(args.url)
    target = (args.browser or "default").lower()
    if target in ("chrome", "edge") and sys.platform == "win32":
        exe = _find_browser_exe(target)
        if exe:
            subprocess.Popen(
                [exe, url],
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return {"opened": url, "browser": target}
    webbrowser.open(url, new=2)
    return {"opened": url, "browser": "default"}


def register_web_tools(registry: ToolRegistry) -> None:
    registry.register(
        ToolDefinition(
            name="web_search",
            category="web",
            description="Search the live internet for latest news, weather, prices, docs, or facts.",
            args_schema=WebSearchArgs,
            handler=_web_search,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="fetch_webpage",
            category="web",
            description="Fetch and extract clean readable text from an http/https webpage.",
            args_schema=FetchWebpageArgs,
            handler=_fetch_webpage,
            default_risk="auto",
        )
    )
    registry.register(
        ToolDefinition(
            name="open_url",
            category="web",
            description="Open a safe http/https URL in the user's default browser.",
            args_schema=OpenUrlArgs,
            handler=_open_url,
            default_risk="auto",
        )
    )
