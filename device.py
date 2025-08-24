import logging
from enum import IntEnum
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict

logger = logging.getLogger(__name__)

class DeviceType(IntEnum):
    UNKNOWN = 0
    SWITCH = 1
    LIGHT = 2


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
#    entities: List[Entity] = None
