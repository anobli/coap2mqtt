import asyncio
import json
import logging
from typing import Dict, Optional, Any
from aiocoap import Context, Message, Code

logger = logging.getLogger(__name__)

class CoAPClient:
    """
    Generic CoAP client for sending requests to registered devices.
    Provides low-level CoAP communication functionality.
    """
    
    def __init__(self, config: Dict):
        self.config = config
        self.context = None
        self.device_registry = None
        
    async def start(self):
        """Initialize the CoAP client context"""
        try:
            self.context = await Context.create_client_context()
            logger.info("CoAP client initialized")
        except Exception as e:
            logger.error(f"Failed to initialize CoAP client: {e}")
            raise
    
    async def stop(self):
        """Shutdown the CoAP client context"""
        if self.context:
            try:
                await self.context.shutdown()
                logger.info("CoAP client shutdown")
            except Exception as e:
                logger.error(f"Error shutting down CoAP client: {e}")
    
    def set_device_registry(self, device_registry):
        """Set reference to device registry for looking up device IPs"""
        self.device_registry = device_registry
    
    async def get_json(self, device_id: str, path: str) -> Optional[Dict[str, Any]]:
        """
        Send CoAP GET request and parse JSON response
        
        Args:
            device_id: The device identifier
            path: The CoAP path (e.g., "light1/state")
            
        Returns:
            Dict with parsed JSON, or None if failed
        """
        if not self.context:
            logger.error("CoAP client not initialized")
            return None
            
        try:
            # Get device from registry
            device = self.device_registry.get_device(device_id)
            if not device:
                logger.error(f"Device {device_id} not found in registry")
                return None
            
            device_ip = device.ip
            if not device_ip:
                logger.error(f"No IP address for device {device_id}")
                return None
            
            # Construct CoAP URI
            uri = f"coap://{device_ip}/{path}"
            print(f"DTC: {uri}")
            
            # Create and send GET request
            request = Message(code=Code.GET, uri=uri)
            
            logger.debug(f"Sending CoAP GET to {uri}")
            
            # Send request with timeout
            response = await asyncio.wait_for(
                self.context.request(request).response,
                timeout=self.config['coap'].get('request_timeout', 10)
            )
            
            if response.code.is_successful():
                # Parse JSON response
                try:
                    data = json.loads(response.payload.decode())
                    logger.debug(f"Got JSON response from {device_id}/{path}: {data}")
                    return data
                except json.JSONDecodeError as e:
                    logger.error(f"Invalid JSON response from {device_id}/{path}: {e}")
                    return None
            else:
                logger.warning(f"CoAP GET failed for {device_id}/{path}: {response.code}")
                return None
                
        except asyncio.TimeoutError:
            logger.warning(f"CoAP GET timeout for {device_id}/{path}")
            return None
        except Exception as e:
            logger.error(f"CoAP GET error for {device_id}/{path}: {e}")
            return None
    
    async def put_json(self, device_id: str, path: str, data: Dict[str, Any]) -> bool:
        """
        Send CoAP PUT request with JSON payload
        
        Args:
            device_id: The device identifier
            path: The CoAP path (e.g., "light1/state")
            data: JSON data to send
            
        Returns:
            True if successful, False otherwise
        """
        if not self.context:
            logger.error("CoAP client not initialized")
            return False
            
        try:
            # Get device from registry
            device = self.device_registry.get_device(device_id)
            if not device:
                logger.error(f"Device {device_id} not found in registry")
                return False
            
            device_ip = device.ip
            if not device_ip:
                logger.error(f"No IP address for device {device_id}")
                return False
            
            # Construct CoAP URI
            uri = f"coap://{device_ip}/{path}"
            
            # Prepare JSON payload
            payload = json.dumps(data).encode()
            
            # Create and send PUT request
            request = Message(code=Code.PUT, uri=uri, payload=payload)
            request.opt.content_format = 50  # application/json
            
            logger.debug(f"Sending CoAP PUT to {uri} with payload: {data}")
            
            # Send request with timeout
            response = await asyncio.wait_for(
                self.context.request(request).response,
                timeout=self.config['coap'].get('request_timeout', 10)
            )
            
            if response.code.is_successful():
                logger.info(f"Successfully sent CoAP PUT to {device_id}/{path}: {data}")
                return True
            else:
                logger.warning(f"CoAP PUT failed for {device_id}/{path}: {response.code}")
                return False
                
        except asyncio.TimeoutError:
            logger.warning(f"CoAP PUT timeout for {device_id}/{path}")
            return False
        except Exception as e:
            logger.error(f"CoAP PUT error for {device_id}/{path}: {e}")
            return False
    
    async def ping_device(self, device_id: str) -> bool:
        """
        Ping device to check if it's reachable
        
        Args:
            device_id: The device identifier
            
        Returns:
            True if device responds, False otherwise
        """
        if not self.context:
            logger.error("CoAP client not initialized")
            return False
            
        try:
            # Get device from registry
            device = self.device_registry.get_device(device_id)
            if not device:
                logger.error(f"Device {device_id} not found in registry")
                return False
            
            device_ip = device.ip
            if not device_ip:
                logger.error(f"No IP address for device {device_id}")
                return False
            
            # Send ping to well-known core resource
            uri = f"coap://{device_ip}/.well-known/core"
            request = Message(code=Code.GET, uri=uri)
            
            logger.debug(f"Pinging device {device_id} at {device_ip}")
            
            # Send request with shorter timeout for ping
            response = await asyncio.wait_for(
                self.context.request(request).response,
                timeout=5
            )
            
            if response.code.is_successful():
                logger.debug(f"Device {device_id} is reachable")
                return True
            else:
                logger.debug(f"Device {device_id} ping failed: {response.code}")
                return False
                
        except asyncio.TimeoutError:
            logger.debug(f"Device {device_id} ping timeout")
            return False
        except Exception as e:
            logger.debug(f"Device {device_id} ping error: {e}")
            return False