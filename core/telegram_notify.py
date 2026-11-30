import logging
logger = logging.getLogger(__name__)

def send_order_notification(buyurtma_id):
    try:
        logger.info(f"Order notification: buyurtma_id={buyurtma_id}")
    except Exception as e:
        logger.error(f"Telegram notify error: {e}")
