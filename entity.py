import logging
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict
from enum import IntEnum, IntFlag

logger = logging.getLogger(__name__)

class EntityType(IntEnum):
    """Entity types as defined in firmware"""
    UNKNOWN = 0
    SWITCH = 1
    LIGHT = 2
    SENSOR = 3
    DIMMER = 4
    BUTTON = 5
    BINARY_SENSOR = 6
    COVER = 7
    FAN = 8
    CLIMATE = 9

# Common capabilities (bits 0-15, lower 16 bits)
class CommonCapabilities(IntFlag):
    """Common capabilities available to all device types (bits 0-15)"""
    ON_OFF = 1 << 0           # Can turn on/off
    STATUS_LED = 1 << 1       # Status indicator LED
    BUZZER = 1 << 2          # Audio feedback
    TRANSITION = 1 << 3       # Smooth transitions
    SCENE = 1 << 4           # Scene control
    TIMER = 1 << 5           # Timer functionality
    INTERLOCK = 1 << 6       # Interlock with other entities
    POWER_MEASUREMENT = 1 << 7 # Built-in power meter
    NETWORK_STATUS = 1 << 8   # Network connectivity status
    FIRMWARE_UPDATE = 1 << 9  # OTA firmware update
    FACTORY_RESET = 1 << 10   # Factory reset capability
    # Reserved common bits 11-15 for future use
    COMMON_RESERVED_11 = 1 << 11
    COMMON_RESERVED_12 = 1 << 12
    COMMON_RESERVED_13 = 1 << 13
    COMMON_RESERVED_14 = 1 << 14
    COMMON_RESERVED_15 = 1 << 15

# Device-specific capabilities (bits 16-31, upper 16 bits)

# Light-specific capabilities (bits 16-31)
class LightCapabilities(IntFlag):
    """Capabilities specific to light entities (bits 16-31)"""
    BRIGHTNESS = 1 << 16      # Brightness control (dimming)
    COLOR_TEMP = 1 << 17      # Color temperature control
    RGB_COLOR = 1 << 18       # RGB color control
    HSB_COLOR = 1 << 19       # HSB color control
    EFFECTS = 1 << 20         # Light effects (strobe, rainbow, etc.)
    WHITE_CHANNEL = 1 << 21   # Dedicated white channel
    WARM_WHITE = 1 << 22      # Warm white channel
    COLD_WHITE = 1 << 23      # Cold white channel
    COLOR_MODES = 1 << 24     # Multiple color modes support
    LIGHT_RESERVED_25 = 1 << 25
    LIGHT_RESERVED_26 = 1 << 26
    LIGHT_RESERVED_27 = 1 << 27
    LIGHT_RESERVED_28 = 1 << 28
    LIGHT_RESERVED_29 = 1 << 29
    LIGHT_RESERVED_30 = 1 << 30
    LIGHT_RESERVED_31 = 1 << 31

# Sensor-specific capabilities (bits 16-31)
class SensorCapabilities(IntFlag):
    """Capabilities specific to sensor entities (bits 16-31)"""
    TEMPERATURE = 1 << 16     # Temperature measurement
    HUMIDITY = 1 << 17        # Humidity measurement
    PRESSURE = 1 << 18        # Pressure measurement
    ILLUMINANCE = 1 << 19     # Light level measurement
    AIR_QUALITY = 1 << 20     # Air quality measurement
    CO2 = 1 << 21            # CO2 measurement
    VOC = 1 << 22            # VOC measurement
    VOLTAGE = 1 << 23        # Voltage measurement
    CURRENT = 1 << 24        # Current measurement
    FREQUENCY = 1 << 25      # Frequency measurement
    ENERGY = 1 << 26         # Energy measurement
    SENSOR_RESERVED_27 = 1 << 27
    SENSOR_RESERVED_28 = 1 << 28
    SENSOR_RESERVED_29 = 1 << 29
    SENSOR_RESERVED_30 = 1 << 30
    SENSOR_RESERVED_31 = 1 << 31

# Binary sensor-specific capabilities (bits 16-31)
class BinarySensorCapabilities(IntFlag):
    """Capabilities specific to binary sensor entities (bits 16-31)"""
    MOTION = 1 << 16          # Motion detection
    OCCUPANCY = 1 << 17       # Room occupancy detection
    DOOR = 1 << 18           # Door open/close
    WINDOW = 1 << 19         # Window open/close
    WATER_LEAK = 1 << 20     # Water leak detection
    SMOKE = 1 << 21          # Smoke detection
    GAS = 1 << 22            # Gas leak detection
    VIBRATION = 1 << 23      # Vibration detection
    SOUND = 1 << 24          # Sound detection
    CONTACT = 1 << 25        # Generic contact sensor
    TAMPER = 1 << 26         # Tamper detection
    BINARY_RESERVED_27 = 1 << 27
    BINARY_RESERVED_28 = 1 << 28
    BINARY_RESERVED_29 = 1 << 29
    BINARY_RESERVED_30 = 1 << 30
    BINARY_RESERVED_31 = 1 << 31

