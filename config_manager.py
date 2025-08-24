import yaml
import logging
import os
from typing import Dict, Any

logger = logging.getLogger(__name__)

class ConfigManager:
    """Configuration manager for coap2mqtt bridge"""
    
    DEFAULT_CONFIG = {
        'mqtt': {
            'host': 'localhost',
            'port': 1883,
            'username': None,
            'password': None,
            'client_id': 'coap2mqtt',
            'base_topic': 'homeassistant'
        },
        'coap': {
            'discovery_interval': 30,
            'server_port': 5683,
            'default_device_timeout': 300,
            'multicast_groups': {
                'ipv4': '224.0.1.187',
                'ipv6': 'ff02::fd'
            }
        },
        'homeassistant': {
            'discovery_prefix': 'homeassistant',
            'device_name_prefix': 'pandora'
        },
        'logging': {
            'level': 'INFO',
            'format': '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        }
    }
    
    def __init__(self, config_file: str = 'config.yaml'):
        self.config_file = config_file
        self.config = self.DEFAULT_CONFIG.copy()
        
    def load_config(self) -> Dict[str, Any]:
        """Load configuration from file"""
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, 'r') as f:
                    file_config = yaml.safe_load(f)
                    if file_config:
                        self.config = self._merge_configs(self.DEFAULT_CONFIG, file_config)
                        logger.info(f"Loaded configuration from {self.config_file}")
                    else:
                        logger.warning(f"Empty configuration file: {self.config_file}, using defaults")
            else:
                logger.info(f"Configuration file not found: {self.config_file}, using defaults")
                
        except Exception as e:
            logger.error(f"Error loading configuration: {e}")
            logger.info("Using default configuration")
            
        # Override with environment variables
        self._apply_env_overrides()
        
        return self.config
    
    def _merge_configs(self, default: Dict, override: Dict) -> Dict:
        """Recursively merge configuration dictionaries"""
        result = default.copy()
        
        for key, value in override.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = self._merge_configs(result[key], value)
            else:
                result[key] = value
                
        return result
    
    def _apply_env_overrides(self):
        """Apply environment variable overrides"""
        env_mappings = {
            'MQTT_HOST': ['mqtt', 'host'],
            'MQTT_PORT': ['mqtt', 'port'],
            'MQTT_USERNAME': ['mqtt', 'username'],
            'MQTT_PASSWORD': ['mqtt', 'password'],
            'MQTT_CLIENT_ID': ['mqtt', 'client_id'],
            'COAP_SERVER_PORT': ['coap', 'server_port'],
            'COAP_DISCOVERY_INTERVAL': ['coap', 'discovery_interval'],
            'HA_DISCOVERY_PREFIX': ['homeassistant', 'discovery_prefix'],
            'HA_DEVICE_PREFIX': ['homeassistant', 'device_name_prefix'],
            'LOG_LEVEL': ['logging', 'level']
        }
        
        for env_var, config_path in env_mappings.items():
            env_value = os.getenv(env_var)
            if env_value is not None:
                # Navigate to the correct config section
                config_section = self.config
                for key in config_path[:-1]:
                    config_section = config_section.setdefault(key, {})
                
                # Convert value to appropriate type
                final_key = config_path[-1]
                if final_key in ['port', 'server_port', 'discovery_interval']:
                    try:
                        config_section[final_key] = int(env_value)
                    except ValueError:
                        logger.warning(f"Invalid integer value for {env_var}: {env_value}")
                else:
                    config_section[final_key] = env_value
                
                logger.info(f"Applied environment override: {env_var}={env_value}")
    
    def save_config(self, config_file: str = None):
        """Save current configuration to file"""
        file_path = config_file or self.config_file
        try:
            with open(file_path, 'w') as f:
                yaml.dump(self.config, f, default_flow_style=False, indent=2)
            logger.info(f"Configuration saved to {file_path}")
        except Exception as e:
            logger.error(f"Error saving configuration: {e}")
    
    def get_config(self) -> Dict[str, Any]:
        """Get current configuration"""
        return self.config
    
    def validate_config(self) -> bool:
        """Validate configuration"""
        try:
            # Check required sections
            required_sections = ['mqtt', 'coap', 'homeassistant', 'logging']
            for section in required_sections:
                if section not in self.config:
                    logger.error(f"Missing required configuration section: {section}")
                    return False
            
            # Validate MQTT config
            mqtt_config = self.config['mqtt']
            if not mqtt_config.get('host'):
                logger.error("MQTT host is required")
                return False
            
            if not isinstance(mqtt_config.get('port', 1883), int):
                logger.error("MQTT port must be an integer")
                return False
            
            # Validate CoAP config
            coap_config = self.config['coap']
            if not isinstance(coap_config.get('server_port', 5683), int):
                logger.error("CoAP server port must be an integer")
                return False
            
            if not isinstance(coap_config.get('discovery_interval', 30), int):
                logger.error("CoAP discovery interval must be an integer")
                return False
            
            # Validate HomeAssistant config
            ha_config = self.config['homeassistant']
            if not ha_config.get('discovery_prefix'):
                logger.error("HomeAssistant discovery prefix is required")
                return False
            
            if not ha_config.get('device_name_prefix'):
                logger.error("HomeAssistant device name prefix is required")
                return False
            
            logger.info("Configuration validation passed")
            return True
            
        except Exception as e:
            logger.error(f"Configuration validation error: {e}")
            return False