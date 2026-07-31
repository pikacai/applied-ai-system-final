"""Retrieval layer for PawPal+'s AI Care Advisor.

A small, dependency-free retrieval-augmented-generation (RAG) index over the
markdown pet-care notes in ``knowledge/``. We deliberately avoid heavy vector
databases or embedding services: the corpus is tiny and the whole point is a
reproducible system anyone can run with no API keys and no extra installs.

Retrieval is classic **TF-IDF over word tokens with cosine similarity**:

- Each knowledge file is split into paragraph-sized *chunks* (so a citation
  points at a specific passage, not a whole document).
- Every chunk and the query are turned into TF-IDF vectors over a shared
  vocabulary.
- ``retrieve()`` returns the top-k chunks ranked by cosine similarity.

The retrieved chunks are the ONLY facts the language model is allowed to use
when it answers (see ``advisor.py``), which is what makes the advice grounded
and checkable rather than hallucinated.

Every retrieval is logged (see the module logger ``pawpal.rag``) so you can see
exactly which passages fed a given answer.
"""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

logger = logging.getLogger("pawpal.rag")

# Where the knowledge base lives, relative to this file.
KNOWLEDGE_DIR = Path(__file__).parent / "knowledge"

# Extremely common words carry no topical signal; dropping them keeps the
# TF-IDF vectors focused on meaningful terms (a minimal, transparent stoplist).
_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "from",
    "in", "is", "it", "its", "of", "on", "or", "should", "than", "that", "the",
    "their", "them", "they", "this", "to", "with", "your", "you", "can", "may",
    "not", "no", "do", "does", "how", "what", "when", "my", "i", "need", "needs",
}

_TOKEN_RE = re.compile(r"[a-z]+")


def _tokenize(text: str) -> List[str]:
    """Lowercase, split into alphabetic word tokens, and drop stopwords."""
    return [t for t in _TOKEN_RE.findall(text.lower()) if t not in _STOPWORDS]


@dataclass
class Chunk:
    """One retrievable passage: its text plus where it came from."""

    source: str  # e.g. "senior_pets.md"
    title: str  # human-readable heading, e.g. "Caring for Senior Pets"
    text: str
    # Term-frequency counts for this chunk, filled in when the index is built.
    tf: Counter = field(default_factory=Counter)


@dataclass
class RetrievalResult:
    """A chunk paired with the similarity score it earned for a query."""

    chunk: Chunk
    score: float


