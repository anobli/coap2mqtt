import asyncio
import logging
import json
import time
from typing import Dict, List, Optional, Callable
from aiocoap import Context, Message, Code, resource
import aiocoap.numbers.codes as codes
from well_known_core import register_resource, unregister_resource, WellKnownCoreResource

logger = logging.getLogger(__name__)

class CoAPDiscoveryServer:
    """
    CoAP discovery server that receives device registrations.
    
    All devices (lights, sensors, etc.) will act as CoAP clients and PUT
    to our discovery server to register themselves and their capabilities.
    """
    
    def __init__(self, config: Dict, device_callback: Optional[Callable] = None):
        self.config = config
        self.device_callback = device_callback
        self.context = None
        self.running = False
        self.registered_devices = {}
        
    async def start(self):
        """Start the CoAP discovery server"""
        logger.info(f"Starting CoAP discovery server on port {self.config['coap']['server_port']}")
        self.running = True
        
        # Register our resources with the well-known core registry
        self._register_discovery_resources()
        
        # Create CoAP server context
        root = resource.Site()
        
        # Add well-known core resource for discovery
        root.add_resource(['.well-known', 'core'], WellKnownCoreResource())
        
        # Add discovery resources
        root.add_resource(['discovery', 'version'], VersionResource())
        root.add_resource(['discovery', 'register'], DeviceRegistrationResource(self._handle_device_event))
        root.add_resource(['discovery', 'heartbeat'], HeartbeatResource(self._handle_device_event))
        
        # Create server contexts for both IPv4 and IPv6 with multicast support
        port = self.config['coap']['server_port']
        multicast_groups = self.config['coap'].get('multicast_groups', {})
        
        # Get network interfaces for multicast from config or auto-detect  
        configured_interfaces = self.config['coap'].get('interfaces', [])
        
        if configured_interfaces:
            # Use configured interfaces
            interfaces = []
            for iface in configured_interfaces:
                # Convert to (multicast_address, interface) tuple format if needed
                if isinstance(iface, str):
                    interfaces.append(iface)
                else:
                    interfaces.append(iface)
            logger.info(f"Using configured interfaces for multicast: {interfaces}")
        else:
            # Auto-detect available network interfaces
            import netifaces
            interfaces = []
            try:
                all_interfaces = netifaces.interfaces()
                # Add all usable interfaces (excluding docker interfaces)
                for iface in all_interfaces:
                    if not iface.startswith('docker'):
                        interfaces.append(("ff02::fd", iface))
                        interfaces.append(("224.0.1.187", iface))
                
                if not interfaces:
                    # Fallback to all interfaces if none found
                    interfaces = ['0']  # Use interface index 0 as fallback
                    
                logger.info(f"Auto-detected network interfaces for multicast: {interfaces}")
                
            except ImportError:
                logger.warning("netifaces not available, using default interface")
                interfaces = ['0']  # Use default interface
            except Exception as e:
                logger.warning(f"Error detecting interfaces: {e}, using default")
                interfaces = ['0']
        # Create server context with multicast support
        try:
            # Create context with multicast on available interfaces
            # Using interface names triggers automatic joining of 'all CoAP nodes' groups
            self.context = await Context.create_server_context(
                root,
                bind=('0.0.0.0', port),
                multicast=interfaces  # Limit to first 2 interfaces to avoid issues
            )
            self.context_ipv4 = self.context
            logger.info(f"CoAP server listening on IPv4: 0.0.0.0:{port}")
            logger.info(f"Joined multicast groups on interfaces: {interfaces[:2]}")
            
        except Exception as e:
            logger.warning(f"Failed to bind IPv4 CoAP server with multicast: {e}")
            # Fallback without multicast
            try:
                self.context = await Context.create_server_context(
                    root,
                    bind=('0.0.0.0', port)
                )
                self.context_ipv4 = self.context
                logger.info(f"CoAP server listening on IPv4: 0.0.0.0:{port} (unicast only)")
            except Exception as e2:
                logger.warning(f"Failed to bind IPv4 CoAP server: {e2}")
                self.context_ipv4 = None
        
        try:
            # Also try IPv6 context with multicast
            self.context_ipv6 = await Context.create_server_context(
                root,
                bind=('::', port),
                multicast=interfaces
            )  
            logger.info(f"CoAP server listening on IPv6: [::]:{port}")
            logger.info(f"IPv6 multicast enabled on interfaces: {interfaces[:2]}")
            
        except Exception as e:
            logger.warning(f"Failed to bind IPv6 CoAP server with multicast: {e}")
            # Fallback without multicast
            try:
                self.context_ipv6 = await Context.create_server_context(
                    root,
                    bind=('::', port)
                )  
                logger.info(f"CoAP server listening on IPv6: [::]:{port} (unicast only)")
            except Exception as e2:
                logger.warning(f"Failed to bind IPv6 CoAP server: {e2}")
                self.context_ipv6 = None
        
        # Ensure at least one context was created
        if not self.context_ipv4 and not self.context_ipv6:
            raise RuntimeError("Failed to bind CoAP server to both IPv4 and IPv6")
        
        # Ensure we have a main context reference for backward compatibility
        if not hasattr(self, 'context') or not self.context:
            self.context = self.context_ipv4 or self.context_ipv6
        
        # Start cleanup task for stale devices
        asyncio.create_task(self._cleanup_stale_devices())
        
        logger.info("CoAP discovery server started successfully")
    
    async def stop(self):
        """Stop the discovery server"""
        logger.info("Stopping CoAP discovery server")
        self.running = False
        
        # Unregister our resources from the well-known core registry
        self._unregister_discovery_resources()
        
        # Shutdown both IPv4 and IPv6 contexts
        if hasattr(self, 'context_ipv4') and self.context_ipv4:
            try:
                await self.context_ipv4.shutdown()
            except Exception as e:
                logger.warning(f"Error shutting down IPv4 context: {e}")
        
        if hasattr(self, 'context_ipv6') and self.context_ipv6:
            try:
                await self.context_ipv6.shutdown()
            except Exception as e:
                logger.warning(f"Error shutting down IPv6 context: {e}")
        
        # For backward compatibility
        if self.context:
            try:
                await self.context.shutdown()
            except Exception as e:
                logger.warning(f"Error shutting down main context: {e}")
    
    async def update_device_activity(self, device_id: str, source_ip: str):
        """
        Update device last_seen timestamp for any CoAP activity.
        This acts as an implicit heartbeat mechanism.
        """
        if device_id in self.registered_devices:
            self.registered_devices[device_id]['last_seen'] = time.time()
            self.registered_devices[device_id]['ip'] = source_ip.split(':')[0] if ':' in source_ip else source_ip  # Update IP in case it changed
            logger.debug(f"Updated activity for device: {device_id}")
            return True
        return False
    
    async def _handle_device_event(self, event_type: str, device_id: str, device_info: Dict):
        """Handle device registration/heartbeat events"""
        current_time = time.time()
        
        if event_type == 'register':
            # New device registration
            device_info['last_seen'] = current_time
            device_info['first_seen'] = current_time
            self.registered_devices[device_id] = device_info
            
            logger.info(f"Device registered: {device_id} ({device_info.get('type', 'unknown')}) from {device_info.get('ip')}")
            
        elif event_type == 'heartbeat':
            # Explicit device heartbeat
            if device_id in self.registered_devices:
                self.registered_devices[device_id]['last_seen'] = current_time
                ip = device_info.get('ip', self.registered_devices[device_id]['ip'])
                self.registered_devices[device_id]['ip'] = ip.split(':')[0] if ':' in ip else ip
                logger.debug(f"Explicit heartbeat from device: {device_id}")
            else:
                logger.warning(f"Heartbeat from unregistered device: {device_id}")
                return
        
        # Notify callback
        if self.device_callback:
            await self.device_callback(event_type, device_id, device_info)
    
    async def _cleanup_stale_devices(self):
        """Remove devices that haven't been active within their heartbeat interval"""
        while self.running:
            try:
                current_time = time.time()
                default_timeout = self.config['coap'].get('default_device_timeout', 300)  # 5 minutes default
                
                stale_devices = []
                for device_id, device_info in self.registered_devices.items():
                    # Use device-specific heartbeat interval, or default if not specified or heartbeat disabled
                    heartbeat_interval = device_info.get('heartbeat_interval', 0)
                    if heartbeat_interval <= 0:
                        # No heartbeat required, use default timeout
                        timeout = default_timeout
                    else:
                        # Use 2x heartbeat interval as timeout threshold
                        timeout = heartbeat_interval * 2
                    
                    if current_time - device_info['last_seen'] > timeout:
                        stale_devices.append(device_id)
                
                for device_id in stale_devices:
                    logger.info(f"Removing stale device: {device_id}")
                    device_info = self.registered_devices.pop(device_id)
                    
                    if self.device_callback:
                        await self.device_callback('offline', device_id, device_info)
                
                await asyncio.sleep(60)  # Check every minute
                
            except Exception as e:
                logger.error(f"Error in cleanup task: {e}")
                await asyncio.sleep(60)
    
    def get_registered_devices(self) -> Dict:
        """Get all currently registered devices"""
        return self.registered_devices.copy()
    
    def _register_discovery_resources(self):
        """Register discovery server resources with the well-known core registry"""
        register_resource(
            '/discovery/version',
            content_type=0,  # text/plain
            title='Discovery Protocol Version',
            methods=['GET']
        )
        
        register_resource(
            '/discovery/register',
            content_type=0,  # text/plain
            title='Device Registration',
            methods=['PUT']
        )
        
        register_resource(
            '/discovery/heartbeat',
            content_type=0,  # text/plain
            title='Device Heartbeat',
            methods=['PUT']
        )
        
        logger.debug("Registered discovery resources with well-known core")
    
    def _unregister_discovery_resources(self):
        """Unregister discovery server resources from the well-known core registry"""
        unregister_resource('/discovery/version')
        unregister_resource('/discovery/register')
        unregister_resource('/discovery/heartbeat')
        
        logger.debug("Unregistered discovery resources from well-known core")


