from dataclasses import dataclass
from enum import Enum

class RefundStatus(Enum):
    APPROVED = "approved"
    REQUIRES_HUMAN = "requires_human"
    REJECTED = "rejected"

@dataclass(frozen=True)
class Order:
    order_id: str
    amount: float
    days_since_purchase: int
    customer_tier: str  # "standard" | "vip"

@dataclass(frozen=True)
class RefundDecision:
    status: RefundStatus
    reason: str

class RefundPolicy:
    """Regla de negocio pura: desacoplada de cualquier framework de IA."""
    MAX_AUTO_APPROVE_DAYS = 30
    MAX_AUTO_APPROVE_AMOUNT = 500.0

    @classmethod
    def evaluate(cls, order: Order) -> RefundDecision:
        if order.days_since_purchase > cls.MAX_AUTO_APPROVE_DAYS:
            return RefundDecision(
                status=RefundStatus.REJECTED,
                reason="El pedido supera los 30 días de garantía."
            )
        
        if order.amount > cls.MAX_AUTO_APPROVE_AMOUNT and order.customer_tier != "vip":
            return RefundDecision(
                status=RefundStatus.REQUIRES_HUMAN,
                reason="Montos mayores a $500 para clientes estándar requieren aprobación humana."
            )
            
        return RefundDecision(
            status=RefundStatus.APPROVED,
            reason="Cumple con las políticas de reembolso automático."
        )
