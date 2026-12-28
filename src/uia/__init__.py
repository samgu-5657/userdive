"""Windows UI Automation access (comtypes / UIAutomationCore)."""
from .automation import (CONTROL_TYPES, ElementInfo, ElementNotAvailableError, PatternNotAvailableError, UIAClient,
                         UIAElement, UIAError)

__all__ = ["UIAClient", "UIAElement", "ElementInfo", "UIAError", "PatternNotAvailableError",
           "ElementNotAvailableError", "CONTROL_TYPES"]
