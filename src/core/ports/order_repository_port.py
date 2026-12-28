from typing import Protocol, Optional
from src.core.domain.refund import Order

class OrderRepositoryPort(Protocol):
    async def get_by_id(self, order_id: str) -> Optional[Order]:
        ...
