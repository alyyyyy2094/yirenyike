# -*- coding: utf-8 -*-
"""47 节数据结构教材的本地检索；纯 Python，不依赖向量库。"""
from __future__ import annotations

import json
import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class KnowledgeSection:
    code: str
    title: str
    chapter: str
    path: str
    text: str


@dataclass(frozen=True)
class KnowledgeHit:
    section_code: str
    section_title: str
    excerpt: str
    path: str
    score: float

    def as_dict(self) -> dict:
        return {
            "section_code": self.section_code,
            "section_title": self.section_title,
            "excerpt": self.excerpt,
            "path": self.path,
            "score": round(self.score, 4),
        }


def _default_root() -> Path:
    env = os.environ.get("KB_DIR", "").strip()
    candidates = [Path(env)] if env else []
    candidates.extend([
        Path(__file__).with_name("kb"),
        Path(__file__).resolve().parent.parent / "kb",
    ])
    for candidate in candidates:
        if (candidate / "manifest.json").is_file():
            return candidate
    return candidates[-1]


def _tokens(text: str) -> list[str]:
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9_]+", lowered)
    for run in re.findall(r"[\u4e00-\u9fff]+", lowered):
        tokens.extend(run)
        tokens.extend(run[index:index + 2] for index in range(len(run) - 1))
    return [token for token in tokens if token.strip()]


def _strip_frontmatter(text: str) -> str:
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end != -1:
            return text[end + 4:].lstrip()
    return text


def _chunks(text: str, limit: int = 520) -> list[str]:
    paragraphs = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    result: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if current and len(current) + len(paragraph) + 2 > limit:
            result.append(current)
            current = paragraph
        else:
            current = f"{current}\n\n{paragraph}".strip()
    if current:
        result.append(current)
    return result or [text[:limit]]


class KnowledgeBase:
    """加载 manifest 与 47 个 Markdown，并用 BM25 做小节级检索。"""

    def __init__(self, root: Path | None = None) -> None:
        self.root = root or _default_root()
        self.sections: list[KnowledgeSection] = []
        self.sections_by_code: dict[str, KnowledgeSection] = {}
        self._chunks: list[tuple[KnowledgeSection, str]] = []
        self._doc_tokens: list[Counter[str]] = []
        self._doc_freq: Counter[str] = Counter()
        self._avg_len = 0.0
        self._load()

    def _load(self) -> None:
        manifest = self.root / "manifest.json"
        if not manifest.is_file():
            return
        try:
            data = json.loads(manifest.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            return
        for entry in data.get("sections") or []:
            if not isinstance(entry, dict):
                continue
            code = str(entry.get("section_code") or "").strip()
            title = str(entry.get("section_title") or "").strip()
            chapter = str(entry.get("chapter") or "").strip()
            rel = str(entry.get("path") or "").strip()
            if not code or not rel:
                continue
            path = self.root.parent / rel if rel.startswith("kb/") else self.root / rel
            try:
                text = _strip_frontmatter(path.read_text(encoding="utf-8-sig"))
            except OSError:
                continue
            section = KnowledgeSection(code=code, title=title, chapter=chapter, path=str(path), text=text)
            self.sections.append(section)
            self.sections_by_code[code] = section
            for chunk in _chunks(text):
                self._chunks.append((section, chunk))
        for _section, chunk in self._chunks:
            counts = Counter(_tokens(chunk))
            self._doc_tokens.append(counts)
            self._doc_freq.update(counts.keys())
        self._avg_len = (
            sum(sum(counts.values()) for counts in self._doc_tokens) / len(self._doc_tokens)
            if self._doc_tokens else 0.0
        )

    def resolve(self, text: str) -> KnowledgeSection | None:
        match = re.search(r"(?<!\d)(\d{1,2}\.\d{1,2})(?!\d)", text)
        if match and match.group(1) in self.sections_by_code:
            return self.sections_by_code[match.group(1)]
        for section in sorted(self.sections, key=lambda item: len(item.title), reverse=True):
            if section.title and section.title in text:
                return section
        return None

    def search(self, query: str, section_code: str = "", top_k: int = 3) -> list[KnowledgeHit]:
        if not self._chunks or not query.strip():
            return []
        query_tokens = Counter(_tokens(query))
        if not query_tokens:
            return []
        total = len(self._chunks)
        k1, b = 1.5, 0.75
        scored: list[tuple[float, KnowledgeSection, str]] = []
        for index, (section, chunk) in enumerate(self._chunks):
            if section_code and section.code != section_code:
                continue
            counts = self._doc_tokens[index]
            length = sum(counts.values()) or 1
            score = 0.0
            for token, query_count in query_tokens.items():
                frequency = counts.get(token, 0)
                if not frequency:
                    continue
                doc_freq = self._doc_freq.get(token, 0)
                idf = math.log(1 + (total - doc_freq + 0.5) / (doc_freq + 0.5))
                denominator = frequency + k1 * (1 - b + b * length / (self._avg_len or 1))
                score += query_count * idf * frequency * (k1 + 1) / denominator
            if score > 0:
                scored.append((score, section, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)
        hits: list[KnowledgeHit] = []
        for score, section, chunk in scored[:max(1, min(top_k, 10))]:
            excerpt = re.sub(r"\s+", " ", chunk).strip()
            hits.append(KnowledgeHit(
                section_code=section.code,
                section_title=section.title,
                excerpt=excerpt[:360],
                path=section.path,
                score=score,
            ))
        return hits

    def directory(self) -> list[dict[str, str]]:
        return [
            {"code": section.code, "title": section.title, "name": f"{section.code} {section.title}".strip()}
            for section in sorted(self.sections, key=lambda item: [int(part) for part in item.code.split(".")])
        ]
