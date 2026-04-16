"""
SublimeUtils - Shared utilities for Sublime Text packages.
Provides common async subprocess runners, settings management, and UI helpers.
"""

import sublime
import sublime_plugin
import threading
import subprocess
import os
import json
import logging
from functools import wraps


def get_logger(name):
    """Get a logger with the given name."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(name)s: %(message)s"))
        logger.addHandler(handler)
    is_debug = sublime.load_settings("Preferences.sublime-settings").get("debug", False)
    logger.setLevel(logging.DEBUG if is_debug else logging.WARNING)
    return logger


class SettingsManager:
    """Manages plugin settings with caching and change detection."""

    _cache = {}
    _locks = {}

    def __init__(self, plugin_name):
        self.plugin_name = plugin_name
        self.settings_file = plugin_name + ".sublime-settings"
        self._settings = None
        self._lock = SettingsManager._locks.setdefault(plugin_name, threading.Lock())
        self.logger = get_logger(plugin_name + ".Settings")

    def get_settings(self) -> sublime.Settings:
        """Get the settings object, loading if necessary."""
        if self._settings is None:
            self._settings = sublime.load_settings(self.settings_file)
        return self._settings

    def get(self, key, default=None):
        """Get a setting value with default."""
        return self.get_settings().get(key, default)

    def set(self, key, value):
        """Set a setting value."""
        with self._lock:
            self.get_settings().set(key, value)
            sublime.save_settings(self.settings_file)
            SettingsManager._cache[self.plugin_name + "." + key] = value

    def get_project_setting(self, key, default=None):
        """Get a project-specific setting if available."""
        window = sublime.active_window()
        if window:
            project_data = window.project_data()
            if project_data and "settings" in project_data:
                plugin_settings = project_data["settings"].get(self.plugin_name, {})
                return plugin_settings.get(key, self.get(key, default))
        return self.get(key, default)


class AsyncRunner:
    """Async subprocess runner with callback support."""

    def __init__(self):
        self.logger = get_logger("AsyncRunner")
        self._active_processes = {}
        self._lock = threading.Lock()

    def run(
        self,
        cmd,
        cwd=None,
        env=None,
        timeout=None,
        on_complete=None,
        on_error=None,
    ) -> threading.Thread:
        """
        Run a command asynchronously.

        Args:
            cmd: Command and arguments as list
            cwd: Working directory
            env: Environment variables
            timeout: Timeout in seconds
            on_complete: Callback(stdout, stderr, returncode) on success
            on_error: Callback(exception) on failure
        """
        thread = threading.Thread(
            target=self._run_in_thread,
            args=(cmd, cwd, env, timeout, on_complete, on_error),
            daemon=True,
        )
        thread.start()
        return thread

    def _run_in_thread(self, cmd, cwd, env, timeout, on_complete, on_error):
        """Internal thread runner."""
        cmd_key = " ".join(cmd[:3])
        try:
            merged_env = os.environ.copy()
            if env:
                merged_env.update(env)

            with self._lock:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    cwd=cwd,
                    env=merged_env,
                    universal_newlines=True,
                )
                self._active_processes[cmd_key] = proc

            try:
                stdout, stderr = proc.communicate(timeout=timeout)
                returncode = proc.returncode
            except subprocess.TimeoutExpired:
                proc.kill()
                stdout, stderr = proc.communicate()
                returncode = -1
                self.logger.warning("Command timed out: " + " ".join(cmd))

            with self._lock:
                self._active_processes.pop(cmd_key, None)

            if on_complete:
                sublime.set_timeout(lambda: on_complete(stdout, stderr, returncode), 0)

        except Exception as e:
            self.logger.error("Error running command: " + str(e))
            if on_error:
                sublime.set_timeout(lambda: on_error(e), 0)

    def cancel(self, cmd_prefix) -> bool:
        """Cancel a running process by command prefix."""
        with self._lock:
            for key, proc in list(self._active_processes.items()):
                if key.startswith(cmd_prefix):
                    proc.kill()
                    del self._active_processes[key]
                    return True
        return False


class PanelManager:
    """Manages output panels for plugins."""

    def __init__(self, window: sublime.Window, panel_name):
        self.window = window
        self.panel_name = panel_name
        self.panel = None

    def get_panel(self, create: bool = True):
        """Get or create the output panel."""
        if self.panel is None or not self.panel.is_valid():
            self.panel = self.window.find_output_panel(self.panel_name)
            if self.panel is None and create:
                self.panel = self.window.create_output_panel(self.panel_name)
                self.panel.set_read_only(True)
                self.panel.settings().set("line_numbers", False)
                self.panel.settings().set("gutter", False)
                self.panel.settings().set("word_wrap", True)
        return self.panel

    def show(self, content, clear=True, syntax=None):
        """Show content in the panel."""
        panel = self.get_panel()
        if panel is None:
            return

        panel.set_read_only(False)
        if clear:
            panel.run_command("select_all")
            panel.run_command("right_delete")

        panel.run_command("append", {"characters": content})

        if syntax:
            panel.assign_syntax(syntax)

        panel.set_read_only(True)
        self.window.run_command("show_panel", {"panel": "output." + self.panel_name})

    def hide(self):
        """Hide the panel."""
        self.window.run_command("hide_panel", {"panel": "output." + self.panel_name})

    def clear(self):
        """Clear the panel content."""
        panel = self.get_panel(create=False)
        if panel:
            panel.set_read_only(False)
            panel.run_command("select_all")
            panel.run_command("right_delete")
            panel.set_read_only(True)


class StatusBarManager:
    """Manages status bar messages with auto-clear."""

    def __init__(self):
        self._generations = {}

    def show(self, view, key, message, timeout=5000):
        """Show a status message with optional auto-clear."""
        view.set_status(key, message)

        # Increment generation for this key
        current_gen = self._generations.get(key, 0) + 1
        self._generations[key] = current_gen

        if timeout > 0:

            def make_clear_fn(k, gen, v):
                def clear_fn():
                    if self._generations.get(k) == gen:
                        v.erase_status(k)
                        self._generations.pop(k, None)

                return clear_fn

            sublime.set_timeout(make_clear_fn(key, current_gen, view), timeout)

    def clear(self, view, key):
        """Clear a status message."""
        view.erase_status(key)
        self._generations.pop(key, None)


class Debouncer:
    """Debounce function calls."""

    def __init__(self):
        self._generations = {}
        self._lock = threading.Lock()

    def debounce(self, key, fn, delay_ms=500):
        """Debounce a function call."""
        with self._lock:
            current_gen = self._generations.get(key, 0) + 1
            self._generations[key] = current_gen

        def make_wrapper(k, gen):
            def wrapper():
                with self._lock:
                    if self._generations.get(k) == gen:
                        self._generations.pop(k, None)
                fn()

            return wrapper

        sublime.set_timeout(make_wrapper(key, current_gen), delay_ms)

    def cancel(self, key):
        """Cancel a pending debounced call."""
        with self._lock:
            self._generations.pop(key, None)


class FileUtils:
    """File and path utilities."""

    @staticmethod
    def expand_path(path):
        """Expand user home and environment variables in path."""
        return os.path.expandvars(os.path.expanduser(path))

    @staticmethod
    def get_project_root(view: sublime.View):
        """Get the project root for a view."""
        window = view.window()
        if window:
            folders = window.folders()
            if folders:
                file_path = view.file_name()
                if file_path:
                    for folder in folders:
                        if file_path.startswith(folder):
                            return folder
                return folders[0]
        return None

    @staticmethod
    def detect_language(view: sublime.View):
        """Detect the language from scope or extension."""
        scope = view.scope_name(0)

        lang_map = {
            "source.python": "Python",
            "source.js": "JavaScript",
            "source.ts": "TypeScript",
            "source.jsx": "JSX",
            "source.tsx": "TSX",
            "source.rust": "Rust",
            "source.go": "Go",
            "source.solidity": "Solidity",
            "source.c": "C",
            "source.c++": "C++",
            "source.java": "Java",
            "text.html": "HTML",
            "source.css": "CSS",
            "source.json": "JSON",
            "source.yaml": "YAML",
            "text.markdown": "Markdown",
            "source.shell": "Shell",
            "source.sql": "SQL",
        }

        for key, lang in lang_map.items():
            if key in scope:
                return lang

        file_name = view.file_name()
        if file_name:
            ext = os.path.splitext(file_name)[1].lower()
            ext_map = {
                ".py": "Python",
                ".js": "JavaScript",
                ".ts": "TypeScript",
                ".jsx": "JSX",
                ".tsx": "TSX",
                ".rs": "Rust",
                ".go": "Go",
                ".sol": "Solidity",
                ".c": "C",
                ".cpp": "C++",
                ".h": "C",
                ".java": "Java",
                ".html": "HTML",
                ".css": "CSS",
                ".json": "JSON",
                ".yaml": "YAML",
                ".yml": "YAML",
                ".md": "Markdown",
                ".sh": "Shell",
                ".sql": "SQL",
                ".mdx": "MDX",
                ".dockerfile": "Dockerfile",
            }
            if ext in ext_map:
                return ext_map[ext]

        return "Unknown"


class CommandHelper:
    """Helpers for creating commands."""

    @staticmethod
    def get_selection(view: sublime.View):
        """Get the current selection or entire view content."""
        selection = view.sel()
        if len(selection) == 1 and selection[0].empty():
            region = sublime.Region(0, view.size())
        else:
            region = selection[0]
        return view.substr(region)

    @staticmethod
    def replace_selection(view: sublime.View, edit: sublime.Edit, text):
        """Replace the current selection with text."""
        selection = view.sel()
        for region in selection:
            view.replace(edit, region, text)

    @staticmethod
    def insert_at_cursor(view: sublime.View, edit: sublime.Edit, text):
        """Insert text at cursor position."""
        for region in view.sel():
            view.insert(edit, region.begin(), text)


def main_thread(fn):
    """Decorator to ensure function runs on main thread."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        sublime.set_timeout(lambda: fn(*args, **kwargs), 0)

    return wrapper


def run_on_main_thread(fn, *args, **kwargs):
    """Run a function on the main thread."""
    sublime.set_timeout(lambda: fn(*args, **kwargs), 0)


class NoopCommand(sublime_plugin.ApplicationCommand):
    """A no-operation command for disabling keybindings.

    Use this when you want to unbind a key by assigning it to "noop"
    in your keymap files. This silences the "no command for selector"
    warnings in the console.
    """

    def run(self):
        pass


__all__ = [
    "SettingsManager",
    "AsyncRunner",
    "PanelManager",
    "StatusBarManager",
    "Debouncer",
    "FileUtils",
    "CommandHelper",
    "get_logger",
    "main_thread",
    "run_on_main_thread",
    "NoopCommand",
]
