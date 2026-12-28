from src.core.domain.refund import RefundDecision, RefundPolicy, RefundStatus
from src.core.ports.order_repository_port import OrderRepositoryPort

class EvaluateRefundUseCase:
    def __init__(self, order_repo: OrderRepositoryPort):
        self._order_repo = order_repo

    async def execute(self, order_id: str) -> RefundDecision:
        order = await self._order_repo.get_by_id(order_id)
        if not order:
            return RefundDecision(
                status=RefundStatus.REJECTED,
                reason=f"No se encontró el pedido {order_id}."
            )
        
        return RefundPolicy.evaluate(order)
