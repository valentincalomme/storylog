import logging

logger = logging.getLogger(__name__)


def place_order(order_id: str, items: list[str]) -> None:
    logger.info("placing order %s", order_id)
    if not items:
        logger.warning(f"order {order_id} is empty")
        return
    logger.info("order placed")
