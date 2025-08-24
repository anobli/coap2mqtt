import asyncio
import logging
from typing import Dict, List, Optional, Type
from aiomqtt import Client as MQTTClient
from aiomqtt.exceptions import MqttError
from device_registry import Device
from device_handlers import DeviceHandler, LightDeviceHandler

logger = logging.getLogger(__name__)

class HomeAssistantMQTTBridge:
    """
    Generic MQTT bridge that uses device-specific handlers.
    Handles device registration, state publishing, and command routing.
    """
    
    def __init__(self, config: Dict, device_registry):
        self.config = config
        self.device_registry = device_registry
        self.mqtt_client = None
        self.running = False
        self.subscribed_topics = set()
        self.device_handlers: List[DeviceHandler] = []
        self.device_handler_map: Dict[str, DeviceHandler] = {}
    
    def register_device_handler(self, handler_class: Type[DeviceHandler]):
        """Register a device handler class"""
        handler = handler_class(self.config, self.mqtt_client)
        self.device_handlers.append(handler)
    
    def _setup_light_controller(self, light_controller):
        """Setup light controller for light handlers"""
        for handler in self.device_handlers:
            if hasattr(handler, 'set_light_controller'):
                handler.set_light_controller(light_controller)
    
    def _get_handler_for_entity(self, entity: 'Entity') -> Optional[DeviceHandler]:
        """Get the appropriate handler for an entity"""
        for handler in self.device_handlers:
            if handler.can_handle_entity(entity):
                return handler
        return None
    
    async def start(self):
        """Start the MQTT bridge"""
        logger.info("Starting HomeAssistant MQTT bridge")
        self.running = True
        
        try:
            # Connect to MQTT broker
            self.mqtt_client = MQTTClient(
                hostname=self.config['mqtt']['host'],
                port=self.config['mqtt']['port'],
                username=self.config['mqtt'].get('username'),
                password=self.config['mqtt'].get('password'),
                identifier=self.config['mqtt']['client_id']
            )
            
            await self.mqtt_client.__aenter__()
            
            # Register default device handlers
            self.register_device_handler(LightDeviceHandler)
            
            # Update handler references after MQTT client is available
            for handler in self.device_handlers:
                handler.mqtt_client = self.mqtt_client
            
            # Register for device registry callbacks
            self.device_registry.register_callback(self._handle_device_event)
            
            # Start command listener task
            asyncio.create_task(self._listen_for_commands())
            
            logger.info("MQTT bridge started successfully")
            
        except Exception as e:
            logger.error(f"Failed to start MQTT bridge: {e}")
            raise
    
    async def stop(self):
        """Stop the MQTT bridge"""
        logger.info("Stopping MQTT bridge")
        self.running = False
        
        if self.mqtt_client:
            try:
                await self.mqtt_client.__aexit__(None, None, None)
            except Exception as e:
                logger.error(f"Error stopping MQTT client: {e}")
    
    async def _handle_device_event(self, event: str, device: Device, entity: Optional['Entity'] = None):
        """Handle device registry events - now entity-based"""
        try:
            if event == 'registered':
                # Device registered - handle all its entities
                await self._handle_device_registered(device)
                
            elif event == 'entity_registered':
                # Single entity registered
                if entity:
                    await self._handle_entity_registered(device, entity)
                
            elif event == 'updated':
                # Device updated - refresh all entities
                await self._handle_device_updated(device)
                
            elif event == 'online':
                # Device came online - update all entity availability
                await self._handle_device_online(device)
                
            elif event == 'offline':
                # Device went offline - update all entity availability
                await self._handle_device_offline(device)
                
            elif event == 'removed':
                # Device removed - remove all entities from HA
                await self._handle_device_removed(device)
                
        except Exception as e:
            logger.error(f"Error handling device event {event} for {device.device_id}: {e}")
    
    async def _handle_device_registered(self, device: Device):
        """Handle when a device is registered - process all its entities"""
        for entity in device.entities:
            await self._handle_entity_registered(device, entity)
    
    async def _handle_entity_registered(self, device: Device, entity: 'Entity'):
        """Handle when an entity is registered"""
        handler = self._get_handler_for_entity(entity)
        if not handler:
            logger.warning(f"No handler found for entity type {entity.get_type_name()}: {entity.entity_id}")
            return
        
        # Publish discovery configuration
        await handler.publish_discovery(device, entity)
        
        # Publish initial state
        await handler.publish_state(device, entity)
        
        # Subscribe to commands
        topics = await handler.subscribe_to_commands(device, entity)
        self.subscribed_topics.update(topics)
        
        # Track entity handler
        self.device_handler_map[entity.entity_id] = handler
        
        logger.info(f"Entity {entity.entity_id} ({entity.get_type_name()}) registered in HomeAssistant")
    
    async def _handle_device_updated(self, device: Device):
        """Handle when a device is updated - refresh all entity states"""
        for entity in device.entities:
            handler = self.device_handler_map.get(entity.entity_id)
            if handler:
                await handler.publish_state(device, entity)
    
    async def _handle_device_online(self, device: Device):
        """Handle when a device comes online - update all entity availability"""
        for entity in device.entities:
            handler = self.device_handler_map.get(entity.entity_id)
            if handler:
                await handler.publish_availability(device, entity, True)
                await handler.publish_state(device, entity)
    
    async def _handle_device_offline(self, device: Device):
        """Handle when a device goes offline - update all entity availability"""
        for entity in device.entities:
            handler = self.device_handler_map.get(entity.entity_id)
            if handler:
                await handler.publish_availability(device, entity, False)
    
    async def _handle_device_removed(self, device: Device):
        """Handle when a device is removed - remove all entities from HA"""
        for entity in device.entities:
            handler = self.device_handler_map.get(entity.entity_id)
            if handler:
                await handler.remove_from_ha(device, entity)
                self.device_handler_map.pop(entity.entity_id, None)
    
    async def _listen_for_commands(self):
        """Listen for MQTT commands and route to appropriate handlers"""
        try:
            async for message in self.mqtt_client.messages:
                if not self.running:
                    break
                
                await self._route_command(str(message.topic), message.payload.decode())
                
        except Exception as e:
            logger.error(f"Error in command listener: {e}")
    
    async def _route_command(self, topic: str, payload: str):
        """Route incoming MQTT command to appropriate entity handler"""
        try:
            # Parse topic to extract entity ID
            topic_parts = topic.split('/')
            if len(topic_parts) < 4:
                logger.warning(f"Invalid command topic format: {topic}")
                return
            
            # Extract unique_id from topic (entity-based)
            unique_id = topic_parts[-2] if topic_parts[-1] == 'set' else topic_parts[-3]
            
            # Find entity by unique_id
            prefix = f"{self.config['homeassistant']['device_name_prefix']}_"
            if not unique_id.startswith(prefix):
                logger.warning(f"Command for unknown entity prefix: {unique_id}")
                return
            
            entity_id = unique_id[len(prefix):]
            device, entity = self.device_registry.get_entity_with_device(entity_id)
            
            if not device or not entity:
                logger.warning(f"Command for unknown entity: {entity_id}")
                return
            
            # Get handler and route command
            handler = self.device_handler_map.get(entity_id)
            if not handler:
                logger.warning(f"No handler found for entity: {entity_id}")
                return
            
            await handler.handle_command(device, entity, topic, payload)
                
        except Exception as e:
            logger.error(f"Error routing MQTT command: {e}")