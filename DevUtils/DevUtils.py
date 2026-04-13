"""
DevUtils - Developer utilities for Sublime Text.

Encoding/decoding, formatting, generation, and conversion utilities.
"""

import sublime
import sublime_plugin
import json
import base64
import urllib.parse
import hashlib
import uuid
import time
from datetime import datetime, timezone


def get_selection(view: sublime.View) -> str:
    """Get current selection or entire view if no selection."""
    for region in view.sel():
        if not region.empty():
            return view.substr(region)
    # If no selection, return entire view
    return view.substr(sublime.Region(0, view.size()))


def replace_selection(view: sublime.View, edit: sublime.Edit, text: str) -> int:
    """Replace current selection with text."""
    count = 0
    for region in view.sel():
        if not region.empty():
            view.replace(edit, region, text)
            count += 1
    return count


# =============================================================================
# JSON Utilities
# =============================================================================


class DevUtilsFormatJsonCommand(sublime_plugin.TextCommand):
    """Format JSON with pretty printing."""

    def run(self, edit):
        text = get_selection(self.view)
        try:
            data = json.loads(text)
            formatted = json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True)
            if replace_selection(self.view, edit, formatted) == 0:
                self.view.replace(edit, sublime.Region(0, self.view.size()), formatted)
        except ValueError as e:
            sublime.status_message("DevUtils: Invalid JSON - " + str(e))


class DevUtilsMinifyJsonCommand(sublime_plugin.TextCommand):
    """Minify JSON to single line."""

    def run(self, edit):
        text = get_selection(self.view)
        try:
            data = json.loads(text)
            minified = json.dumps(data, separators=(",", ":"), ensure_ascii=False)
            if replace_selection(self.view, edit, minified) == 0:
                self.view.replace(edit, sublime.Region(0, self.view.size()), minified)
        except json.JSONDecodeError as e:
            sublime.status_message("DevUtils: Invalid JSON - " + str(e))


class DevUtilsValidateJsonCommand(sublime_plugin.TextCommand):
    """Validate JSON syntax."""

    def run(self, edit):
        text = get_selection(self.view)
        try:
            json.loads(text)
            sublime.status_message("DevUtils: Valid JSON")
        except ValueError as e:
            sublime.status_message("DevUtils: Invalid JSON - " + str(e))


# =============================================================================
# Encoding Utilities
# =============================================================================


class DevUtilsBase64EncodeCommand(sublime_plugin.TextCommand):
    """Base64 encode selection."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return
        encoded = base64.b64encode(text.encode("utf-8")).decode("utf-8")
        replace_selection(self.view, edit, encoded)
        sublime.status_message("DevUtils: Base64 encoded")


class DevUtilsBase64DecodeCommand(sublime_plugin.TextCommand):
    """Base64 decode selection."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return
        try:
            decoded = base64.b64decode(text.encode("utf-8")).decode("utf-8")
            replace_selection(self.view, edit, decoded)
            sublime.status_message("DevUtils: Base64 decoded")
        except Exception as e:
            sublime.status_message("DevUtils: Invalid Base64 - " + str(e))


class DevUtilsUrlEncodeCommand(sublime_plugin.TextCommand):
    """URL encode selection."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return
        encoded = urllib.parse.quote(text)
        replace_selection(self.view, edit, encoded)
        sublime.status_message("DevUtils: URL encoded")


class DevUtilsUrlDecodeCommand(sublime_plugin.TextCommand):
    """URL decode selection."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return
        try:
            decoded = urllib.parse.unquote(text)
            replace_selection(self.view, edit, decoded)
            sublime.status_message("DevUtils: URL decoded")
        except Exception as e:
            sublime.status_message("DevUtils: Invalid URL encoding - " + str(e))


# =============================================================================
# Hash Utilities
# =============================================================================


class DevUtilsHashMd5Command(sublime_plugin.TextCommand):
    """MD5 hash of selection."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return
        hash_val = hashlib.md5(text.encode("utf-8")).hexdigest()
        replace_selection(self.view, edit, hash_val)
        sublime.status_message("DevUtils: MD5 hash")


class DevUtilsHashSha256Command(sublime_plugin.TextCommand):
    """SHA256 hash of selection."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return
        hash_val = hashlib.sha256(text.encode("utf-8")).hexdigest()
        replace_selection(self.view, edit, hash_val)
        sublime.status_message("DevUtils: SHA256 hash")


# =============================================================================
# Generation Utilities
# =============================================================================


class DevUtilsGenerateUuidCommand(sublime_plugin.TextCommand):
    """Generate UUID v4 at cursor."""

    def run(self, edit):
        new_uuid = str(uuid.uuid4())
        for region in self.view.sel():
            self.view.insert(edit, region.begin(), new_uuid)
        sublime.status_message("DevUtils: Generated UUID v4")


class DevUtilsGenerateUlidCommand(sublime_plugin.TextCommand):
    """Generate ULID at cursor."""

    def run(self, edit):
        try:
            import ulid

            new_ulid = str(ulid.new())
        except ImportError:
            # Fallback: generate timestamp-based random ID
            import random

            timestamp = int(time.time() * 1000)
            random_part = "".join(
                random.choices("0123456789ABCDEFGHJKMNPQRSTVWXYZ", k=16)
            )
            new_ulid = format(timestamp, "010x") + random_part

        for region in self.view.sel():
            self.view.insert(edit, region.begin(), new_ulid)
        sublime.status_message("DevUtils: Generated ULID")