# Switch-specific capabilities (bits 16-31)
class SwitchCapabilities(IntFlag):
    """Capabilities specific to switch entities (bits 16-31)"""
    PULSE_MODE = 1 << 16      # Pulse/momentary mode
    TOGGLE_MODE = 1 << 17     # Toggle mode
    LATCHING = 1 << 18        # Latching relay
    LOAD_DETECTION = 1 << 19  # Load presence detection
    SWITCH_RESERVED_20 = 1 << 20
    SWITCH_RESERVED_21 = 1 << 21
    SWITCH_RESERVED_22 = 1 << 22
    SWITCH_RESERVED_23 = 1 << 23
    SWITCH_RESERVED_24 = 1 << 24
    SWITCH_RESERVED_25 = 1 << 25
    SWITCH_RESERVED_26 = 1 << 26
    SWITCH_RESERVED_27 = 1 << 27
    SWITCH_RESERVED_28 = 1 << 28
    SWITCH_RESERVED_29 = 1 << 29
    SWITCH_RESERVED_30 = 1 << 30
    SWITCH_RESERVED_31 = 1 << 31

# Cover-specific capabilities (bits 16-31)
class CoverCapabilities(IntFlag):
    """Capabilities specific to cover entities (bits 16-31)"""
    POSITION = 1 << 16        # Position control (0-100%)
    TILT = 1 << 17           # Tilt control
    STOP = 1 << 18           # Stop command
    PRESET_POSITIONS = 1 << 19 # Preset positions
    OBSTRUCTION_DETECTION = 1 << 20 # Obstruction detection
    COVER_RESERVED_21 = 1 << 21
    COVER_RESERVED_22 = 1 << 22
    COVER_RESERVED_23 = 1 << 23
    COVER_RESERVED_24 = 1 << 24
    COVER_RESERVED_25 = 1 << 25
    COVER_RESERVED_26 = 1 << 26
    COVER_RESERVED_27 = 1 << 27
    COVER_RESERVED_28 = 1 << 28
    COVER_RESERVED_29 = 1 << 29
    COVER_RESERVED_30 = 1 << 30
    COVER_RESERVED_31 = 1 << 31

# Fan-specific capabilities (bits 16-31)
class FanCapabilities(IntFlag):
    """Capabilities specific to fan entities (bits 16-31)"""
    SPEED_CONTROL = 1 << 16   # Variable speed control
    DIRECTION = 1 << 17       # Direction control (forward/reverse)
    OSCILLATION = 1 << 18     # Oscillation control
    PRESET_MODES = 1 << 19    # Preset fan modes
    FAN_RESERVED_20 = 1 << 20
    FAN_RESERVED_21 = 1 << 21
    FAN_RESERVED_22 = 1 << 22
    FAN_RESERVED_23 = 1 << 23
    FAN_RESERVED_24 = 1 << 24
    FAN_RESERVED_25 = 1 << 25
    FAN_RESERVED_26 = 1 << 26
    FAN_RESERVED_27 = 1 << 27
    FAN_RESERVED_28 = 1 << 28
    FAN_RESERVED_29 = 1 << 29
    FAN_RESERVED_30 = 1 << 30
    FAN_RESERVED_31 = 1 << 31

# Climate-specific capabilities (bits 16-31)
class ClimateCapabilities(IntFlag):
    """Capabilities specific to climate entities (bits 16-31)"""
    HEATING = 1 << 16         # Heating capability
    COOLING = 1 << 17         # Cooling capability
    AUTO_MODE = 1 << 18       # Automatic mode
    FAN_SPEED = 1 << 19       # Fan speed control
    SWING = 1 << 20          # Swing/oscillation
    TARGET_TEMP = 1 << 21     # Target temperature setting
    PRESET_MODES = 1 << 22    # Preset climate modes
    HUMIDITY_CONTROL = 1 << 23 # Humidity control
    CLIMATE_RESERVED_24 = 1 << 24
    CLIMATE_RESERVED_25 = 1 << 25
    CLIMATE_RESERVED_26 = 1 << 26
    CLIMATE_RESERVED_27 = 1 << 27
    CLIMATE_RESERVED_28 = 1 << 28
    CLIMATE_RESERVED_29 = 1 << 29
    CLIMATE_RESERVED_30 = 1 << 30
    CLIMATE_RESERVED_31 = 1 << 31

# Button-specific capabilities (bits 16-31)
class ButtonCapabilities(IntFlag):
    """Capabilities specific to button entities (bits 16-31)"""
    SINGLE_PRESS = 1 << 16    # Single press detection
    DOUBLE_PRESS = 1 << 17    # Double press detection
    LONG_PRESS = 1 << 18      # Long press detection
    MULTI_PRESS = 1 << 19     # Multiple press patterns
    HOLD = 1 << 20           # Hold detection
    RELEASE = 1 << 21        # Release detection
    BUTTON_RESERVED_22 = 1 << 22
    BUTTON_RESERVED_23 = 1 << 23
    BUTTON_RESERVED_24 = 1 << 24
    BUTTON_RESERVED_25 = 1 << 25
    BUTTON_RESERVED_26 = 1 << 26
    BUTTON_RESERVED_27 = 1 << 27
    BUTTON_RESERVED_28 = 1 << 28
    BUTTON_RESERVED_29 = 1 << 29
    BUTTON_RESERVED_30 = 1 << 30
    BUTTON_RESERVED_31 = 1 << 31

