import asyncio
import json
import logging
import os
import shutil
import time
from typing import Dict, List, Optional, Callable
from dataclasses import dataclass, asdict
from enum import IntEnum
from entity import Entity, EntityType

logger = logging.getLogger(__name__)

class DeviceState(IntEnum):
    OFFLINE = 0
    ONLINE = 1
    REGISTERING = 2

@dataclass
class Device:
    device_id: str
    ip: str
    manufacturer: str = "unknown"
    firmware_version: Optional[str] = None
    hardware_version: Optional[str] = None
    heartbeat_interval: int = 0
    state: int = DeviceState.REGISTERING
    first_seen: float = 0
    last_seen: float = 0
    entities: List[Entity] = None
   
    def __post_init__(self):
        """Initialize entities list if None"""
        if self.entities is None:
            self.entities = []
    
    def to_dict(self) -> Dict:
        """Convert device to dictionary for JSON serialization"""
        data = asdict(self)
        data['state_name'] = self.get_state_name()
        # Convert entities to dict format
        if self.entities:
            data['entities'] = [entity.to_dict() for entity in self.entities]
        return data
    
    def get_state_name(self) -> str:
        """Get human-readable state name"""
        try:
            return DeviceState(self.state).name.lower()
        except ValueError:
            return "unknown"
    
    def add_entity(self, entity: Entity):
        """Add an entity to this device"""
        # Ensure entity belongs to this device
        entity.device_id = self.device_id
        self.entities.append(entity)
    
    def get_entity(self, entity_id: str) -> Optional[Entity]:
        """Get entity by ID"""
        for entity in self.entities:
            if entity.entity_id == entity_id:
                return entity
        return None
    
    def get_entities_by_type(self, entity_type: int) -> List[Entity]:
        """Get all entities of a specific type"""
        return [entity for entity in self.entities if entity.entity_type == entity_type]
    
    def get_light_entities(self) -> List[Entity]:
        """Get all light entities"""
        return self.get_entities_by_type(EntityType.LIGHT)
    
    def get_sensor_entities(self) -> List[Entity]:
        """Get all sensor entities"""
        return [entity for entity in self.entities 
                if entity.entity_type in [EntityType.SENSOR, EntityType.BINARY_SENSOR]]
    
    def get_switch_entities(self) -> List[Entity]:
        """Get all switch entities"""
        return self.get_entities_by_type(EntityType.SWITCH)
    
    def has_entity_type(self, entity_type: int) -> bool:
        """Check if device has any entities of specific type"""
        return len(self.get_entities_by_type(entity_type)) > 0