class VersionResource(resource.Resource):
    """
    CoAP resource: GET /discovery/version
    
    Returns the discovery server protocol version.
    Devices check this first to ensure compatibility.
    """
    
    async def render_get(self, request):
        version_info = {
            'major': 1,
            'minor': 0
        }
        
        return Message(code=codes.CONTENT, payload=json.dumps(version_info).encode())


class DeviceRegistrationResource(resource.Resource):
    """
    CoAP resource: PUT /discovery/register
    
    Devices send registration information including:
    - device_id: unique identifier
    - manufacturer: device manufacturer
    - firmware_version: firmware version
    - hardware_version: hardware version
    - entities: list of entities with their types and capabilities
    - heartbeat_interval: seconds between heartbeats (0 = no heartbeat needed)
    
    Example payload:
    {
        "device_id": "kitchen_panel",
        "manufacturer": "MyCompany",
        "firmware_version": "1.0.0",
        "entities": [
            {
                "entity_id": "light1",
                "type": 1,  // EntityType.LIGHT
                "capabilities": 5  // ON_OFF | BRIGHTNESS
            },
            {
                "entity_id": "switch1",
                "type": 3,  // EntityType.SWITCH
                "capabilities": 1   // ON_OFF
            }
        ],
        "heartbeat_interval": 60
    }
    """
    
    def __init__(self, event_callback: Callable):
        super().__init__()
        self.event_callback = event_callback
    
    async def render_put(self, request):
        try:
            # Parse registration payload
            logger.debug(f"Registration payload: {request.payload}")
            payload = json.loads(request.payload.decode())
            
            # Validate required fields
            device_id = payload.get('device_id')
            if not device_id:
                logger.error("Registration failed: device_id required")
                return Message(code=codes.BAD_REQUEST)
            
            # Validate entities
            entities = payload.get('entities', [])
            if not entities:
                logger.error("Registration failed: At least one entity required")
                return Message(code=codes.BAD_REQUEST)
            
            # Validate each entity
            for i, entity in enumerate(entities):
                if not entity.get('entity_id'):
                    logger.error(f"Registration failed: entity_id required for entity {i}")
                    return Message(code=codes.BAD_REQUEST)
                
                entity_type = entity.get('type')
                if entity_type is None:
                    entity_name = entity.get('entity_id', i)
                    logger.error(f"Registration failed: type required for entity {entity_name}")
                    return Message(code=codes.BAD_REQUEST)
                
                # Validate entity_type is integer
                if not isinstance(entity_type, int):
                    entity_name = entity.get('entity_id', i)
                    logger.error(f"Registration failed: type must be integer for entity {entity_name}")
                    return Message(code=codes.BAD_REQUEST)
                
                # Validate capabilities is integer
                capabilities = entity.get('capabilities', 0)
                if not isinstance(capabilities, int):
                    entity_name = entity.get('entity_id', i)
                    logger.error(f"Registration failed: capabilities must be integer for entity {entity_name}")
                    return Message(code=codes.BAD_REQUEST)
            
            # Extract device information
            device_info = {
                'device_id': device_id,
                'ip': request.remote.hostinfo.split(':')[0],  # Extract only IP, not port
                'manufacturer': payload.get('manufacturer', 'unknown'),
                'firmware_version': payload.get('firmware_version'),
                'hardware_version': payload.get('hardware_version'),
                'entities': entities,
                'heartbeat_interval': payload.get('heartbeat_interval', 0),  # 0 = no heartbeat
            }
            
            # Notify discovery service
            await self.event_callback('register', device_id, device_info)
            
            response_data = {
                'status': 'registered',
                'device_id': device_id,
                'entities_count': len(entities),
            }
            
            # Only include heartbeat info if device requested it
            if device_info['heartbeat_interval'] > 0:
                response_data['heartbeat_interval'] = device_info['heartbeat_interval']
                response_data['heartbeat_endpoint'] = '/discovery/heartbeat'
            
            logger.info(f"Device {device_id} registered with {len(entities)} entities")
            return Message(code=codes.CONTENT, payload=json.dumps(response_data).encode())
            
        except json.JSONDecodeError:
            logger.error("Registration failed: Invalid JSON in registration request")
            return Message(code=codes.BAD_REQUEST)
        except Exception as e:
            logger.error(f"Registration failed: {e}")
            return Message(code=codes.INTERNAL_SERVER_ERROR)


