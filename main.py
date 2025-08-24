#!/usr/bin/env python3
"""
CoAP to MQTT Bridge for Home Automation

This bridge connects CoAP devices (like Zephyr-based lights) to HomeAssistant
via MQTT discovery protocol.
"""

import asyncio
import logging
import signal
import sys
from typing import Optional, List

from config_manager import ConfigManager
from discovery import CoAPDiscoveryServer
from device_registry import DeviceRegistry
from mqtt_bridge import HomeAssistantMQTTBridge
from coap_client import CoAPClient
from light_controller import LightController

logger = logging.getLogger(__name__)

class CoAP2MQTTBridge:
    """Main application class for CoAP to MQTT bridge"""
    
    def __init__(self, config_file: str = 'config.yaml'):
        self.config_manager = ConfigManager(config_file)
        self.config = {}
        self.discovery_server: Optional[CoAPDiscoveryServer] = None
        self.device_registry: Optional[DeviceRegistry] = None
        self.mqtt_bridge: Optional[HomeAssistantMQTTBridge] = None
        self.coap_client: Optional[CoAPClient] = None
        self.light_controller: Optional[LightController] = None
        self.running = False
        
    async def start(self):
        """Start the CoAP to MQTT bridge"""
        try:
            # Load and validate configuration
            self.config = self.config_manager.load_config()
            if not self.config_manager.validate_config():
                logger.error("Configuration validation failed")
                return False
            
            # Setup logging
            self._setup_logging()
            
            logger.info("Starting CoAP to MQTT Bridge")
            logger.info(f"MQTT Broker: {self.config['mqtt']['host']}:{self.config['mqtt']['port']}")
            logger.info(f"CoAP Server Port: {self.config['coap']['server_port']}")
            logger.info(f"HomeAssistant Discovery: {self.config['homeassistant']['discovery_prefix']}")
            
            # Initialize components
            self.device_registry = DeviceRegistry(self.config)
            
            # Load persisted devices and handle orphans
            await self._load_persisted_devices()
            
            # Initialize CoAP client and light controller
            self.coap_client = CoAPClient(self.config)
            await self.coap_client.start()
            self.coap_client.set_device_registry(self.device_registry)
            
            self.light_controller = LightController(self.coap_client)
            
            self.mqtt_bridge = HomeAssistantMQTTBridge(self.config, self.device_registry)
            self.discovery_server = CoAPDiscoveryServer(self.config, self._handle_discovery_event)
            
            # Start services
            await self.mqtt_bridge.start()
            
            # Set light controller in MQTT bridge handlers
            self.mqtt_bridge._setup_light_controller(self.light_controller)
            
            await self.discovery_server.start()
            
            # Start auto-save task for device registry
            await self.device_registry.start_auto_save_task()
            
            self.running = True
            logger.info("CoAP to MQTT Bridge started successfully")
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to start bridge: {e}")
            await self.stop()
            return False
    
    async def stop(self):
        """Stop the CoAP to MQTT bridge"""
        logger.info("Stopping CoAP to MQTT Bridge")
        self.running = False
        
        # Stop services in reverse order
        if self.device_registry:
            try:
                await self.device_registry.stop_auto_save_task()
            except Exception as e:
                logger.error(f"Error stopping device registry auto-save: {e}")
        
        if self.discovery_server:
            try:
                await self.discovery_server.stop()
            except Exception as e:
                logger.error(f"Error stopping discovery server: {e}")
        
        if self.mqtt_bridge:
            try:
                await self.mqtt_bridge.stop()
            except Exception as e:
                logger.error(f"Error stopping MQTT bridge: {e}")
        
        if self.coap_client:
            try:
                await self.coap_client.stop()
            except Exception as e:
                logger.error(f"Error stopping CoAP client: {e}")
        
        logger.info("CoAP to MQTT Bridge stopped")
    
    async def _load_persisted_devices(self):
        """Load persisted devices and clean up orphaned HomeAssistant entities"""
        if not self.device_registry:
            return
        
        try:
            # Load devices from persistent storage
            result = await self.device_registry.load_devices_from_file()
            loaded_devices = result['loaded_devices']
            orphaned_entities = result['orphaned_entities']
            
            if loaded_devices:
                logger.info(f"Loaded {len(loaded_devices)} devices from persistent storage")
                
                # Initialize MQTT bridge temporarily for orphan cleanup if needed
                if orphaned_entities and not self.mqtt_bridge:
                    logger.info(f"Initializing MQTT bridge for orphan cleanup of {len(orphaned_entities)} entities")
                    temp_mqtt_bridge = HomeAssistantMQTTBridge(self.config, self.device_registry)
                    await temp_mqtt_bridge.start()
                    
                    # Clean up orphaned entities
                    await self._cleanup_orphaned_entities(temp_mqtt_bridge, orphaned_entities)
                    
                    # Stop temporary MQTT bridge
                    await temp_mqtt_bridge.stop()
                    
                elif orphaned_entities and self.mqtt_bridge:
                    # Use existing MQTT bridge for cleanup
                    await self._cleanup_orphaned_entities(self.mqtt_bridge, orphaned_entities)
            
            elif orphaned_entities:
                logger.warning(f"Found {len(orphaned_entities)} orphaned entities but no devices to load")
                
        except Exception as e:
            logger.error(f"Error loading persisted devices: {e}")
    
    async def _cleanup_orphaned_entities(self, mqtt_bridge, orphaned_entities: List[str]):
        """Clean up orphaned entities from HomeAssistant"""
        if not orphaned_entities:
            return
        
        logger.info(f"Cleaning up {len(orphaned_entities)} orphaned entities from HomeAssistant")
        
        try:
            device_name_prefix = self.config['homeassistant']['device_name_prefix']
            discovery_prefix = self.config['homeassistant']['discovery_prefix']
            base_topic = self.config['mqtt']['base_topic']
            
            for entity_id in orphaned_entities:
                try:
                    # Generate the unique_id that would have been used
                    unique_id = f"{device_name_prefix}_{entity_id}"
                    
                    # Try to clean up as different entity types (since we don't know the type)
                    entity_types = ['light', 'sensor', 'binary_sensor', 'switch']
                    
                    for entity_type in entity_types:
                        discovery_topic = f"{discovery_prefix}/{entity_type}/{unique_id}/config"
                        
                        # Publish empty discovery message to remove from HA
                        await mqtt_bridge.mqtt_client.publish(
                            discovery_topic,
                            "",
                            qos=1,
                            retain=True
                        )
                        
                        logger.debug(f"Sent removal message for {entity_type}/{unique_id}")
                    
                    logger.info(f"Cleaned up orphaned entity: {entity_id}")
                    
                except Exception as e:
                    logger.warning(f"Failed to cleanup orphaned entity {entity_id}: {e}")
            
            # Give some time for MQTT messages to be processed
            await asyncio.sleep(1)
            
            logger.info(f"Finished cleaning up {len(orphaned_entities)} orphaned entities")
            
        except Exception as e:
            logger.error(f"Error during orphaned entity cleanup: {e}")
    
    async def _handle_discovery_event(self, event: str, device_id: str, device_info: dict):
        """Handle events from the CoAP discovery server"""
        try:
            if event == 'register':
                # Register device with registry
                device_info['device_id'] = device_id
                await self.device_registry.register_device(device_info)
                
            elif event == 'heartbeat':
                # Update device activity
                await self.device_registry.heartbeat_device(device_id, device_info.get('status'))
                
            elif event == 'offline':
                # Mark device as offline
                await self.device_registry.mark_device_offline(device_id)
                
        except Exception as e:
            logger.error(f"Error handling discovery event {event} for {device_id}: {e}")
    
    def _setup_logging(self):
        """Setup logging configuration"""
        log_level = getattr(logging, self.config['logging']['level'].upper(), logging.INFO)
        log_format = self.config['logging']['format']
        
        # Configure root logger
        logging.basicConfig(
            level=log_level,
            format=log_format,
            handlers=[
                logging.StreamHandler(sys.stdout)
            ]
        )
        
        # Set specific logger levels
        logging.getLogger('aiocoap').setLevel(logging.WARNING)
        logging.getLogger('asyncio').setLevel(logging.WARNING)
        
        logger.info(f"Logging configured: level={self.config['logging']['level']}")
    
    async def run_forever(self):
        """Run the bridge until interrupted"""
        if not await self.start():
            return 1
        
        try:
            # Wait for termination signal
            while self.running:
                await asyncio.sleep(1)
                
                # Print status every 5 minutes
                if hasattr(self, '_last_status_time'):
                    if asyncio.get_event_loop().time() - self._last_status_time > 300:
                        self._print_status()
                        self._last_status_time = asyncio.get_event_loop().time()
                else:
                    self._last_status_time = asyncio.get_event_loop().time()
                    
        except KeyboardInterrupt:
            logger.info("Received keyboard interrupt")
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
        finally:
            await self.stop()
            
        return 0
    
    def _print_status(self):
        """Print current bridge status"""
        if self.device_registry:
            counts = self.device_registry.get_device_count()
            device_counts = counts['devices']
            entity_counts = counts['entities']
            logger.info(f"Status: {device_counts['online']}/{device_counts['total']} devices online, "
                       f"{entity_counts['total']} entities total, "
                       f"lights: {entity_counts['lights']}, sensors: {entity_counts['sensors']}, "
                       f"switches: {entity_counts['switches']}, "
                       f"types: {entity_counts['by_type']}")