# Capability mappings per device type
DEVICE_TYPE_CAPABILITIES = {
    EntityType.LIGHT: LightCapabilities,
    EntityType.SENSOR: SensorCapabilities,
    EntityType.BINARY_SENSOR: BinarySensorCapabilities,
    EntityType.SWITCH: SwitchCapabilities,
    EntityType.DIMMER: LightCapabilities,  # Dimmer uses light capabilities
    EntityType.COVER: CoverCapabilities,
    EntityType.FAN: FanCapabilities,
    EntityType.CLIMATE: ClimateCapabilities,
    EntityType.BUTTON: ButtonCapabilities,
}

@dataclass
class Entity:
    """Represents a functional entity within a device"""
    entity_id: str
    device_id: str
    entity_type: int = EntityType.UNKNOWN
    capabilities: int = 0
    name: Optional[str] = None
    unit_of_measurement: Optional[str] = None
    device_class: Optional[str] = None
    state_class: Optional[str] = None
    
    def get_type_name(self) -> str:
        """Get human-readable entity type name"""
        try:
            return EntityType(self.entity_type).name.lower()
        except ValueError:
            return "unknown"
    
    def get_common_capabilities(self) -> int:
        """Get only the common capabilities (lower 16 bits)"""
        return self.capabilities & 0xFFFF
    
    def get_specific_capabilities(self) -> int:
        """Get only the device-specific capabilities (upper 16 bits)"""
        return (self.capabilities >> 16) & 0xFFFF
    
    def has_common_capability(self, capability: CommonCapabilities) -> bool:
        """Check if entity has specific common capability"""
        return bool(self.get_common_capabilities() & capability)
    
    def has_specific_capability(self, capability) -> bool:
        """Check if entity has specific device-type capability"""
        specific_caps = self.get_specific_capabilities()
        # Shift the capability back to lower 16 bits for comparison
        cap_value = (capability >> 16) & 0xFFFF
        return bool(specific_caps & cap_value)
    
    def get_capabilities_list(self) -> List[str]:
        """Get list of capability names this entity supports"""
        caps = []
        
        # Check common capabilities
        for cap in CommonCapabilities:
            if self.has_common_capability(cap):
                caps.append(f"common_{cap.name.lower()}")
        
        # Check device-specific capabilities
        specific_cap_class = DEVICE_TYPE_CAPABILITIES.get(EntityType(self.entity_type))
        if specific_cap_class:
            for cap in specific_cap_class:
                if self.has_specific_capability(cap):
                    caps.append(cap.name.lower())
        
        return caps
    
    def supports_on_off(self) -> bool:
        """Check if entity supports on/off control"""
        return self.has_common_capability(CommonCapabilities.ON_OFF)
    
    def supports_brightness(self) -> bool:
        """Check if entity supports brightness control"""
        return self.has_specific_capability(LightCapabilities.BRIGHTNESS)
    
    def supports_color(self) -> bool:
        """Check if entity supports color control"""
        return (self.has_specific_capability(LightCapabilities.RGB_COLOR) or 
                self.has_specific_capability(LightCapabilities.COLOR_TEMP) or
                self.has_specific_capability(LightCapabilities.HSB_COLOR))
    
    def is_sensor(self) -> bool:
        """Check if entity is any type of sensor"""
        return self.entity_type in [EntityType.SENSOR, EntityType.BINARY_SENSOR]
    
    def is_actuator(self) -> bool:
        """Check if entity can be controlled (actuator)"""
        return self.entity_type in [
            EntityType.LIGHT, EntityType.SWITCH, EntityType.DIMMER,
            EntityType.COVER, EntityType.FAN, EntityType.CLIMATE
        ]
    
    def get_coap_base_path(self) -> str:
        """Get the base CoAP path for this entity"""
        return f"/{self.entity_id}"
    
    def get_coap_state_path(self) -> str:
        """Get the CoAP path for reading entity state"""
        return f"{self.get_coap_base_path()}/state"
    
    def get_coap_command_path(self) -> str:
        """Get the CoAP path for sending commands to entity"""
        return f"{self.get_coap_base_path()}/set"
    
    def to_dict(self) -> Dict:
        """Convert entity to dictionary for JSON serialization"""
        data = asdict(self)
        data['type_name'] = self.get_type_name()
        data['capabilities_list'] = self.get_capabilities_list()
        data['common_capabilities'] = self.get_common_capabilities()
        data['specific_capabilities'] = self.get_specific_capabilities()
        return data