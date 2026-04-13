"""
SmartPairs - Context-aware bracket, quote, and tag pairing for Sublime Text 4.

Type `(` before selection  → Wrap selection in `()`
Type `)` before `)`        → Skip over existing `)`
Type `"` inside string     → Smart skip or escape
Type `}` on empty line     → Auto-dedent to match `{`
Backspace on empty pair    → Delete both characters
"""

import sublime
import sublime_plugin
from .smartpairs.handler import SmartPairsHandler
from .smartpairs.context import ContextDetector
from .smartpairs.rules import LanguageRules

__version__ = "1.0.0"


def plugin_loaded():
    """Called when the plugin is loaded."""
    print("SmartPairs v" + __version__ + " loaded")


def plugin_unloaded():
    """Called when the plugin is unloaded."""
    print("SmartPairs unloaded")