def setup_signal_handlers(bridge: CoAP2MQTTBridge):
    """Setup signal handlers for graceful shutdown"""
    def signal_handler(signum, frame):
        logger.info(f"Received signal {signum}")
        bridge.running = False
    
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


async def handle_remove_all_devices(bridge: CoAP2MQTTBridge):
    """Handle the remove-all-devices command"""
    try:
        # Load configuration
        bridge.config = bridge.config_manager.load_config()
        if not bridge.config_manager.validate_config():
            logger.error("Configuration validation failed")
            return 1
        
        # Setup logging
        bridge._setup_logging()
        
        # Check if device removal is enabled
        if not bridge.config.get('development', {}).get('allow_device_removal', False):
            logger.error("Device removal is disabled in configuration. Set 'development.allow_device_removal: true' to enable.")
            return 1
        
        logger.info("Starting device removal process...")
        
        # Initialize minimal components needed for device removal
        bridge.device_registry = DeviceRegistry(bridge.config)
        bridge.mqtt_bridge = HomeAssistantMQTTBridge(bridge.config, bridge.device_registry)
        
        # Start MQTT bridge to enable removal from HomeAssistant
        await bridge.mqtt_bridge.start()
        
        # Remove all devices
        removed_count = await bridge.device_registry.remove_all_devices()
        
        # Give some time for MQTT messages to be sent
        await asyncio.sleep(2)
        
        # Stop MQTT bridge
        await bridge.mqtt_bridge.stop()
        
        if removed_count > 0:
            logger.info(f"Successfully removed {removed_count} devices from HomeAssistant")
            return 0
        else:
            logger.info("No devices found to remove")
            return 0
            
    except Exception as e:
        logger.error(f"Error during device removal: {e}")
        return 1


async def main():
    """Main application entry point"""
    import argparse
    
    parser = argparse.ArgumentParser(description='CoAP to MQTT Bridge for Home Automation')
    parser.add_argument('-c', '--config', default='config.yaml',
                       help='Configuration file path (default: config.yaml)')
    parser.add_argument('-v', '--verbose', action='store_true',
                       help='Enable verbose logging')
    parser.add_argument('--remove-all-devices', action='store_true',
                       help='Remove all devices from HomeAssistant and exit (development only)')
    
    args = parser.parse_args()
    
    # Create bridge
    bridge = CoAP2MQTTBridge(args.config)
    
    # Override log level if verbose
    if args.verbose:
        bridge.config_manager.config['logging']['level'] = 'DEBUG'
    
    # Handle remove-all-devices command
    if args.remove_all_devices:
        return await handle_remove_all_devices(bridge)
    
    # Setup signal handlers for normal operation
    setup_signal_handlers(bridge)
    
    # Run bridge
    return await bridge.run_forever()


if __name__ == '__main__':
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\nShutdown requested by user")
        sys.exit(0)
    except Exception as e:
        print(f"Fatal error: {e}")
        sys.exit(1)