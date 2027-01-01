import logging

logger = logging.getLogger(__name__)


def charge(order_id: str, cents: int, limit: int) -> bool:
    if cents > limit:
        logger.error("payment for %s declined", order_id)
        return False
    logger.info(f"charged {cents} cents for {order_id}")
    return True
