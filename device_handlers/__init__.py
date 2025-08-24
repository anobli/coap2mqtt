"""Device handlers for different CoAP device types"""

from .base import DeviceHandler
from .light import LightDeviceHandler

__all__ = ['DeviceHandler', 'LightDeviceHandler']