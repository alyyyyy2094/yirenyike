"""教学 Agent Capability 层。"""
from .registry import (
    AUTO_CAPABILITY,
    CAPABILITIES,
    DEFAULT_CAPABILITY,
    FREE_TEXT_OPTION,
    CapabilityError,
    capability_by_prompt_pack,
    default_route,
    get_capability,
    normalize_capability,
    public_capabilities,
    tools_for,
)
from .router import parse_route, route_capability
from .spec import CORE_CAPABILITIES, CapabilityId, CapabilityRoute, CapabilitySpec

__all__ = [
    "AUTO_CAPABILITY", "CAPABILITIES", "CORE_CAPABILITIES", "CapabilityError",
    "CapabilityId", "CapabilityRoute", "CapabilitySpec", "DEFAULT_CAPABILITY",
    "FREE_TEXT_OPTION", "capability_by_prompt_pack", "default_route", "get_capability",
    "normalize_capability", "parse_route", "public_capabilities", "route_capability", "tools_for",
]
