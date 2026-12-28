from typing import TypedDict, Literal
from langgraph.graph import StateGraph, END
from src.core.application.evaluate_refund_use_case import EvaluateRefundUseCase
from src.core.domain.refund import RefundStatus

# Estado específico de LangGraph (detalle de infraestructura)
class AgentGraphState(TypedDict):
    order_id: str
    decision_status: str
    decision_reason: str

class LangGraphRefundAdapter:
    def __init__(self, evaluate_refund_uc: EvaluateRefundUseCase):
        self._evaluate_refund_uc = evaluate_refund_uc
        self._graph = self._build_graph()

    def _build_graph(self):
        workflow = StateGraph(AgentGraphState)
        
        workflow.add_node("evaluate_refund", self._evaluate_refund_node)
        workflow.add_node("notify_human", self._notify_human_node)
        workflow.add_node("process_payout", self._process_payout_node)

        workflow.set_entry_point("evaluate_refund")
        
        workflow.add_conditional_edges(
            "evaluate_refund",
            self._route_by_decision,
            {
                "approved": "process_payout",
                "requires_human": "notify_human",
                "rejected": END
            }
        )
        workflow.add_edge("process_payout", END)
        workflow.add_edge("notify_human", END)

        return workflow.compile()

    async def _evaluate_refund_node(self, state: AgentGraphState) -> dict:
        # No business logic here, just a call to the use case
        decision = await self._evaluate_refund_uc.execute(state["order_id"])
        return {
            "decision_status": decision.status.value,
            "decision_reason": decision.reason
        }

    def _route_by_decision(self, state: AgentGraphState) -> Literal["approved", "requires_human", "rejected"]:
        return state["decision_status"]

    async def _notify_human_node(self, state: AgentGraphState) -> dict:
        # Lógica de infraestructura o llamada a otro caso de uso
        return state

    async def _process_payout_node(self, state: AgentGraphState) -> dict:
        return state

    async def run(self, order_id: str) -> AgentGraphState:
        return await self._graph.ainvoke({"order_id": order_id})
