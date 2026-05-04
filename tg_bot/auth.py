import logging
from typing import Optional
from backend.config import settings

logger = logging.getLogger(__name__)


def is_authorized(chat_id: Optional[int | str]) -> bool:
    if chat_id is None:
        logger.warning("Auth check: chat_id is None")
        return False
    
    admin_id = settings.telegram_admin_chat_id
    if not admin_id:
        logger.warning("No telegram_admin_chat_id set in .env")
        return False
    
    authorized = str(chat_id) == str(admin_id)
    if not authorized:
        logger.warning("Unauthorized access attempt from ID: %s (Expected: %s)", chat_id, admin_id)
    
    return authorized
