"""Retrieval over trusted competitive-programming sources (RAG)."""

from testgen.knowledge.service import KnowledgeBase, default_knowledge_base, search_terms, strip_code
from testgen.knowledge.sources import Document, SourceError, Sources, find_links, source_of
from testgen.knowledge.store import KnowledgeStore, Passage

__all__ = [
    "Document",
    "KnowledgeBase",
    "KnowledgeStore",
    "Passage",
    "SourceError",
    "Sources",
    "default_knowledge_base",
    "find_links",
    "search_terms",
    "source_of",
    "strip_code",
]
