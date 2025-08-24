"""
CoAP Well-Known Core Resource Implementation

Provides the standard /.well-known/core endpoint for CoAP resource discovery
as defined in RFC 6690. This allows CoAP clients to discover available
resources on the server.

The implementation uses a registry pattern where each module can register
its own resources for discovery.
"""

import logging
from typing import List, Dict, Optional
from aiocoap import Message, resource
import aiocoap.numbers.codes as codes

logger = logging.getLogger(__name__)


class ResourceInfo:
    """Information about a CoAP resource for discovery purposes"""
    
    def __init__(self, path: str, content_type: int = 0, title: Optional[str] = None, 
                 interface: Optional[str] = None, resource_type: Optional[str] = None,
                 methods: Optional[List[str]] = None):
        self.path = path
        self.content_type = content_type
        self.title = title
        self.interface = interface
        self.resource_type = resource_type
        self.methods = methods or []
    
    def to_link_format(self) -> str:
        """Convert resource info to CoRE Link Format string"""
        link = f'<{self.path}>'
        
        attributes = []
        if self.content_type is not None:
            attributes.append(f'ct={self.content_type}')
        if self.title:
            attributes.append(f'title="{self.title}"')
        if self.interface:
            attributes.append(f'if="{self.interface}"')
        if self.resource_type:
            attributes.append(f'rt="{self.resource_type}"')
        if self.methods:
            attributes.append(f'methods="{",".join(self.methods)}"')
        
        if attributes:
            link += ';' + ';'.join(attributes)
        
        return link


class WellKnownCoreRegistry:
    """
    Global registry for CoAP resources that should be discoverable
    via the /.well-known/core endpoint.
    """
    
    def __init__(self):
        self.resources: Dict[str, ResourceInfo] = {}
        
        # Always include self-reference
        self.resources['/.well-known/core'] = ResourceInfo(
            '/.well-known/core', 
            content_type=40, 
            title='Resource Discovery',
            methods=['GET']
        )
    
    def register_resource(self, resource_info: ResourceInfo):
        """Register a resource for discovery"""
        self.resources[resource_info.path] = resource_info
        logger.debug(f"Registered resource for discovery: {resource_info.path}")
    
    def unregister_resource(self, path: str):
        """Unregister a resource from discovery"""
        if path in self.resources and path != '/.well-known/core':
            del self.resources[path]
            logger.debug(f"Unregistered resource from discovery: {path}")
    
    def get_all_resources(self) -> List[ResourceInfo]:
        """Get all registered resources"""
        return list(self.resources.values())
    
    def clear(self):
        """Clear all registered resources except self-reference"""
        self_ref = self.resources.get('/.well-known/core')
        self.resources.clear()
        if self_ref:
            self.resources['/.well-known/core'] = self_ref


# Global registry instance
registry = WellKnownCoreRegistry()


class WellKnownCoreResource(resource.Resource):
    """
    CoAP resource: GET /.well-known/core
    
    Standard CoAP resource discovery endpoint as defined in RFC 6690.
    Returns a list of available resources on this server in CoRE Link Format.
    
    Uses the global registry to discover all registered resources.
    """
    
    def __init__(self, resource_registry: Optional[WellKnownCoreRegistry] = None):
        super().__init__()
        self.registry = resource_registry or registry
    
    async def render_get(self, request):
        """Handle GET requests for resource discovery"""
        try:
            resources = self.registry.get_all_resources()
            
            # Convert to CoRE Link Format
            link_entries = [resource.to_link_format() for resource in resources]
            link_format = ','.join(link_entries)
            
            logger.debug(f"Serving .well-known/core with {len(resources)} resources")
            
            return Message(
                code=codes.CONTENT,
                payload=link_format.encode('utf-8'),
                content_format=40  # application/link-format
            )
            
        except Exception as e:
            logger.error(f"Error serving .well-known/core: {e}")
            return Message(
                code=codes.INTERNAL_SERVER_ERROR,
                payload=b'Internal server error'
            )


def register_resource(path: str, content_type: int = 0, title: Optional[str] = None,
                     interface: Optional[str] = None, resource_type: Optional[str] = None,
                     methods: Optional[List[str]] = None):
    """
    Convenience function to register a resource with the global registry.
    
    Args:
        path: Resource path (e.g., '/discovery/register')
        content_type: CoAP content type number (default: 0 for text/plain)
        title: Human-readable resource title
        interface: Interface description
        resource_type: Resource type identifier
        methods: List of supported HTTP methods
    """
    resource_info = ResourceInfo(path, content_type, title, interface, resource_type, methods)
    registry.register_resource(resource_info)


def unregister_resource(path: str):
    """
    Convenience function to unregister a resource from the global registry.
    
    Args:
        path: Resource path to unregister
    """
    registry.unregister_resource(path)