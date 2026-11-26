"""Graph wiring.

    extract -> reconcile_prelim -> contextualize -> prepare_confirmation
        -> [await_confirmation -> apply_confirmation] -> reconcile
        -> (corrected name still unresolved, once) back to prepare_confirmation
        -> screen -> prepare_review -> await_decision -> finalize
"""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from .nodes import Runtime, RxState, build_nodes


def _after_prepare_confirmation(state: RxState) -> str:
    return "await_confirmation" if state.get("needs_confirmation") else "reconcile"


def _after_reconcile(state: RxState) -> str:
    return "prepare_confirmation" if state.get("reconfirm_reason") else "screen"


def build_graph(rt: Runtime, checkpointer: Any):
    graph = StateGraph(RxState)
    for name, node in build_nodes(rt).items():
        graph.add_node(name, node)
    graph.add_edge(START, "extract")
    graph.add_edge("extract", "reconcile_prelim")
    graph.add_edge("reconcile_prelim", "contextualize")
    graph.add_edge("contextualize", "prepare_confirmation")
    graph.add_conditional_edges(
        "prepare_confirmation", _after_prepare_confirmation, ["await_confirmation", "reconcile"]
    )
    graph.add_edge("await_confirmation", "apply_confirmation")
    graph.add_edge("apply_confirmation", "reconcile")
    graph.add_conditional_edges("reconcile", _after_reconcile, ["prepare_confirmation", "screen"])
    graph.add_edge("screen", "prepare_review")
    graph.add_edge("prepare_review", "await_decision")
    graph.add_edge("await_decision", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=checkpointer)
