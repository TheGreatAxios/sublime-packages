"""
SmartPairs - Context-aware bracket, quote, and tag pairing for Sublime Text.
"""

from .handler import SmartPairsHandler
from .context import ContextDetector
from .rules import LanguageRules

__all__ = ["SmartPairsHandler", "ContextDetector", "LanguageRules"]
