"""Find the on-screen element a phrase describes: UI Automation first, the vision model where that fails.

Nothing here clicks. A Location is a proposal; the executor's safety checks still decide about any action.
"""
from .choose import Chooser
from .core import Location, Locator, element_at, written
from .match import Match, parse_phrase, rank
from .vision import VisionGrounder, VisionOptions

__all__ = ["Locator", "Chooser", "Location", "element_at", "Match", "parse_phrase", "rank", "VisionGrounder", "VisionOptions", "written"]