class KnowledgeBase:
    """A TF-IDF search index over the markdown files in ``knowledge/``.

    Build it once (loading is cheap) and call :meth:`retrieve` per query::

        kb = KnowledgeBase()
        for hit in kb.retrieve("senior dog exercise", k=3):
            print(hit.score, hit.chunk.source)
    """

    def __init__(self, knowledge_dir: Path | str = KNOWLEDGE_DIR):
        self.knowledge_dir = Path(knowledge_dir)
        self.chunks: List[Chunk] = []
        # Inverse document frequency per term, computed across all chunks.
        self.idf: Dict[str, float] = {}
        self._load()
        self._build_index()

    # -- Loading -----------------------------------------------------------
    def _load(self) -> None:
        """Read every ``*.md`` file and split it into paragraph chunks."""
        if not self.knowledge_dir.is_dir():
            raise FileNotFoundError(
                f"Knowledge directory not found: {self.knowledge_dir}"
            )

        for path in sorted(self.knowledge_dir.glob("*.md")):
            raw = path.read_text(encoding="utf-8")
            title = self._extract_title(raw, fallback=path.stem)
            for para in self._split_paragraphs(raw):
                self.chunks.append(Chunk(source=path.name, title=title, text=para))

        logger.info(
            "Loaded %d chunks from %d files in %s",
            len(self.chunks),
            len(set(c.source for c in self.chunks)),
            self.knowledge_dir,
        )

    @staticmethod
    def _extract_title(markdown: str, fallback: str) -> str:
        """Return the first ``# Heading`` in the file, or a fallback name."""
        for line in markdown.splitlines():
            if line.startswith("# "):
                return line[2:].strip()
        return fallback

    @staticmethod
    def _split_paragraphs(markdown: str) -> List[str]:
        """Split markdown into non-empty paragraph chunks, dropping headings.

        Blank lines separate paragraphs. A leading ``# Heading`` line is stripped
        so headings don't become their own (near-empty) chunks; list blocks stay
        together as one chunk.
        """
        paragraphs: List[str] = []
        for block in re.split(r"\n\s*\n", markdown):
            # Remove markdown heading lines within the block.
            lines = [ln for ln in block.splitlines() if not ln.startswith("#")]
            cleaned = " ".join(ln.strip() for ln in lines).strip()
            if cleaned:
                paragraphs.append(cleaned)
        return paragraphs

    # -- Indexing ----------------------------------------------------------
    def _build_index(self) -> None:
        """Compute per-chunk term frequencies and corpus-wide IDF weights."""
        doc_count = len(self.chunks)
        doc_freq: Counter = Counter()

        for chunk in self.chunks:
            chunk.tf = Counter(_tokenize(chunk.text))
            # Each unique term contributes once to document frequency.
            for term in chunk.tf:
                doc_freq[term] += 1

        # Smoothed IDF: log((N + 1) / (df + 1)) + 1, which stays positive and
        # avoids division by zero for terms that appear in every document.
        for term, df in doc_freq.items():
            self.idf[term] = math.log((doc_count + 1) / (df + 1)) + 1.0

    def _vectorize(self, tf: Counter) -> Dict[str, float]:
        """Turn term-frequency counts into a sparse TF-IDF weight vector."""
        return {
            term: count * self.idf.get(term, 0.0)
            for term, count in tf.items()
            if self.idf.get(term, 0.0) > 0.0
        }

    @staticmethod
    def _cosine(a: Dict[str, float], b: Dict[str, float]) -> float:
        """Cosine similarity between two sparse weight vectors."""
        if not a or not b:
            return 0.0
        # Iterate the smaller vector for the dot product.
        small, large = (a, b) if len(a) <= len(b) else (b, a)
        dot = sum(weight * large.get(term, 0.0) for term, weight in small.items())
        if dot == 0.0:
            return 0.0
        norm_a = math.sqrt(sum(w * w for w in a.values()))
        norm_b = math.sqrt(sum(w * w for w in b.values()))
        return dot / (norm_a * norm_b)

    # -- Retrieval ---------------------------------------------------------
    def retrieve(
        self, query: str, k: int = 3, min_score: float = 0.01
    ) -> List[RetrievalResult]:
        """Return the top-``k`` chunks most similar to ``query``.

        Chunks scoring at or below ``min_score`` are dropped, so an off-topic
        query (e.g. "how do I fix my car") returns an empty list rather than
        forcing irrelevant passages into the answer. Results are sorted by
        descending score; ties break by source name for deterministic output.
        """
        query_vec = self._vectorize(Counter(_tokenize(query)))

        scored = [
            RetrievalResult(chunk, self._cosine(query_vec, self._vectorize(chunk.tf)))
            for chunk in self.chunks
        ]
        hits = [r for r in scored if r.score > min_score]
        hits.sort(key=lambda r: (-r.score, r.chunk.source))
        top = hits[:k]

        logger.info(
            "retrieve(query=%r, k=%d) -> %s",
            query,
            k,
            [(round(r.score, 3), r.chunk.source) for r in top],
        )
        return top


def format_context(results: List[RetrievalResult]) -> str:
    """Render retrieval results as a numbered, source-tagged context block.

    This is the exact text handed to the language model as its only permitted
    source of facts, so each passage is labelled with its filename for citation.
    """
    if not results:
        return "(no relevant knowledge-base passages found)"
    blocks = []
    for i, r in enumerate(results, start=1):
        blocks.append(f"[{i}] (source: {r.chunk.source} — {r.chunk.title})\n{r.chunk.text}")
    return "\n\n".join(blocks)
