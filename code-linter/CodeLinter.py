"""
CodeLinter - Modern linting framework for Sublime Text 4.
Replaces SublimeLinter with modern async patterns and LSP integration.
"""

import sublime
import sublime_plugin
import os
import re
import subprocess
import threading
from collections import defaultdict


class Severity:
    """Lint severity levels."""

    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


class LintError(object):
    """Represents a single lint error."""

    def __init__(self, line, col, message, severity, code=None, linter=None):
        self.line = line
        self.col = col
        self.message = message
        self.severity = severity
        self.code = code
        self.linter = linter


class LinterBase:
    """Base class for language-specific linters."""

    language = ""
    command = []
    regex_pattern = ""
    enabled = True

    def __init__(self, view):
        self.view = view
        self._compile_regex()

    def _compile_regex(self):
        """Compile the error parsing regex."""
        if self.regex_pattern:
            self._regex = re.compile(self.regex_pattern, re.MULTILINE)
        else:
            self._regex = None

    def run(self, code, callback) -> None:
        """Run the linter asynchronously."""
        if not self.enabled or not self.command:
            callback([])
            return

        file_path = self.view.file_name()
        cwd = os.path.dirname(file_path) if file_path else None

        def lint_thread():
            try:
                errors = self._run_sync(code, cwd)
                sublime.set_timeout(lambda: callback(errors), 0)
            except Exception:
                # Errors are handled in _run_sync, just callback empty
                sublime.set_timeout(lambda: callback([]), 0)

        threading.Thread(target=lint_thread, daemon=True).start()

    def _run_sync(self, code, cwd):
        """Run linter synchronously. Override for custom behavior."""
        cmd = self._build_command()
        proc = None

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=cwd,
                universal_newlines=True,
            )
            stdout, stderr = proc.communicate(input=code, timeout=30)
            return self._parse_output(stdout + stderr)
        except subprocess.TimeoutExpired:
            if proc:
                proc.kill()
            return []
        except OSError as e:
            # Tool not found - warn once with install instructions
            if "No such file or directory" in str(e):
                cmd_name = self.command[0] if self.command else "linter"
                install_cmds = {
                    "eslint": "npm install -g eslint",
                    "ruff": "pip install ruff",
                    "mypy": "pip install mypy",
                    "solhint": "npm install -g solhint",
                    "cargo": "rustup component add clippy",
                    "go": "Install Go from golang.org",
                }
                install_cmd = install_cmds.get(cmd_name, "Install " + cmd_name)
                warn_once_about_missing_linter(cmd_name, install_cmd)
            return []
        except Exception:
            return []

    def _build_command(self):
        """Build the linter command."""
        return self.command

    def _parse_output(self, output):
        """Parse linter output into LintError objects."""
        errors = []

        if not self._regex:
            return errors

        for match in self._regex.finditer(output):
            groups = match.groupdict()

            line = int(groups.get("line", 1)) - 1  # 0-indexed
            col = int(groups.get("col", 1)) - 1
            message = groups.get("message", "").strip()
            code = groups.get("code")

            # Determine severity
            severity_str = groups.get("severity", "warning").lower()
            if (
                "error" in severity_str
                or "fatal" in severity_str
                or "e" in severity_str
            ):
                severity = Severity.ERROR
            elif "warn" in severity_str or "w" in severity_str:
                severity = Severity.WARNING
            else:
                severity = Severity.INFO

            errors.append(LintError(line, col, message, severity, code, self.language))

        return errors


# =============================================================================
# Language-specific Linters
# =============================================================================


class PythonRuffLinter(LinterBase):
    """Python linter using ruff."""

    language = "python"
    command = ["ruff", "check", "--output-format", "text", "-"]
    regex_pattern = r"(?P<line>\d+):(?P<col>\d+):\s*(?P<code>\w+)\s*(?P<message>.*)"

    def _build_command(self):
        """Build ruff command with any additional args from settings."""
        settings = sublime.load_settings("code-linter.sublime-settings")
        python_settings = settings.get("python", {})
        extra_args = python_settings.get("ruff_args", [])

        return ["ruff", "check", "--output-format", "text"] + extra_args + ["-"]


class PythonMypyLinter(LinterBase):
    """Python type checking with mypy."""

    language = "python"
    command = ["mypy", "--no-error-summary", "--show-column-numbers", "-"]
    regex_pattern = r"<stdin>:(?P<line>\d+):(?:(?P<col>\d+):)?\s*(?P<severity>error|warning|note):\s*(?P<message>.*)"


