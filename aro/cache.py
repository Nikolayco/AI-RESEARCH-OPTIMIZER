"""Smart Cache with SQLite, SHA-256 content hashes, ETag/Last-Modified 304,
adaptive TTL, section-level delta diffing, and privacy guards (Component D)."""

from __future__ import annotations

import difflib
import hashlib
import json
import re
import sqlite3
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

DEFAULT_CACHE_PATH = Path.home() / ".cache" / "ai-research-optimizer" / "cache.sqlite3"

# URL patterns or headers that must NEVER be cached permanently without explicit consent
SENSITIVE_URL_PATTERNS = re.compile(
    r"(login|signin|auth|oauth|token|account|profile|checkout|cart|billing|payment|admin|private|dashboard|session|invoice)",
    re.IGNORECASE,
)

# Adaptive TTL defaults (seconds) by content category
CATEGORY_TTL_SECONDS: dict[str, int] = {
    "news": 900,           # 15 minutes
    "pricing": 1800,       # 30 minutes
    "ecommerce": 1800,     # 30 minutes
    "docs": 43200,         # 12 hours
    "pdf": 86400,          # 24 hours
    "llms_txt": 21600,     # 6 hours
    "robots": 21600,       # 6 hours
    "default": 3600,       # 1 hour
}


@dataclass
class CacheEntry:
    url: str
    final_url: str
    content_type: str
    format_used: str
    body: bytes
    text: str
    content_hash: str
    etag: str | None
    last_modified: str | None
    cache_control: str | None
    fetched_at: float
    ttl_seconds: int
    change_count: int
    sections_json: str

    @property
    def is_fresh(self) -> bool:
        return (time.time() - self.fetched_at) < self.ttl_seconds

    @property
    def age_seconds(self) -> float:
        return max(0.0, time.time() - self.fetched_at)


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_cacheable(
    url: str,
    cache_control: str | None = None,
    request_headers: dict[str, str] | None = None,
    allow_private: bool = False,
) -> tuple[bool, str]:
    """Privacy & HTTP cacheability guard: prevents storing private/sensitive data."""
    if not allow_private:
        if request_headers:
            lower_keys = {k.lower() for k in request_headers}
            if "authorization" in lower_keys or "cookie" in lower_keys:
                return False, "request contains auth/cookie headers"
        if cache_control:
            cc_lower = cache_control.lower()
            if "no-store" in cc_lower or "private" in cc_lower:
                return False, f"Cache-Control restricts persistence ({cache_control})"
        parsed = urlparse(url)
        if SENSITIVE_URL_PATTERNS.search(parsed.path + "?" + parsed.query):
            return False, "URL matches sensitive/private path pattern"
    return True, "cacheable"