class DeviceRegistry:
    """
    Registry to track and manage discovered CoAP devices with entities.
    Handles device registration, entity management, state management, and provides
    interfaces for other components (MQTT bridge, etc.)
    """
    
    def __init__(self, config: Dict):
        self.config = config
        self.devices: Dict[str, Device] = {}
        self.entities: Dict[str, Entity] = {}  # entity_id -> Entity mapping for quick lookup
        self.callbacks: List[Callable] = []
        self.storage_enabled = config.get('storage', {}).get('enabled', False)
        self.storage_file = config.get('storage', {}).get('device_registry_file', 'devices.json')
        self.backup_count = config.get('storage', {}).get('backup_count', 3)
        self.auto_save_interval = config.get('storage', {}).get('auto_save_interval', 300)
        self._last_save_time = 0
        self._auto_save_task = None
        
    def register_callback(self, callback: Callable):
        """Register callback for device events"""
        self.callbacks.append(callback)
    
    async def _notify_callbacks(self, event: str, device: Device, entity: Optional[Entity] = None):
        """Notify all registered callbacks about device/entity events"""
        for callback in self.callbacks:
            try:
                await callback(event, device, entity)
            except Exception as e:
                logger.error(f"Error in device callback: {e}")
    
    async def register_device(self, device_info: Dict) -> Device:
        """
        Register a new device or update existing device registration
        Expected format:
        {
            "device_id": "kitchen_panel",
            "manufacturer": "MyCompany", 
            "firmware_version": "1.0.0",
            "entities": [
                {
                    "entity_id": "light1",
                    "type": 1,  # EntityType.LIGHT
                    "capabilities": 5  # ON_OFF | BRIGHTNESS
                },
                ...
            ]
        }
        """
        device_id = device_info['device_id']
        current_time = time.time()
        
        # Check if device already exists
        if device_id in self.devices:
            # Update existing device
            device = self.devices[device_id]
            device.ip = device_info.get('ip', device.ip)
            device.manufacturer = device_info.get('manufacturer', device.manufacturer)
            device.firmware_version = device_info.get('firmware_version', device.firmware_version)
            device.hardware_version = device_info.get('hardware_version', device.hardware_version)
            device.heartbeat_interval = device_info.get('heartbeat_interval', device.heartbeat_interval)
            device.last_seen = current_time
            device.state = DeviceState.ONLINE
            
            # Update entities
            await self._update_device_entities(device, device_info.get('entities', []))
            
            logger.info(f"Updated device registration: {device_id} with {len(device.entities)} entities")
            await self._notify_callbacks('updated', device)
            
            # Save to persistent storage
            await self._save_devices_to_file()
        else:
            # Create new device
            device = Device(
                device_id=device_id,
                ip=device_info.get('ip', ''),
                manufacturer=device_info.get('manufacturer', 'unknown'),
                firmware_version=device_info.get('firmware_version'),
                hardware_version=device_info.get('hardware_version'),
                heartbeat_interval=device_info.get('heartbeat_interval', 0),
                first_seen=current_time,
                last_seen=current_time,
                state=DeviceState.ONLINE
            )
            
            # Add entities
            await self._update_device_entities(device, device_info.get('entities', []))
            
            self.devices[device_id] = device
            logger.info(f"Registered new device: {device_id} with {len(device.entities)} entities")
            await self._notify_callbacks('registered', device)
            
            # Save to persistent storage
            await self._save_devices_to_file()
        
        await self._notify_callbacks('online', device)
        return device
    
    async def _update_device_entities(self, device: Device, entities_data: List[Dict]):
        """Update device entities from registration data"""
        # Clear existing entity mappings for this device
        entities_to_remove = [eid for eid, entity in self.entities.items() 
                             if entity.device_id == device.device_id]
        for entity_id in entities_to_remove:
            del self.entities[entity_id]
        
        # Clear device entities
        device.entities.clear()
        
        # Add new entities
        for entity_data in entities_data:
            entity = Entity(
                entity_id=entity_data['entity_id'],
                device_id=device.device_id,
                entity_type=entity_data.get('type', EntityType.UNKNOWN),
                capabilities=entity_data.get('capabilities', 0),
                name=entity_data.get('name'),
                unit_of_measurement=entity_data.get('unit_of_measurement'),
                device_class=entity_data.get('device_class'),
                state_class=entity_data.get('state_class')
            )
            
            device.add_entity(entity)
            self.entities[entity.entity_id] = entity
            
            logger.debug(f"Added entity: {entity.entity_id} ({entity.get_type_name()}) "
                        f"to device {device.device_id}")
            
            # Notify about new entity
            await self._notify_callbacks('entity_registered', device, entity)
    
    async def update_device_activity(self, device_id: str, ip: str) -> bool:
        """
        Update device last seen timestamp (implicit heartbeat)
        """
        if device_id not in self.devices:
            return False
        
        device = self.devices[device_id]
        device.last_seen = time.time()
        device.ip = ip  # Update IP in case it changed
        
        # If device was offline, mark as online
        if device.state == DeviceState.OFFLINE:
            device.state = DeviceState.ONLINE
            logger.info(f"Device back online: {device_id}")
            await self._notify_callbacks('online', device)
        
        return True
    
    async def heartbeat_device(self, device_id: str, status: Dict = None) -> bool:
        """
        Handle explicit device heartbeat
        """
        if device_id not in self.devices:
            logger.warning(f"Heartbeat from unknown device: {device_id}")
            return False
        
        device = self.devices[device_id]
        device.last_seen = time.time()

        # If device was offline, mark as online
        if device.state == DeviceState.OFFLINE:
            device.state = DeviceState.ONLINE
            logger.info(f"Device back online via heartbeat: {device_id}")
            await self._notify_callbacks('online', device)
        
        # Handle optional status update
        if status:
            logger.debug(f"Status update from {device_id}: {status}")
        
        return True
    
    async def mark_device_offline(self, device_id: str) -> bool:
        """
        Mark a device as offline
        """
        if device_id not in self.devices:
            return False
        
        device = self.devices[device_id]
        if device.state != DeviceState.OFFLINE:
            device.state = DeviceState.OFFLINE
            logger.info(f"Device marked offline: {device_id}")
            await self._notify_callbacks('offline', device)
        
        return True
    
    def get_device(self, device_id: str) -> Optional[Device]:
        """Get device by ID"""
        return self.devices.get(device_id)
    
    def get_entity(self, entity_id: str) -> Optional[Entity]:
        """Get entity by ID"""
        return self.entities.get(entity_id)
    
    def get_entity_with_device(self, entity_id: str) -> tuple[Optional[Device], Optional[Entity]]:
        """Get both device and entity by entity ID"""
        entity = self.get_entity(entity_id)
        if entity:
            device = self.get_device(entity.device_id)
            return device, entity
        return None, None
    
    def get_all_devices(self) -> Dict[str, Device]:
        """Get all registered devices"""
        return self.devices.copy()
    
    def get_all_entities(self) -> Dict[str, Entity]:
        """Get all registered entities"""
        return self.entities.copy()
    
    def get_entities_by_type(self, entity_type: int) -> List[Entity]:
        """Get all entities of a specific type"""
        return [entity for entity in self.entities.values() 
                if entity.entity_type == entity_type]
    
    def get_online_devices(self) -> List[Device]:
        """Get all online devices"""
        return [device for device in self.devices.values() 
                if device.state == DeviceState.ONLINE]
    
    def get_devices_with_entity_type(self, entity_type: int) -> List[Device]:
        """Get all devices that have entities of specific type"""
        return [device for device in self.devices.values() 
                if device.has_entity_type(entity_type)]
    
    def remove_device(self, device_id: str) -> bool:
        """Remove a device from registry"""
        if device_id in self.devices:
            device = self.devices.pop(device_id)
            
            # Remove all entities belonging to this device
            entities_to_remove = [eid for eid, entity in self.entities.items() 
                                 if entity.device_id == device_id]
            for entity_id in entities_to_remove:
                del self.entities[entity_id]
            
            logger.info(f"Removed device from registry: {device_id}")
            asyncio.create_task(self._notify_callbacks('removed', device))
            
            # Save to persistent storage
            asyncio.create_task(self._save_devices_to_file())
            return True
        return False
    
    def get_device_count(self) -> Dict:
        """Get device and entity counts by type and state"""
        entity_type_counts = {}
        for entity in self.entities.values():
            type_name = entity.get_type_name()
            if type_name not in entity_type_counts:
                entity_type_counts[type_name] = 0
            entity_type_counts[type_name] += 1
        
        counts = {
            'devices': {
                'total': len(self.devices),
                'online': len(self.get_online_devices()),
                'offline': len([d for d in self.devices.values() if d.state == DeviceState.OFFLINE]),
            },
            'entities': {
                'total': len(self.entities),
                'by_type': entity_type_counts,
                'lights': len(self.get_entities_by_type(EntityType.LIGHT)),
                'sensors': len(self.get_entities_by_type(EntityType.SENSOR)),
                'switches': len(self.get_entities_by_type(EntityType.SWITCH)),
            }
        }
        
        return counts
    
    async def _save_devices_to_file(self):
        """Save device registry to persistent storage"""
        if not self.storage_enabled:
            return
        
        try:
            # Prepare data for serialization
            data = {
                'version': '1.0',
                'timestamp': time.time(),
                'devices': {},
                'entities': {}
            }
            
            # Convert devices to serializable format
            for device_id, device in self.devices.items():
                data['devices'][device_id] = device.to_dict()
            
            # Convert entities to serializable format
            for entity_id, entity in self.entities.items():
                data['entities'][entity_id] = entity.to_dict()
            
            # Create backup if file exists
            if self.backup_count > 0 and os.path.exists(self.storage_file):
                await self._create_backup()
            
            # Write to temporary file first, then atomic rename
            temp_file = f"{self.storage_file}.tmp"
            with open(temp_file, 'w') as f:
                json.dump(data, f, indent=2, sort_keys=True)
            
            # Atomic rename
            os.rename(temp_file, self.storage_file)
            self._last_save_time = time.time()
            
            logger.debug(f"Saved {len(self.devices)} devices to {self.storage_file}")
            
        except Exception as e:
            logger.error(f"Failed to save device registry: {e}")
    
    async def _create_backup(self):
        """Create numbered backup of the storage file"""
        try:
            if not os.path.exists(self.storage_file):
                return
            
            # Rotate existing backups
            for i in range(self.backup_count - 1, 0, -1):
                old_backup = f"{self.storage_file}.bak{i}"
                new_backup = f"{self.storage_file}.bak{i + 1}"
                if os.path.exists(old_backup):
                    if i == self.backup_count - 1:
                        os.remove(old_backup)  # Remove oldest backup
                    else:
                        os.rename(old_backup, new_backup)
            
            # Create new backup
            backup_file = f"{self.storage_file}.bak1"
            shutil.copy2(self.storage_file, backup_file)
            
        except Exception as e:
            logger.warning(f"Failed to create backup: {e}")
    
    async def load_devices_from_file(self) -> Dict[str, List[str]]:
        """
        Load device registry from persistent storage
        Returns dict with 'loaded_devices' and 'orphaned_entities' lists
        """
        if not self.storage_enabled:
            return {'loaded_devices': [], 'orphaned_entities': []}
        
        if not os.path.exists(self.storage_file):
            logger.info("No persistent device registry found, starting with empty registry")
            return {'loaded_devices': [], 'orphaned_entities': []}
        
        try:
            with open(self.storage_file, 'r') as f:
                data = json.load(f)
            
            version = data.get('version', '1.0')
            timestamp = data.get('timestamp', 0)
            saved_devices = data.get('devices', {})
            saved_entities = data.get('entities', {})
            
            logger.info(f"Loading device registry from {self.storage_file} "
                       f"(version: {version}, saved: {time.ctime(timestamp)})")
            
            loaded_devices = []
            orphaned_entities = []
            current_time = time.time()
            
            # Load devices and their entities
            for device_id, device_data in saved_devices.items():
                try:
                    # Recreate Device object
                    device = Device(
                        device_id=device_data['device_id'],
                        ip=device_data.get('ip', ''),
                        manufacturer=device_data.get('manufacturer', 'unknown'),
                        firmware_version=device_data.get('firmware_version'),
                        hardware_version=device_data.get('hardware_version'),
                        heartbeat_interval=device_data.get('heartbeat_interval', 0),
                        first_seen=device_data.get('first_seen', current_time),
                        last_seen=device_data.get('last_seen', current_time),
                        state=DeviceState.OFFLINE  # Start as offline, will go online when device re-registers
                    )
                    
                    # Load entities for this device
                    device_entities = device_data.get('entities', [])
                    for entity_data in device_entities:
                        entity = Entity(
                            entity_id=entity_data['entity_id'],
                            device_id=entity_data['device_id'],
                            entity_type=entity_data.get('entity_type', EntityType.UNKNOWN),
                            capabilities=entity_data.get('capabilities', 0),
                            name=entity_data.get('name'),
                            unit_of_measurement=entity_data.get('unit_of_measurement'),
                            device_class=entity_data.get('device_class'),
                            state_class=entity_data.get('state_class')
                        )
                        
                        device.add_entity(entity)
                        self.entities[entity.entity_id] = entity
                    
                    self.devices[device_id] = device
                    loaded_devices.append(device_id)
                    
                    logger.debug(f"Loaded device {device_id} with {len(device.entities)} entities")
                    
                except Exception as e:
                    logger.error(f"Failed to load device {device_id}: {e}")
                    # If device failed to load, consider its entities orphaned
                    device_entities = device_data.get('entities', [])
                    for entity_data in device_entities:
                        orphaned_entities.append(entity_data.get('entity_id', 'unknown'))
            
            # Check for orphaned entities (entities without devices)
            for entity_id, entity_data in saved_entities.items():
                device_id = entity_data.get('device_id')
                if device_id not in self.devices:
                    orphaned_entities.append(entity_id)
                    logger.warning(f"Found orphaned entity: {entity_id} (device {device_id} not found)")
            
            logger.info(f"Loaded {len(loaded_devices)} devices from persistent storage, "
                       f"found {len(orphaned_entities)} orphaned entities")
            
            return {
                'loaded_devices': loaded_devices,
                'orphaned_entities': orphaned_entities
            }
            
        except Exception as e:
            logger.error(f"Failed to load device registry from {self.storage_file}: {e}")
            return {'loaded_devices': [], 'orphaned_entities': []}
    
    async def start_auto_save_task(self):
        """Start the auto-save background task"""
        if self.storage_enabled and self.auto_save_interval > 0:
            self._auto_save_task = asyncio.create_task(self._auto_save_loop())
            logger.info(f"Started auto-save task with {self.auto_save_interval}s interval")
    
    async def stop_auto_save_task(self):
        """Stop the auto-save background task"""
        if self._auto_save_task:
            self._auto_save_task.cancel()
            try:
                await self._auto_save_task
            except asyncio.CancelledError:
                pass
            self._auto_save_task = None
    
    async def _auto_save_loop(self):
        """Auto-save loop that runs in the background"""
        try:
            while True:
                await asyncio.sleep(self.auto_save_interval)
                if time.time() - self._last_save_time >= self.auto_save_interval:
                    await self._save_devices_to_file()
        except asyncio.CancelledError:
            # Final save on cancellation
            await self._save_devices_to_file()
            raise
    
    async def remove_all_devices(self) -> int:
        """Remove all devices and entities from registry (development feature)"""
        if not self.config.get('development', {}).get('allow_device_removal', False):
            logger.warning("Device removal is disabled in configuration")
            return 0
        
        device_count = len(self.devices)
        device_ids = list(self.devices.keys())
        
        logger.info(f"Removing all {device_count} devices from registry and HomeAssistant")
        
        for device_id in device_ids:
            device = self.devices.get(device_id)
            if device:
                # Notify callbacks before removal (triggers HA cleanup)
                await self._notify_callbacks('removed', device)
                
                # Remove from registry
                self.devices.pop(device_id, None)
                
                # Remove all entities belonging to this device
                entities_to_remove = [eid for eid, entity in self.entities.items() 
                                     if entity.device_id == device_id]
                for entity_id in entities_to_remove:
                    del self.entities[entity_id]
                
                logger.info(f"Removed device: {device_id}")
        
        logger.info(f"Successfully removed {device_count} devices and their entities")
        
        # Save to persistent storage (empty registry)
        await self._save_devices_to_file()
        
        return device_count