import logging
from typing import Dict, List
from aiomqtt import Client as MQTTClient
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from device_registry import Device
from entity import Entity

logger = logging.getLogger(__name__)

class DeviceHandler:
    """Base class for entity-specific MQTT handlers"""
    
    def __init__(self, config: Dict, mqtt_client: MQTTClient):
        self.config = config
        self.mqtt_client = mqtt_client
    
    def can_handle_entity(self, entity: Entity) -> bool:
        """Check if this handler can manage the given entity type"""
        raise NotImplementedError
    
    async def publish_discovery(self, device: Device, entity: Entity):
        """Publish HomeAssistant MQTT Discovery configuration"""
        raise NotImplementedError
    
    async def publish_state(self, device: Device, entity: Entity):
        """Publish current entity state"""
        raise NotImplementedError
    
    async def publish_availability(self, device: Device, entity: Entity, available: bool):
        """Publish entity availability status"""
        raise NotImplementedError
    
    async def subscribe_to_commands(self, device: Device, entity: Entity) -> List[str]:
        """Subscribe to MQTT command topics, return list of subscribed topics"""
        raise NotImplementedError
    
    async def handle_command(self, device: Device, entity: Entity, topic: str, payload: str):
        """Handle incoming MQTT command for this entity"""
        raise NotImplementedError
    
    async def remove_from_ha(self, device: Device, entity: Entity):
        """Remove entity from HomeAssistant"""
        raise NotImplementedError