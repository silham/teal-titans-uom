"""Knowledge base: curated reference data loaded from data/*.csv."""

from .loader import KnowledgeBase, KnowledgeBaseError, get_kb, load_kb, norm

__all__ = ["KnowledgeBase", "KnowledgeBaseError", "get_kb", "load_kb", "norm"]