class TypeScriptESLintLinter(LinterBase):
    """TypeScript/JavaScript linter using ESLint."""

    language = "typescript"
    command = [
        "eslint",
        "--format",
        "compact",
        "--stdin",
        "--stdin-filename",
        "stdin.ts",
    ]
    regex_pattern = r"stdin\.ts:\s*line\s*(?P<line>\d+),\s*col\s*(?P<col>\d+),\s*(?P<severity>Error|Warning|Info)\s*-\s*(?P<message>.*)"


class SoliditySolhintLinter(LinterBase):
    """Solidity linter using solhint."""

    language = "solidity"
    command = ["solhint", "stdin"]
    regex_pattern = r"stdin\s+(?P<line>\d+):(?P<col>\d+)\s+(?P<severity>error|warning)\s+(?P<message>[^\[]+)(?:\[(?P<code>[^\]]+)\])?"


class RustClippyLinter(LinterBase):
    """Rust linter using cargo clippy."""

    language = "rust"
    command = []  # Requires file path, handled in _run_sync
    regex_pattern = r"-->(?P<file>[^:]+):(?P<line>\d+):(?P<col>\d+)\s*\|[^\n]*\n[^|]*\|\s*(?P<message>.*)"

    def _run_sync(self, code, cwd):
        file_path = self.view.file_name()
        if not file_path:
            return []

        try:
            proc = subprocess.Popen(
                ["cargo", "clippy", "--message-format=short"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=os.path.dirname(file_path),
                universal_newlines=True,
            )
            stdout, stderr = proc.communicate(timeout=60)
            return self._parse_output(stdout + stderr)
        except Exception:
            return []


class GoVetLinter(LinterBase):
    """Go linter using go vet."""

    language = "go"
    command = []
    regex_pattern = r"(?P<file>[^:]+):(?P<line>\d+):(?P<col>\d+):\s*(?P<message>.*)"

    def _run_sync(self, code, cwd):
        file_path = self.view.file_name()
        if not file_path:
            return []

        try:
            proc = subprocess.Popen(
                ["go", "vet", file_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=os.path.dirname(file_path),
                universal_newlines=True,
            )
            stdout, stderr = proc.communicate(timeout=30)
            return self._parse_output(stdout + stderr)
        except Exception:
            return []


# =============================================================================
# Linter Registry
# =============================================================================

LINTER_REGISTRY = {
    "python": [PythonRuffLinter, PythonMypyLinter],
    "typescript": [TypeScriptESLintLinter],
    "javascript": [TypeScriptESLintLinter],
    "solidity": [SoliditySolhintLinter],
    "rust": [RustClippyLinter],
    "go": [GoVetLinter],
}


def get_linters_for_view(view):
    """Get appropriate linters for a view."""
    language = detect_language(view)
    linter_classes = LINTER_REGISTRY.get(language, [])

    settings = sublime.load_settings("code-linter.sublime-settings")
    lang_settings = settings.get(language, {})

    if not lang_settings.get("enabled", True):
        return []

    linters = []
    enabled_linters = lang_settings.get("linters", [])

    for linter_class in linter_classes:
        linter = linter_class(view)
        if enabled_linters and linter_class.__name__ not in enabled_linters:
            linter.enabled = False
        linters.append(linter)

    return linters


def detect_language(view):
    """Detect the programming language."""
    scope = view.scope_name(0)

    lang_map = {
        "source.python": "python",
        "source.js": "javascript",
        "source.ts": "typescript",
        "source.jsx": "javascript",
        "source.tsx": "typescript",
        "source.rust": "rust",
        "source.go": "go",
        "source.solidity": "solidity",
    }

    for key, lang in lang_map.items():
        if key in scope:
            return lang

    file_path = view.file_name()
    if file_path:
        ext = os.path.splitext(file_path)[1].lower()
        ext_map = {
            ".py": "python",
            ".js": "javascript",
            ".ts": "typescript",
            ".jsx": "javascript",
            ".tsx": "typescript",
            ".rs": "rust",
            ".go": "go",
            ".sol": "solidity",
        }
        return ext_map.get(ext, "unknown")

    return "unknown"


# =============================================================================
# Highlighter
# =============================================================================


class ErrorHighlighter:
    """Manages error highlights in views."""

    ERROR_KEY = "codelinter-error"
    WARNING_KEY = "codelinter-warning"
    INFO_KEY = "codelinter-info"
    GUTTER_ICON = "dot"  # Sublime's built-in icon

    def __init__(self, view):
        self.view = view
        self.errors = []

    def clear(self):
        """Clear all highlights."""
        self.view.erase_regions(self.ERROR_KEY)
        self.view.erase_regions(self.WARNING_KEY)
        self.view.erase_regions(self.INFO_KEY)
        self.errors = []

    def highlight(self, errors):
        """Highlight errors in the view."""
        self.clear()
        self.errors = errors

        error_regions = []
        warning_regions = []
        info_regions = []

        settings = sublime.load_settings("code-linter.sublime-settings")
        show_gutter = settings.get("show_gutter_icons", True)

        for error in errors:
            # Convert line/col to point
            point = self.view.text_point(error.line, error.col)
            region = sublime.Region(point, point + 1)

            if error.severity == Severity.ERROR:
                error_regions.append(region)
            elif error.severity == Severity.WARNING:
                warning_regions.append(region)
            else:
                info_regions.append(region)

        # Apply highlights
        scope_map = {
            self.ERROR_KEY: ("invalid.deprecated", error_regions),
            self.WARNING_KEY: ("invalid", warning_regions),
            self.INFO_KEY: ("comment", info_regions),
        }

        for key, (scope, regions) in scope_map.items():
            if regions:
                flags = (
                    sublime.DRAW_SQUIGGLY_UNDERLINE
                    | sublime.DRAW_NO_FILL
                    | sublime.DRAW_NO_OUTLINE
                )
                if show_gutter:
                    flags |= sublime.DRAW_NO_FILL  # Just the underline

                icon = self.GUTTER_ICON if show_gutter else ""
                self.view.add_regions(key, regions, scope, icon, flags)

        # Update status bar
        self._update_status_bar()

    def _update_status_bar(self):
        """Update the status bar with error counts."""
        error_count = sum(1 for e in self.errors if e.severity == Severity.ERROR)
        warning_count = sum(1 for e in self.errors if e.severity == Severity.WARNING)

        if error_count or warning_count:
            status = "L: {} W: {}".format(error_count, warning_count)
            self.view.set_status("codelinter", status)
        else:
            self.view.erase_status("codelinter")


# =============================================================================
# Main Plugin
# =============================================================================


class CodeLinterCore:
    """Core linting orchestration."""

    _instance = None
    _highlighters = {}
    _pending_lints = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(CodeLinterCore, cls).__new__(cls)
        return cls._instance

    def lint_view(self, view, on_save=False):
        """Lint a single view."""
        settings = sublime.load_settings("code-linter.sublime-settings")

        # Check if lint on save/type is enabled
        if on_save and not settings.get("lint_on_save", True):
            return
        if not on_save and not settings.get("lint_on_type", True):
            return

        file_path = view.file_name()
        if not file_path:
            return

        linters = get_linters_for_view(view)
        if not linters:
            return

        # Get view content
        content = view.substr(sublime.Region(0, view.size()))

        # Initialize highlighter
        view_id = view.id()
        if view_id not in self._highlighters:
            self._highlighters[view_id] = ErrorHighlighter(view)

        highlighter = self._highlighters[view_id]

        # Collect all errors
        all_errors = []
        completed = [0]
        total = len([l for l in linters if l.enabled])

        if total == 0:
            highlighter.clear()
            return

        def on_linter_complete(errors):
            all_errors.extend(errors)
            completed[0] += 1

            if completed[0] >= total:
                # All linters done, update highlights
                sublime.set_timeout(lambda: highlighter.highlight(all_errors), 0)

        # Run all linters
        for linter in linters:
            if linter.enabled:
                linter.run(content, on_linter_complete)

    def clear_view(self, view):
        """Clear highlights from a view."""
        view_id = view.id()
        if view_id in self._highlighters:
            self._highlighters[view_id].clear()
            del self._highlighters[view_id]


# Global instance
core = CodeLinterCore()

# Track which linters we've already warned about (to avoid console spam)
_missing_linter_warnings = set()


def warn_once_about_missing_linter(linter_name, install_cmd):
    """Warn once per session about a missing linter tool."""
    if linter_name in _missing_linter_warnings:
        return
    _missing_linter_warnings.add(linter_name)
    print("=" * 60)
    print("CodeLinter: " + linter_name + " not found")
    print("To use " + linter_name + ", install it:")
    print("  " + install_cmd)
    print("Or disable " + linter_name + " in CodeLinter settings")
    print("=" * 60)


class CodeLinterEventListener(sublime_plugin.EventListener):
    """Event listener for automatic linting."""

    _pending = {}  # view_id -> generation counter

    def on_modified(self, view):
        """Lint on file modification (with debounce)."""
        view_id = view.id()

        # Increment generation for this view
        current_gen = self._pending.get(view_id, 0) + 1
        self._pending[view_id] = current_gen

        # Set new timer
        settings = sublime.load_settings("code-linter.sublime-settings")
        delay = settings.get("lint_delay_ms", 500)

        def make_lint_fn(vid, gen):
            def debounced_lint():
                # Only run if this generation is still current
                if self._pending.get(vid) == gen:
                    core.lint_view(view, on_save=False)
                    self._pending.pop(vid, None)

            return debounced_lint

        sublime.set_timeout(make_lint_fn(view_id, current_gen), delay)

    def on_post_save(self, view):
        """Lint on save."""
        core.lint_view(view, on_save=True)

    def on_close(self, view):
        """Clean up when view closes."""
        core.clear_view(view)
        self._pending.pop(view.id(), None)


# =============================================================================
# Commands
# =============================================================================


class CodeLinterLintThisFileCommand(sublime_plugin.TextCommand):
    """Manually lint the current file."""

    def run(self, edit):
        core.lint_view(self.view, on_save=False)
        sublime.status_message("CodeLinter: Linting...")


class CodeLinterLintAllOpenFilesCommand(sublime_plugin.ApplicationCommand):
    """Lint all open files."""

    def run(self):
        for window in sublime.windows():
            for view in window.views():
                core.lint_view(view, on_save=False)
        sublime.status_message("CodeLinter: Linting all open files")


class CodeLinterClearHighlightsCommand(sublime_plugin.TextCommand):
    """Clear all highlights in the current view."""

    def run(self, edit):
        core.clear_view(self.view)
        sublime.status_message("CodeLinter: Highlights cleared")


class CodeLinterShowAllErrorsCommand(sublime_plugin.TextCommand):
    """Show all errors in a quick panel."""

    def run(self, edit):
        view_id = self.view.id()
        highlighter = core._highlighters.get(view_id)

        if not highlighter or not highlighter.errors:
            sublime.status_message("CodeLinter: No errors to show")
            return

        items = []
        for error in highlighter.errors:
            severity = error.severity.value.upper()
            if error.severity == Severity.ERROR:
                prefix = "E"
            elif error.severity == Severity.WARNING:
                prefix = "W"
            else:
                prefix = "I"
            items.append(["{}: Line {}".format(prefix, error.line + 1), error.message])

        def on_select(index):
            if index < 0:
                return
            error = highlighter.errors[index]
            point = self.view.text_point(error.line, error.col)
            self.view.sel().clear()
            self.view.sel().add(sublime.Region(point, point))
            self.view.show_at_center(point)

        self.view.window().show_quick_panel(items, on_select)


class CodeLinterNextErrorCommand(sublime_plugin.TextCommand):
    """Navigate to next error."""

    def run(self, edit):
        view_id = self.view.id()
        highlighter = core._highlighters.get(view_id)

        if not highlighter or not highlighter.errors:
            sublime.status_message("CodeLinter: No errors")
            return

        # Get current cursor position
        cursor = self.view.sel()[0].begin()
        cursor_line = self.view.rowcol(cursor)[0]

        # Find next error
        next_error = None
        for error in sorted(highlighter.errors, key=lambda e: e.line):
            if error.line > cursor_line:
                next_error = error
                break

        # Wrap to first error if at end
        if not next_error:
            next_error = min(highlighter.errors, key=lambda e: e.line)

        if next_error:
            point = self.view.text_point(next_error.line, next_error.col)
            self.view.sel().clear()
            self.view.sel().add(sublime.Region(point, point))
            self.view.show_at_center(point)
            sublime.status_message("CodeLinter: " + next_error.message)


class CodeLinterPreviousErrorCommand(sublime_plugin.TextCommand):
    """Navigate to previous error."""

    def run(self, edit):
        view_id = self.view.id()
        highlighter = core._highlighters.get(view_id)

        if not highlighter or not highlighter.errors:
            sublime.status_message("CodeLinter: No errors")
            return

        # Get current cursor position
        cursor = self.view.sel()[0].begin()
        cursor_line = self.view.rowcol(cursor)[0]

        # Find previous error
        prev_error = None
        for error in sorted(highlighter.errors, key=lambda e: e.line, reverse=True):
            if error.line < cursor_line:
                prev_error = error
                break

        # Wrap to last error if at beginning
        if not prev_error:
            prev_error = max(highlighter.errors, key=lambda e: e.line)

        if prev_error:
            point = self.view.text_point(prev_error.line, prev_error.col)
            self.view.sel().clear()
            self.view.sel().add(sublime.Region(point, point))
            self.view.show_at_center(point)
            sublime.status_message("CodeLinter: " + prev_error.message)


class CodeLinterSettingsCommand(sublime_plugin.ApplicationCommand):
    """Open CodeLinter settings."""

    def run(self):
        sublime.run_command(
            "open_file",
            {"file": "${packages}/code-linter/settings/code-linter.sublime-settings"},
        )


def plugin_loaded():
    print("CodeLinter v1.0.0 loaded")


def plugin_unloaded():
    # Clean up all highlights
    for window in sublime.windows():
        for view in window.views():
            core.clear_view(view)
    print("CodeLinter unloaded")
