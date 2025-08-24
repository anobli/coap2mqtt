import json
import logging
import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from .base import DeviceHandler
from device_registry import Device, DeviceState
from light_controller import LightController

logger = logging.getLogger(__name__)

class LightDeviceHandler(DeviceHandler):
    """Handler for light devices"""
    
    def __init__(self, config, mqtt_client):
        super().__init__(config, mqtt_client)
        self.light_controller = None
    
    def set_light_controller(self, light_controller: LightController):
        """Set the light controller for CoAP communication"""
        self.light_controller = light_controller
    
    def can_handle_entity(self, entity) -> bool:
        from entity import EntityType
        return entity.entity_type == EntityType.LIGHT
    
    async def publish_discovery(self, device: Device, entity):
        """Publish HomeAssistant MQTT Discovery configuration for light"""
        unique_id = f"{self.config['homeassistant']['device_name_prefix']}_{entity.entity_id}"
        entity_name = f"{self.config['homeassistant']['device_name_prefix'].title()} {entity.entity_id}"
        base_topic = f"{self.config['mqtt']['base_topic']}/light/{unique_id}"
        
        discovery_config = {
            "name": entity_name,
            "unique_id": unique_id,
            "device": {
                "identifiers": [f"{self.config['homeassistant']['device_name_prefix']}_{device.device_id}"],
                "name": f"{self.config['homeassistant']['device_name_prefix'].title()} {device.device_id}",
                "manufacturer": device.manufacturer,
                "model": f"Device Type {device.device_type if hasattr(device, 'device_type') else 'Unknown'}",
                "sw_version": device.firmware_version or "unknown",
                "hw_version": device.hardware_version or "unknown"
            },
            "state_topic": f"{base_topic}/state",
            "command_topic": f"{base_topic}/set",
            "availability_topic": f"{base_topic}/availability",
            "payload_on": "ON",
            "payload_off": "OFF",
            "payload_available": "online",
            "payload_not_available": "offline",
            "optimistic": False,
            "qos": 1,
            "retain": True
        }
        
        # Add brightness support if entity supports dimming
        if entity.supports_brightness():
            discovery_config.update({
                "brightness_state_topic": f"{base_topic}/brightness/state",
                "brightness_command_topic": f"{base_topic}/brightness/set",
                "brightness_scale": 255
            })
        
        discovery_topic = f"{self.config['homeassistant']['discovery_prefix']}/light/{unique_id}/config"
        
        await self.mqtt_client.publish(
            discovery_topic,
            json.dumps(discovery_config),
            qos=1,
            retain=True
        )
        
        logger.info(f"Published HA discovery config for light: {entity.entity_id}")
    
    async def publish_state(self, device: Device, entity):
        """Publish current light state"""
        unique_id = f"{self.config['homeassistant']['device_name_prefix']}_{entity.entity_id}"
        base_topic = f"{self.config['mqtt']['base_topic']}/light/{unique_id}"
        
        # Get actual state from CoAP device if controller available
        if self.light_controller:
            try:
                light_status = await self.light_controller.get_full_light_status(device.device_id, entity.entity_id)
                if light_status:
                    state = "ON" if light_status.get("state", False) else "OFF"
                    
                    # Publish main state
                    await self.mqtt_client.publish(
                        f"{base_topic}/state",
                        state,
                        qos=1,
                        retain=True
                    )
                    
                    # Publish brightness if available
                    if "brightness" in light_status:
                        await self.mqtt_client.publish(
                            f"{base_topic}/brightness/state",
                            str(light_status["brightness"]),
                            qos=1,
                            retain=True
                        )
                    
                    logger.debug(f"Published light state for {entity.entity_id}: {state} (brightness: {light_status.get('brightness', 'N/A')})")
                    return
            except Exception as e:
                logger.warning(f"Failed to get CoAP state for {entity.entity_id}: {e}")
        
        # Fallback to device online state
        state = "ON" if device.state == DeviceState.ONLINE else "OFF"
        await self.mqtt_client.publish(
            f"{base_topic}/state",
            state,
            qos=1,
            retain=True
        )
        
        logger.debug(f"Published fallback light state for {entity.entity_id}: {state}")
    
    async def publish_availability(self, device: Device, entity, available: bool):
        """Publish light availability status"""
        unique_id = f"{self.config['homeassistant']['device_name_prefix']}_{entity.entity_id}"
        base_topic = f"{self.config['mqtt']['base_topic']}/light/{unique_id}"
        
        availability = "online" if available else "offline"
        
        await self.mqtt_client.publish(
            f"{base_topic}/availability",
            availability,
            qos=1,
            retain=True
        )
        
        logger.debug(f"Published light availability for {entity.entity_id}: {availability}")
    
    async def subscribe_to_commands(self, device: Device, entity) -> list[str]:
        """Subscribe to MQTT command topics for light"""
        unique_id = f"{self.config['homeassistant']['device_name_prefix']}_{entity.entity_id}"
        base_topic = f"{self.config['mqtt']['base_topic']}/light/{unique_id}"
        
        topics = []
        
        # Main command topic
        command_topic = f"{base_topic}/set"
        await self.mqtt_client.subscribe(command_topic)
        topics.append(command_topic)
        
        # Brightness commands if supported
        if entity.supports_brightness():
            brightness_topic = f"{base_topic}/brightness/set"
            await self.mqtt_client.subscribe(brightness_topic)
            topics.append(brightness_topic)
        
        logger.debug(f"Subscribed to light commands for {entity.entity_id}: {topics}")
        return topics
    
    async def handle_command(self, device: Device, entity, topic: str, payload: str):
        """Handle incoming MQTT command for light"""
        if topic.endswith('/set'):
            await self._handle_light_command(device, entity, payload)
        elif 'brightness/set' in topic:
            await self._handle_brightness_command(device, entity, payload)
        else:
            logger.warning(f"Unknown light command topic: {topic}")
    
    async def _handle_light_command(self, device: Device, entity, payload: str):
        """Handle light on/off command"""
        try:
            state = payload.upper() == 'ON'
            
            if self.light_controller:
                # Send CoAP command to device
                success = await self.light_controller.set_light_state(device.device_id, entity.entity_id, state)
                if success:
                    logger.info(f"Successfully sent CoAP command to {device.device_id}.{entity.entity_id}: {'on' if state else 'off'}")
                    # Publish updated state
                    await self.publish_state(device, entity)
                else:
                    logger.error(f"Failed to send CoAP command to {device.device_id}.{entity.entity_id}")
            else:
                logger.warning(f"No light controller available for {device.device_id}.{entity.entity_id}")
            
        except Exception as e:
            logger.error(f"Error handling light command for {device.device_id}.{entity.entity_id}: {e}")
    
    async def _handle_brightness_command(self, device: Device, entity, payload: str):
        """Handle light brightness command"""
        try:
            brightness = int(payload)
            if not 0 <= brightness <= 255:
                logger.warning(f"Invalid brightness value: {brightness}")
                return
            
            if self.light_controller:
                # Send CoAP brightness command to device
                success = await self.light_controller.set_light_brightness(device.device_id, entity.entity_id, brightness)
                if success:
                    logger.info(f"Successfully sent CoAP brightness command to {device.device_id}.{entity.entity_id}: {brightness}")
                    
                    # Publish brightness state back
                    unique_id = f"{self.config['homeassistant']['device_name_prefix']}_{entity.entity_id}"
                    base_topic = f"{self.config['mqtt']['base_topic']}/light/{unique_id}"
                    
                    await self.mqtt_client.publish(
                        f"{base_topic}/brightness/state",
                        str(brightness),
                        qos=1,
                        retain=True
                    )
                else:
                    logger.error(f"Failed to send CoAP brightness command to {device.device_id}.{entity.entity_id}")
            else:
                logger.warning(f"No light controller available for {device.device_id}.{entity.entity_id}")
            
        except ValueError:
            logger.warning(f"Invalid brightness value format: {payload}")
        except Exception as e:
            logger.error(f"Error handling brightness command for {device.device_id}.{entity.entity_id}: {e}")
    
    async def remove_from_ha(self, device: Device, entity):
        """Remove light from HomeAssistant"""
        unique_id = f"{self.config['homeassistant']['device_name_prefix']}_{entity.entity_id}"
        discovery_topic = f"{self.config['homeassistant']['discovery_prefix']}/light/{unique_id}/config"
        
        await self.mqtt_client.publish(
            discovery_topic,
            "",
            qos=1,
            retain=True
        )
        
        logger.info(f"Removed light from HomeAssistant: {entity.entity_id}")