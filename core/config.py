import json
import logging
from pathlib import Path
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)

class ConfigManager:
    _instance = None

    def __new__(cls, filename: str = "config.json"):
        if cls._instance is None:
            cls._instance = super(ConfigManager, cls).__new__(cls)
            cls._instance.filename = filename
            cls._instance.data = {}
            cls._instance._load()
        return cls._instance

    def _load(self):
        try:
            with open(self.filename, 'r', encoding='utf-8') as f:
                self.data = json.load(f)
            logger.info(f"Loaded configuration from {self.filename}")
        except FileNotFoundError:
            logger.error(f"Configuration file {self.filename} not found.")
            self.data = {}
        except json.JSONDecodeError as e:
            logger.error(f"Error decoding {self.filename}: {e}")
            self.data = {}

    def reload(self):
        """Reloads the configuration from disk."""
        self._load()

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def get_role_id(self, key: str) -> int:
        """Retrieves a role ID from the 'roles' section of the config."""
        roles = self.data.get("roles", {})
        role_id = roles.get(key)
        if role_id is None:
            # Fallback for now or raise
            return 0 
        return role_id

    def get_channel_id(self, channel_name: str) -> int:
        """Get a channel ID by name from the config."""
        try:
            channel_id = self.data.get("channels", {}).get(channel_name)
            if channel_id is None:
                # Fallback or strict error? Let's log warning and raise for now as it's critical
                raise ValueError(f"Channel '{channel_name}' not found in configuration.")
            return channel_id
        except Exception:
             # If 'channels' usage is new, we might need to handle legacy config structure?
             # But we just updated it.
             raise ValueError(f"Channel '{channel_name}' configuration error.")

    def get_all_roles(self) -> Dict[str, int]:
        return self.data.get("roles", {})

# Global instance for easy access
config = ConfigManager()
