"""
El graph de LangGraph se mantiene desacoplado del dominio y de la infraestructura.
En este caso se le inyecta el puerto del correspondiente repository port. 
Check strategy de nodes (react eg. evaluate_refund_node) para que el flujo de la graph se mantenga desacoplado del dominio y de la infraestructura.
"""
from typing import TypedDict, Literal
from langgraph.graph import StateGraph, END
from src.core.domain.refund import RefundPolicy, RefundStatus
from src.core.ports.order_repository_port import OrderRepositoryPort

class AgentGraphState(TypedDict):
    order_id: str
    decision_status: str
    decision_reason: str

class LangGraphRefundAdapter:
    def __init__(self, order_repo: OrderRepositoryPort):
        # Inyectamos el puerto directamente, sin capa application/
        self._order_repo = order_repo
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
        # 1. Obtiene el dato usando el puerto (desacoplado de Postgres/API)
        order = await self._order_repo.get_by_id(state["order_id"])
        
        if not order:
            return {
                "decision_status": RefundStatus.REJECTED.value,
                "decision_reason": f"No se encontró el pedido {state['order_id']}."
            }

        # 2. Delega la regla de negocio pura al dominio
        decision = RefundPolicy.evaluate(order)
        
        return {
            "decision_status": decision.status.value,
            "decision_reason": decision.reason
        }

    def _route_by_decision(self, state: AgentGraphState) -> Literal["approved", "requires_human", "rejected"]:
        return state["decision_status"]

    async def _notify_human_node(self, state: AgentGraphState) -> dict:
        return state

    async def _process_payout_node(self, state: AgentGraphState) -> dict:
        return state

    async def run(self, order_id: str) -> AgentGraphState:
        return await self._graph.ainvoke({"order_id": order_id})
