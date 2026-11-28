"""Knowledge base: curated reference data loaded from data/*.csv."""

from .loader import (
    BaseRows,
    KnowledgeBase,
    KnowledgeBaseError,
    OverlayEntry,
    build_kb,
    build_tolerant,
    get_kb,
    load_kb,
    norm,
    read_base,
)

__all__ = ["BaseRows", "KnowledgeBase", "KnowledgeBaseError", "OverlayEntry", "build_kb", "build_tolerant",
           "get_kb", "load_kb", "norm", "read_base"]
