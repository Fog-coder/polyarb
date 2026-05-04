import logging
import dotenv
from backend.config import settings

logger = logging.getLogger(__name__)

def update_bot_setting(key: str, value: any):
    """
    Updates a setting in-memory and persists it to the .env file.
    """
    try:
        # Cast to the correct type based on existing setting
        current_value = getattr(settings, key, None)
        if current_value is not None:
            if isinstance(current_value, bool):
                if isinstance(value, str):
                    value = value.lower() in ('true', '1', 't', 'y', 'yes')
                else:
                    value = bool(value)
            elif isinstance(current_value, int):
                value = int(value)
            elif isinstance(current_value, float):
                value = float(value)
                
        # 1. Update in-memory
        setattr(settings, key, value)
        
        # 2. Update .env for persistence
        env_key = key.upper()
        # Ensure we write booleans as lowercase strings 'true' / 'false'
        if isinstance(value, bool):
            str_val = str(value).lower()
        else:
            str_val = str(value)
            
        dotenv.set_key(".env", env_key, str_val)
        logger.info(f"Setting updated: {key} = {value}")
        
        # 3. Handle side-effects
        if key == "scan_interval_seconds":
            from bot.scheduler import update_job_intervals
            update_job_intervals(int(value))
            
        return True, value
    except Exception as e:
        logger.error(f"Failed to update setting {key}: {e}")
        return False, str(e)
