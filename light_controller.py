import logging
from typing import Dict, Optional, Any
from coap_client import CoAPClient

logger = logging.getLogger(__name__)

class LightController:
    """
    Light-specific CoAP controller that uses separate URIs for state and brightness.
    
    Uses the following URI patterns:
    - GET/PUT /${entity_id}/state - for on/off state ({"state": true/false})
    - GET/PUT /${entity_id}/brightness - for brightness level ({"brightness": 0-255})
    """
    
    def __init__(self, coap_client: CoAPClient):
        self.coap_client = coap_client
    
    async def get_light_state(self, device_id: str, entity_id: str) -> Optional[Dict[str, Any]]:
        """
        Get current light on/off state from device
        
        Args:
            device_id: The device identifier
            entity_id: The entity identifier (light ID)
            
        Returns:
            Dict with state info: {"state": true/false}, or None if failed
        """
        return await self.coap_client.get_json(device_id, f"{entity_id}/state")
    
    async def set_light_state(self, device_id: str, entity_id: str, state: bool) -> bool:
        """
        Set light on/off state
        
        Args:
            device_id: The device identifier
            entity_id: The entity identifier (light ID)
            state: True for on, False for off
            
        Returns:
            True if successful, False otherwise
        """
        payload = {"state": int(state)}
        logger.info(f"TEST: {entity_id}/state")
        success = await self.coap_client.put_json(device_id, f"{entity_id}/state", payload)
        
        if success:
            logger.info(f"Light {device_id}.{entity_id} turned {'on' if state else 'off'}")
        
        return success
    
    async def get_light_brightness(self, device_id: str, entity_id: str) -> Optional[int]:
        """
        Get current light brightness level
        
        Args:
            device_id: The device identifier
            entity_id: The entity identifier (light ID)
            
        Returns:
            Brightness level (0-100), or None if failed or not supported
        """
        response = await self.coap_client.get_json(device_id, f"{entity_id}/brightness")
        
        if response and "brightness" in response:
            brightness = response["brightness"]
            if isinstance(brightness, int) and 0 <= brightness <= 100:
                return brightness
            else:
                logger.warning(f"Invalid brightness value from {device_id}.{entity_id}: {brightness}")
        
        return None
    
    async def set_light_brightness(self, device_id: str, entity_id: str, brightness: int) -> bool:
        """
        Set light brightness level
        
        Args:
            device_id: The device identifier
            entity_id: The entity identifier (light ID)
            brightness: Brightness level (0-255)
            
        Returns:
            True if successful, False otherwise
        """
        if not 0 <= brightness <= 255:
            logger.error(f"Invalid brightness value: {brightness} (must be 0-255)")
            return False
        
        payload = {"brightness": brightness}
        success = await self.coap_client.put_json(device_id, f"{entity_id}/brightness", payload)
        
        if success:
            logger.info(f"Light {device_id}.{entity_id} brightness set to {brightness}")
        
        return success
    
    async def get_full_light_status(self, device_id: str, entity_id: str) -> Optional[Dict[str, Any]]:
        """
        Get complete light status (state and brightness if supported)
        
        Args:
            device_id: The device identifier
            entity_id: The entity identifier (light ID)
            
        Returns:
            Dict with full status: {"state": bool, "brightness": int}, or None if failed
        """
        # Get state first
        state_info = await self.get_light_state(device_id, entity_id)
        if not state_info:
            return None
        
        result = {"state": state_info.get("state", False)}
        
        # Try to get brightness (optional)
        brightness = await self.get_light_brightness(device_id, entity_id)
        if brightness is not None:
            result["brightness"] = brightness
        
        return result
    
    async def turn_on(self, device_id: str, entity_id: str, brightness: Optional[int] = None) -> bool:
        """
        Turn light on, optionally setting brightness
        
        Args:
            device_id: The device identifier
            entity_id: The entity identifier (light ID)
            brightness: Optional brightness level (0-255)
            
        Returns:
            True if successful, False otherwise
        """
        # Turn on the light first
        if not await self.set_light_state(device_id, entity_id, True):
            return False
        
        # Set brightness if specified
        if brightness is not None:
            return await self.set_light_brightness(device_id, entity_id, brightness)
        
        return True
    
    async def turn_off(self, device_id: str, entity_id: str) -> bool:
        """
        Turn light off
        
        Args:
            device_id: The device identifier
            entity_id: The entity identifier (light ID)
            
        Returns:
            True if successful, False otherwise
        """
        return await self.set_light_state(device_id, entity_id, False)
    
    async def check_brightness_support(self, device_id: str, entity_id: str) -> bool:
        """
        Check if device supports brightness control
        
        Args:
            device_id: The device identifier
            entity_id: The entity identifier (light ID)
            
        Returns:
            True if brightness is supported, False otherwise
        """
        brightness = await self.get_light_brightness(device_id, entity_id)
        return brightness is not None