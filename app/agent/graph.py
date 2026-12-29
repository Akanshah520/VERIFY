from langgraph.graph import END, StateGraph

from .nodes import extract_ingredients, match_ingredients, suggest_matches, write_report
from .state import AgentState


def where_to_start(state: AgentState) -> str:
    """Skip the vision model when the user typed or corrected the names."""
    return "match" if state.get("raw_ingredients") else "extract"


def after_extract(state: AgentState) -> str:
    return "report" if state.get("extraction_error") else "match"


def after_match(state: AgentState) -> str:
    return "suggest" if state["not_found"] else "report"


graph = StateGraph(AgentState)
graph.add_node("extract", extract_ingredients)
graph.add_node("match", match_ingredients)
graph.add_node("suggest", suggest_matches)
graph.add_node("write_report", write_report)

graph.set_conditional_entry_point(where_to_start, {"extract": "extract", "match": "match"})
graph.add_conditional_edges("extract", after_extract, {"match": "match", "report": "write_report"})
graph.add_conditional_edges("match", after_match, {"suggest": "suggest", "report": "write_report"})
graph.add_edge("suggest", "write_report")
graph.add_edge("write_report", END)

agent = graph.compile()