def infer_ttl(
    url: str,
    content_type: str,
    cache_control: str | None = None,
    change_count: int = 0,
) -> int:
    """Determine adaptive TTL from HTTP Cache-Control, content category, and observed volatility."""
    if cache_control:
        m = re.search(r"max-age=(\d+)", cache_control, re.IGNORECASE)
        if m:
            max_age = int(m.group(1))
            if max_age > 0:
                return min(max(max_age, 60), 86400 * 7)

    u = url.lower()
    ct = (content_type or "").lower()
    if "pdf" in ct or u.endswith(".pdf"):
        base = CATEGORY_TTL_SECONDS["pdf"]
    elif "llms.txt" in u:
        base = CATEGORY_TTL_SECONDS["llms_txt"]
    elif "robots.txt" in u:
        base = CATEGORY_TTL_SECONDS["robots"]
    elif any(k in u for k in ("news", "blog", "article", "bbc.", "guardian", "npr.")):
        base = CATEGORY_TTL_SECONDS["news"]
    elif any(k in u for k in ("price", "pricing", "shop", "store", "product", "/p/")):
        base = CATEGORY_TTL_SECONDS["pricing"]
    elif any(k in u for k in ("docs.", "/docs/", "spec", "rfc", "ocw.mit.edu")):
        base = CATEGORY_TTL_SECONDS["docs"]
    else:
        base = CATEGORY_TTL_SECONDS["default"]

    # Adaptive decay: pages that change frequently get shorter TTLs
    if change_count >= 3:
        base = max(300, base // 4)
    elif change_count >= 1:
        base = max(600, base // 2)
    return base


def compute_section_delta(old_text: str, new_text: str) -> tuple[str, list[str]]:
    """Compute section-level diff between cached text and updated text."""
    old_blocks = [b.strip() for b in re.split(r"\n{2,}", old_text) if b.strip()]
    new_blocks = [b.strip() for b in re.split(r"\n{2,}", new_text) if b.strip()]
    old_set = set(old_blocks)
    changed = [b for b in new_blocks if b not in old_set]

    matcher = difflib.SequenceMatcher(None, old_blocks, new_blocks)
    added = sum(j2 - j1 for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag in ("insert", "replace"))
    removed = sum(i2 - i1 for tag, i1, i2, j1, j2 in matcher.get_opcodes() if tag in ("delete", "replace"))
    summary = (
        f"Content changed: {added} block(s) added/modified, {removed} block(s) removed "
        f"(similarity={matcher.ratio():.2%})"
    )
    return summary, changed


class SmartCache:
    """SQLite-backed HTTP & extracted-content cache with ETag/304 & delta tracking."""

    def __init__(self, db_path: str | Path | None = None, enabled: bool = True) -> None:
        self.enabled = enabled
        self.db_path = Path(db_path) if db_path else DEFAULT_CACHE_PATH
        if self.enabled:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            self._init_db()

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(str(self.db_path))

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS http_cache (
                    url TEXT PRIMARY KEY,
                    final_url TEXT NOT NULL,
                    content_type TEXT NOT NULL,
                    format_used TEXT NOT NULL,
                    body BLOB NOT NULL,
                    text TEXT NOT NULL,
                    content_hash TEXT NOT NULL,
                    etag TEXT,
                    last_modified TEXT,
                    cache_control TEXT,
                    fetched_at REAL NOT NULL,
                    ttl_seconds INTEGER NOT NULL,
                    change_count INTEGER NOT NULL DEFAULT 0,
                    sections_json TEXT NOT NULL DEFAULT '[]'
                )
                """
            )
            conn.commit()

    def get(self, url: str) -> CacheEntry | None:
        if not self.enabled:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT url, final_url, content_type, format_used, body, text,
                       content_hash, etag, last_modified, cache_control,
                       fetched_at, ttl_seconds, change_count, sections_json
                FROM http_cache WHERE url = ?
                """,
                (url,),
            ).fetchone()
        if not row:
            return None
        return CacheEntry(*row)

    def put(
        self,
        url: str,
        final_url: str,
        content_type: str,
        format_used: str,
        body: bytes,
        text: str,
        etag: str | None = None,
        last_modified: str | None = None,
        cache_control: str | None = None,
        request_headers: dict[str, str] | None = None,
        sections: list[dict[str, Any]] | None = None,
        allow_private: bool = False,
    ) -> tuple[bool, bool, str | None, list[str]]:
        """Store entry if cacheable. Returns (stored, changed_from_prev, diff_summary, changed_sections)."""
        if not self.enabled:
            return False, False, None, []

        ok, _reason = is_cacheable(url, cache_control, request_headers, allow_private=allow_private)
        if not ok:
            return False, False, None, []

        content_hash = compute_sha256(body)
        prev = self.get(url)
        changed = False
        diff_summary: str | None = None
        changed_sections: list[str] = []
        change_count = prev.change_count if prev else 0

        if prev and prev.content_hash != content_hash:
            changed = True
            change_count += 1
            if prev.text and text:
                diff_summary, changed_sections = compute_section_delta(prev.text, text)
            else:
                diff_summary = "Binary/content hash changed"

        ttl = infer_ttl(final_url or url, content_type, cache_control, change_count=change_count)
        sections_json = json.dumps(sections or [], ensure_ascii=False)

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO http_cache (
                    url, final_url, content_type, format_used, body, text,
                    content_hash, etag, last_modified, cache_control,
                    fetched_at, ttl_seconds, change_count, sections_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    final_url=excluded.final_url,
                    content_type=excluded.content_type,
                    format_used=excluded.format_used,
                    body=excluded.body,
                    text=excluded.text,
                    content_hash=excluded.content_hash,
                    etag=excluded.etag,
                    last_modified=excluded.last_modified,
                    cache_control=excluded.cache_control,
                    fetched_at=excluded.fetched_at,
                    ttl_seconds=excluded.ttl_seconds,
                    change_count=excluded.change_count,
                    sections_json=excluded.sections_json
                """,
                (
                    url,
                    final_url,
                    content_type,
                    format_used,
                    body,
                    text,
                    content_hash,
                    etag,
                    last_modified,
                    cache_control,
                    time.time(),
                    ttl,
                    change_count,
                    sections_json,
                ),
            )
            conn.commit()
        return True, changed, diff_summary, changed_sections

    def touch_revalidated(self, url: str, etag: str | None = None, last_modified: str | None = None) -> None:
        """Refresh timestamp after HTTP 304 Not Modified without changing body."""
        if not self.enabled:
            return
        prev = self.get(url)
        if not prev:
            return
        ttl = infer_ttl(prev.final_url, prev.content_type, prev.cache_control, prev.change_count)
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE http_cache
                SET fetched_at = ?, ttl_seconds = ?, etag = COALESCE(?, etag), last_modified = COALESCE(?, last_modified)
                WHERE url = ?
                """,
                (time.time(), ttl, etag, last_modified, url),
            )
            conn.commit()

    def stats(self) -> dict[str, Any]:
        if not self.enabled or not self.db_path.exists():
            return {"enabled": self.enabled, "entries": 0, "total_bytes": 0}
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(body)), 0) FROM http_cache").fetchone()
        return {
            "enabled": self.enabled,
            "db_path": str(self.db_path),
            "entries": int(row[0]),
            "total_bytes": int(row[1]),
        }

    def clear(self) -> None:
        if not self.enabled or not self.db_path.exists():
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM http_cache")
            conn.commit()
