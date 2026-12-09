
"""
A1: Creates the LangGraph workflow for multiple Mohalla agents.
"""

from typing import TypedDict, List

from langgraph.graph import StateGraph, START, END

from contracts.schemas import Observation, Action
from orchestrator.supervisor import run_all_agents


# A1: Define the shared workflow state.
class MultiAgentState(TypedDict):
    observations: List[Observation]
    actions: List[Action]


# A1: Execute all agents through the Supervisor.
def supervisor_node(state: MultiAgentState):

    actions = run_all_agents(
        state["observations"]
    )

    return {"actions": actions}


# A1: Build the multi-agent LangGraph workflow.
def create_multi_agent_graph():

    workflow = StateGraph(MultiAgentState)

    workflow.add_node(
        "supervisor",
        supervisor_node
    )

    workflow.add_edge(START, "supervisor")
    workflow.add_edge("supervisor", END)

    return workflow.compile()