class DevUtilsGeneratePasswordCommand(sublime_plugin.TextCommand):
    """Generate random password at cursor."""

    def run(self, edit, length: int = 16, symbols: bool = True):
        import random
        import string

        chars = string.ascii_letters + string.digits
        if symbols:
            chars += "!@#$%^&*()_+-=[]{}|;:,.<>?"

        password = "".join(random.choices(chars, k=length))

        for region in self.view.sel():
            self.view.insert(edit, region.begin(), password)
        sublime.status_message("DevUtils: Generated " + str(length) + " char password")


# =============================================================================
# Timestamp Utilities
# =============================================================================


class DevUtilsUnixTimestampCommand(sublime_plugin.TextCommand):
    """Insert current Unix timestamp."""

    def run(self, edit, milliseconds: bool = False):
        if milliseconds:
            ts = int(time.time() * 1000)
        else:
            ts = int(time.time())

        for region in self.view.sel():
            self.view.insert(edit, region.begin(), str(ts))
        sublime.status_message("DevUtils: Inserted timestamp (" + str(ts) + ")")


class DevUtilsTimestampToDateCommand(sublime_plugin.TextCommand):
    """Convert Unix timestamp to human readable date."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return

        try:
            # Try to parse as integer timestamp
            ts = int(text.strip())
            # Determine if milliseconds or seconds
            if ts > 1000000000000:
                ts = ts / 1000.0

            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            formatted = dt.strftime("%Y-%m-%d %H:%M:%S UTC")
            replace_selection(self.view, edit, formatted)
            sublime.status_message("DevUtils: Converted to date")
        except (ValueError, OSError) as e:
            sublime.status_message("DevUtils: Invalid timestamp - " + str(e))


class DevUtilsDateToTimestampCommand(sublime_plugin.TextCommand):
    """Convert date string to Unix timestamp."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return

        # Try common date formats
        formats = [
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d",
            "%d/%m/%Y %H:%M:%S",
            "%d/%m/%Y",
            "%m/%d/%Y %H:%M:%S",
            "%m/%d/%Y",
            "%Y-%m-%dT%H:%M:%S",
            "%Y-%m-%dT%H:%M:%SZ",
        ]

        text = text.strip()
        for fmt in formats:
            try:
                dt = datetime.strptime(text, fmt)
                dt = dt.replace(tzinfo=timezone.utc)
                ts = int(dt.timestamp())
                replace_selection(self.view, edit, str(ts))
                sublime.status_message("DevUtils: Converted to timestamp")
                return
            except ValueError:
                continue

        sublime.status_message("DevUtils: Could not parse date format")


# =============================================================================
# JWT Utilities
# =============================================================================


class DevUtilsDecodeJwtCommand(sublime_plugin.TextCommand):
    """Decode JWT payload (without verification)."""

    def run(self, edit):
        text = get_selection(self.view)
        if not text:
            return

        try:
            parts = text.strip().split(".")
            if len(parts) != 3:
                raise ValueError("Invalid JWT format")

            # Decode payload (middle part)
            payload_b64 = parts[1]
            # Add padding if needed
            padding = 4 - len(payload_b64) % 4
            if padding != 4:
                payload_b64 += "=" * padding

            payload_json = base64.urlsafe_b64decode(payload_b64).decode("utf-8")
            payload = json.loads(payload_json)
            formatted = json.dumps(payload, indent=2, ensure_ascii=False)

            replace_selection(self.view, edit, formatted)
            sublime.status_message("DevUtils: JWT decoded")
        except Exception as e:
            sublime.status_message("DevUtils: Invalid JWT - " + str(e))


# =============================================================================
# Diff Utilities
# =============================================================================


class DevUtilsDiffSelectionsCommand(sublime_plugin.TextCommand):
    """Compare two selected regions."""

    def run(self, edit):
        selections = list(self.view.sel())
        if len(selections) != 2:
            sublime.status_message("DevUtils: Select exactly 2 regions to compare")
            return

        text1 = self.view.substr(selections[0])
        text2 = self.view.substr(selections[1])

        if text1 == text2:
            sublime.status_message("DevUtils: Selections are identical")
        else:
            # Create a diff output
            import difflib

            diff = list(
                difflib.unified_diff(
                    text1.splitlines(keepends=True),
                    text2.splitlines(keepends=True),
                    fromfile="Selection 1",
                    tofile="Selection 2",
                )
            )

            if diff:
                diff_text = "".join(diff)
                # Show in a new file
                new_view = self.view.window().new_file()
                new_view.set_name("Diff Results")
                new_view.run_command("append", {"characters": diff_text})
                new_view.set_read_only(True)
                new_view.assign_syntax("Packages/Diff/Diff.sublime-syntax")
            else:
                sublime.status_message(
                    "DevUtils: Selections have same content (different line endings)"
                )


def plugin_loaded():
    print("DevUtils v1.0.0 loaded")


def plugin_unloaded():
    print("DevUtils unloaded")
