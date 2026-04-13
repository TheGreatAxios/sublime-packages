"""
SmartPairs event handler for bracket/quote auto-pairing.
"""

import sublime
import sublime_plugin
import re



class SmartPairsHandler(sublime_plugin.EventListener):
    """Handles auto-pairing of brackets, quotes, and tags."""

    # Default pairs
    PAIRS = {
        "(": ")",
        "[": "]",
        "{": "}",
        '"': '"',
        "'": "'",
        "`": "`",
    }

    # Closing to opening mapping
    CLOSING_TO_OPENING = {v: k for k, v in PAIRS.items()}

    def __init__(self):
        self.skip_when_typing_closing = True
        self.wrap_selection = True
        self.auto_indent_braces = True

    def _is_enabled(self, view):
        """Check if SmartPairs is enabled for this view."""
        settings = sublime.load_settings("SmartPairs.sublime-settings")
        return settings.get("enabled", True)

    def on_text_command(
        self, view: sublime.View, command_name, args
    ) :
        """Intercept text commands for smart pairing behavior."""
        if not self._is_enabled(view):
            return None

        if command_name != "insert":
            return None

        if not args or "characters" not in args:
            return None

        char = args["characters"]

        # Check if this is an opening bracket/quote
        if char in self.PAIRS:
            return self._handle_opening(view, char)

        # Check if this is a closing bracket/quote
        if char in self.CLOSING_TO_OPENING:
            return self._handle_closing(view, char)

        return None

    def _handle_opening(self, view: sublime.View, char) :
        """Handle typing an opening bracket/quote."""
        for region in view.sel():
            if not region.empty() and self.wrap_selection:
                # Wrap selection in brackets
                return self._wrap_selection_command(view, char, region)

            # Check if cursor is before a word character - don't auto-pair in that case
            next_char = view.substr(region.begin())
            if next_char.isalnum() or next_char == "_":
                return None

            # Check if we're in a string context
            scope = view.scope_name(region.begin())
            if self._is_in_string(scope) and char in ('"', "'", "`"):
                # In string context, check if we're typing the quote that closes the string
                line = view.line(region)
                line_text = view.substr(line)
                cursor_col = region.begin() - line.begin()

                # Simple heuristic: if we're at the end of a string, just insert one quote
                if cursor_col > 0 and cursor_col < len(line_text):
                    # Check if next char is the same quote type
                    if line_text[cursor_col : cursor_col + 1] == char:
                        # Just move cursor forward (skip)
                        return ("move", {"by": "characters", "forward": True})

        # Default: insert the pair
        closing = self.PAIRS[char]
        return ("insert", {"characters": char + closing})

    def _handle_closing(self, view: sublime.View, char) :
        """Handle typing a closing bracket/quote."""
        if not self.skip_when_typing_closing:
            return None

        for region in view.sel():
            # Check if cursor is right before this closing char
            next_chars = view.substr(sublime.Region(region.begin(), region.begin() + 1))
            if next_chars == char:
                # Skip over the existing closing bracket
                return ("move", {"by": "characters", "forward": True})

        return None

    def _wrap_selection_command(
        self, view: sublime.View, char, region: sublime.Region
    ) :
        """Create a command to wrap selection in brackets."""
        closing = self.PAIRS[char]

        # Use a text command to wrap properly
        def wrap_edit(edit):
            content = view.substr(region)
            wrapped = char + content + closing
            view.replace(edit, region, wrapped)

        return ("smart_pairs_wrap_selection", {"char": char, "closing": closing})

    def _is_in_string(self, scope) :
        """Check if the cursor is inside a string."""
        return "string.quoted" in scope or "string" in scope


class SmartPairsWrapSelectionCommand(sublime_plugin.TextCommand):
    """Command to wrap selection in brackets/quotes."""

    def run(self, edit, char, closing):
        for region in self.view.sel():
            if region.empty():
                # Just insert the pair at cursor
                self.view.insert(edit, region.begin(), char + closing)
                # Move cursor between the pair
                self.view.sel().clear()
                self.view.sel().add(
                    sublime.Region(region.begin() + 1, region.begin() + 1)
                )
            else:
                # Wrap the selection
                content = self.view.substr(region)
                wrapped = char + content + closing
                self.view.replace(edit, region, wrapped)
                # Restore selection around the original content
                start = region.begin()
                original_len = len(content)
                self.view.sel().clear()
                self.view.sel().add(sublime.Region(start + 1, start + 1 + original_len))


class SmartPairsBackspaceCommand(sublime_plugin.TextCommand):
    """Smart backspace that deletes empty pairs."""

    PAIRS = {
        "()": "()",
        "[]": "[]",
        "{}": "{}",
        '""': '""',
        "''": "''",
        "``": "``",
    }

    def run(self, edit):
        for region in self.view.sel():
            if not region.empty():
                # Normal backspace for selections
                self.view.erase(edit, region)
                continue

            cursor = region.begin()
            if cursor == 0:
                continue

            # Check if we're between a pair
            prev_char = self.view.substr(cursor - 1)
            next_char = self.view.substr(cursor)
            pair = prev_char + next_char

            if pair in self.PAIRS.values():
                # Delete both characters
                delete_region = sublime.Region(cursor - 1, cursor + 1)
                self.view.erase(edit, delete_region)
            else:
                # Normal backspace
                self.view.erase(edit, sublime.Region(cursor - 1, cursor))


class SmartPairsAutoIndentCommand(sublime_plugin.TextCommand):
    """Auto-indent braces on new lines."""

    def run(self, edit):
        for region in self.view.sel():
            cursor = region.begin()
            line = self.view.line(cursor)
            line_text = self.view.substr(line)

            # Check if this line only has whitespace and a closing brace
            stripped = line_text.strip()
            if stripped in ("}", ")"):
                # Calculate the indentation level
                indent = self._get_indent(self.view, line.begin())
                # Replace line with properly indented closing brace
                new_text = indent + stripped
                self.view.replace(edit, line, new_text)

    def _get_indent(self, view: sublime.View, pos: int) -> str:
        """Get the indentation level at a position."""
        line = view.line(pos)
        line_text = view.substr(line)

        # Find the indentation
        indent = ""
        for char in line_text:
            if char in " \t":
                indent += char
            else:
                break

        return indent