class HeartbeatResource(resource.Resource):
    """
    CoAP resource: PUT /discovery/heartbeat
    
    Optional explicit heartbeat endpoint. Devices can use this if they want
    to send heartbeats without other activity, but any CoAP request acts as
    an implicit heartbeat.
    """
    
    def __init__(self, event_callback: Callable):
        super().__init__()
        self.event_callback = event_callback
    
    async def render_put(self, request):
        try:
            payload = json.loads(request.payload.decode())
            logger.debug(f"Heartbeat payload: {request.payload}")
            
            device_id = payload.get('device_id')
            if not device_id:
                logger.error("Heartbeat failed: device_id required")
                return Message(code=codes.BAD_REQUEST)
            
            device_info = {
                'ip': request.remote.hostinfo.split(':')[0],  # Extract only IP, not port
                'status': payload.get('status', {}),  # Optional status update
            }
            
            # Notify discovery service
            await self.event_callback('heartbeat', device_id, device_info)
            
            logger.debug(f"Heartbeat received from device: {device_id}")
            return Message(code=codes.CHANGED, payload=b'{"status": "heartbeat_received"}')
            
        except json.JSONDecodeError:
            logger.error("Heartbeat failed: Invalid JSON in heartbeat request")
            return Message(code=codes.BAD_REQUEST)
        except Exception as e:
            logger.error(f"Heartbeat failed: {e}")
            return Message(code=codes.INTERNAL_SERVER_ERROR)