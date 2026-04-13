"""
TimeTracker - Local time tracking for Sublime Text.
Similar to WakaTime but stores all data locally.
"""

import sublime
import sublime_plugin
import os
import json
import threading
import time
from datetime import datetime, timedelta
from collections import defaultdict


# Ensure storage directory exists
def get_storage_path():
    """Get the storage path for time tracking data."""
    settings = sublime.load_settings("TimeTracker.sublime-settings")
    path = settings.get("storage_path", "~/.config/thegreataxis/time-tracking")
    expanded_path = os.path.expanduser(os.path.expandvars(path))
    os.makedirs(expanded_path, exist_ok=True)
    return expanded_path


class TimeTracker:
    """Core time tracking logic."""

    _instance = None
    _lock = threading.Lock()
    _write_lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
                    cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self.storage_path = get_storage_path()
        self.current_file = None
        self.current_project = None
        self.last_activity = 0
        self.heartbeat_interval = 120  # 2 minutes
        self.idle_timeout = 300  # 5 minutes
        self._enabled = True
        self._event_buffer = []
        self._buffer_gen = 0
        self._flush_interval = 30  # Flush buffer every 30 seconds
        self._initialized = True

    def _schedule_flush(self):
        """Schedule buffer flush."""
        self._buffer_gen += 1
        current_gen = self._buffer_gen

        def flush_fn():
            if self._buffer_gen == current_gen:
                self._flush_buffer()

        sublime.set_timeout(flush_fn, self._flush_interval * 1000)

    def _flush_buffer(self):
        """Flush event buffer to disk."""
        with self._write_lock:
            if not self._event_buffer:
                return

            events_to_write = self._event_buffer[:]
            self._event_buffer = []

            # Group events by date for efficient writing
            events_by_file = {}
            for event in events_to_write:
                ts = event["timestamp"]
                date_key = ts[:10]  # YYYY-MM-DD
                year, month, day = date_key.split("-")

                year_dir = os.path.join(self.storage_path, year)
                month_dir = os.path.join(year_dir, month)
                daily_file = os.path.join(month_dir, "{}.jsonl".format(day))

                if daily_file not in events_by_file:
                    events_by_file[daily_file] = []
                events_by_file[daily_file].append(event)

            # Write to files
            for daily_file, events in events_by_file.items():
                os.makedirs(os.path.dirname(daily_file), exist_ok=True)
                try:
                    with open(daily_file, "a", encoding="utf-8") as f:
                        for event in events:
                            f.write(json.dumps(event, ensure_ascii=False) + "\n")
                except IOError as e:
                    print("TimeTracker: Error writing events: {}".format(e))

    def is_enabled(self):
        settings = sublime.load_settings("TimeTracker.sublime-settings")
        return settings.get("enabled", True)

    def track_event(self, view: sublime.View, action: str = "edit"):
        """Track a coding event."""
        if not self.is_enabled():
            return

        file_path = view.file_name()
        if not file_path:
            return

        # Check excluded paths
        settings = sublime.load_settings("TimeTracker.sublime-settings")
        excluded_paths = settings.get(
            "excluded_paths", [".git", "node_modules", "__pycache__"]
        )
        for excluded in excluded_paths:
            if excluded in file_path:
                return

        # Check excluded extensions
        excluded_exts = settings.get("excluded_extensions", [".tmp", ".log"])
        _, ext = os.path.splitext(file_path)
        if ext in excluded_exts:
            return

        now = time.time()

        # Check if we're still active on the same file
        if file_path == self.current_file:
            if now - self.last_activity > self.idle_timeout:
                # We've been idle, this is a new session
                pass  # Still track it

        # Get project name
        project = self._detect_project(view)

        # Get language
        language = self._detect_language(view)

        # Record the event
        self._record_event(
            {
                "timestamp": datetime.now().isoformat(),
                "file_path": file_path,
                "file_name": os.path.basename(file_path),
                "language": language,
                "project": project,
                "action": action,
            }
        )

        self.current_file = file_path
        self.current_project = project
        self.last_activity = now

    def _detect_project(self, view: sublime.View):
        """Detect the project name from view."""
        window = view.window()
        if window:
            project_data = window.project_data()
            if project_data and "folders" in project_data:
                folders = project_data["folders"]
                if folders:
                    return os.path.basename(folders[0].get("path", "unknown"))

            folders = window.folders()
            if folders:
                return os.path.basename(folders[0])

        file_path = view.file_name()
        if file_path:
            return os.path.basename(os.path.dirname(file_path))

        return "unknown"

    def _detect_language(self, view: sublime.View):
        """Detect the programming language from view."""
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
        }

        for key, lang in lang_map.items():
            if key in scope:
                return lang

        file_path = view.file_name()
        if file_path:
            ext = os.path.splitext(file_path)[1].lower()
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
            }
            return ext_map.get(ext, "Unknown")

        return "Unknown"

    def _record_event(self, event):
        """Record an event to storage (buffered for performance)."""
        with self._write_lock:
            self._event_buffer.append(event)
            # Flush immediately if buffer gets large
            if len(self._event_buffer) >= 100:
                sublime.set_timeout(self._flush_buffer, 0)
            else:
                self._schedule_flush()

    def get_today_summary(self):
        """Get today's time tracking summary."""
        now = datetime.now()
        year_dir = os.path.join(self.storage_path, str(now.year))
        month_dir = os.path.join(year_dir, str(now.month).zfill(2))
        daily_file = os.path.join(month_dir, str(now.day).zfill(2) + ".jsonl")

        if not os.path.exists(daily_file):
            return {"total_events": 0, "languages": {}, "projects": {}, "files": set()}

        languages = defaultdict(int)
        projects = defaultdict(int)
        files = set()
        total_events = 0

        with self._lock:
            try:
                with open(daily_file, "r", encoding="utf-8") as f:
                    for line in f:
                        event = json.loads(line.strip())
                        total_events += 1
                        languages[event["language"]] += 1
                        projects[event["project"]] += 1
                        files.add(event["file_path"])
            except (json.JSONDecodeError, IOError):
                pass

        return {
            "total_events": total_events,
            "languages": dict(languages),
            "projects": dict(projects),
            "files": len(files),
        }

    def get_weekly_summary(self):
        """Get this week's summary."""
        now = datetime.now()
        week_start = now - timedelta(days=now.weekday())

        week_events = []
        for i in range(7):
            day = week_start + timedelta(days=i)
            year_dir = os.path.join(self.storage_path, str(day.year))
            month_dir = os.path.join(year_dir, str(day.month).zfill(2))
            daily_file = os.path.join(month_dir, str(day.day).zfill(2) + ".jsonl")

            if os.path.exists(daily_file):
                with self._lock:
                    try:
                        with open(daily_file, "r", encoding="utf-8") as f:
                            for line in f:
                                week_events.append(json.loads(line.strip()))
                    except (json.JSONDecodeError, IOError):
                        pass

        languages = defaultdict(int)
        projects = defaultdict(int)
        daily_counts = defaultdict(int)

        for event in week_events:
            languages[event["language"]] += 1
            projects[event["project"]] += 1
            day = event["timestamp"][:10]  # YYYY-MM-DD
            daily_counts[day] += 1

        return {
            "total_events": len(week_events),
            "languages": dict(languages),
            "projects": dict(projects),
            "daily_counts": dict(daily_counts),
        }


# Global tracker instance
tracker = TimeTracker()


class TimeTrackerEventListener(sublime_plugin.EventListener):
    """Event listener for tracking coding activity."""

    def on_modified(self, view):
        """Track when file is modified."""
        tracker.track_event(view, "edit")

    def on_activated(self, view):
        """Track when file is activated."""
        tracker.track_event(view, "view")

    def on_deactivated(self, view):
        """Track when leaving a file."""
        pass  # Could track this but usually not needed

    def on_close(self, view):
        """Track when file is closed."""
        tracker.track_event(view, "close")


class TimeTrackerOpenDashboardCommand(sublime_plugin.ApplicationCommand):
    """Open the time tracking dashboard in browser."""

    def run(self):
        # For now, show a quick panel with summary
        tracker = TimeTracker()
        today = tracker.get_today_summary()

        lines = [
            "TimeTracker - Today Summary",
            "",
            "Total Events: " + str(today["total_events"]),
            "Files Worked On: " + str(today["files"]),
            "",
            "Languages:",
        ]

        for lang, count in sorted(today["languages"].items(), key=lambda x: -x[1]):
            lines.append("  " + lang + ": " + str(count) + " events")

        lines.append("")
        lines.append("Projects:")
        for proj, count in sorted(today["projects"].items(), key=lambda x: -x[1]):
            lines.append("  " + proj + ": " + str(count) + " events")

        sublime.message_dialog("\n".join(lines))


class TimeTrackerTodaySummaryCommand(sublime_plugin.ApplicationCommand):
    """Show today's summary in status bar of active view."""

    def run(self):
        tracker = TimeTracker()
        summary = tracker.get_today_summary()

        window = sublime.active_window()
        if window:
            view = window.active_view()
            if view:
                msg = (
                    "TimeTracker: "
                    + str(summary["total_events"])
                    + " events, "
                    + str(summary["files"])
                    + " files"
                )
                view.set_status("time_tracker", msg)
                sublime.set_timeout(lambda: view.erase_status("time_tracker"), 10000)


class TimeTrackerThisWeekCommand(sublime_plugin.ApplicationCommand):
    """Show weekly summary."""

    def run(self):
        tracker = TimeTracker()
        weekly = tracker.get_weekly_summary()

        lines = [
            "TimeTracker - This Week",
            "",
            "Total Events: " + str(weekly["total_events"]),
            "",
            "Languages:",
        ]

        for lang, count in sorted(weekly["languages"].items(), key=lambda x: -x[1])[:5]:
            lines.append("  " + lang + ": " + str(count) + " events")

        lines.append("")
        lines.append("Projects:")
        for proj, count in sorted(weekly["projects"].items(), key=lambda x: -x[1])[:5]:
            lines.append("  " + proj + ": " + str(count) + " events")

        lines.append("")
        lines.append("Daily Activity:")
        for day, count in sorted(weekly["daily_counts"].items()):
            lines.append("  " + day + ": " + str(count) + " events")

        sublime.message_dialog("\n".join(lines))


class TimeTrackerExportDataCommand(sublime_plugin.ApplicationCommand):
    """Export time tracking data to CSV."""

    def run(self):
        import csv

        storage_path = get_storage_path()
        export_file = os.path.join(os.path.expanduser("~"), "time-tracking-export.csv")

        events = []

        # Walk through all year/month directories
        for year in os.listdir(storage_path):
            year_path = os.path.join(storage_path, year)
            if not os.path.isdir(year_path) or not year.isdigit():
                continue

            for month in os.listdir(year_path):
                month_path = os.path.join(year_path, month)
                if not os.path.isdir(month_path):
                    continue

                for day_file in os.listdir(month_path):
                    if not day_file.endswith(".jsonl"):
                        continue

                    day_path = os.path.join(month_path, day_file)
                    with open(day_path, "r", encoding="utf-8") as f:
                        for line in f:
                            try:
                                event = json.loads(line.strip())
                                events.append(event)
                            except json.JSONDecodeError:
                                pass

        # Write CSV
        with open(export_file, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(
                ["timestamp", "file_name", "file_path", "language", "project", "action"]
            )

            for event in sorted(events, key=lambda x: x["timestamp"]):
                writer.writerow(
                    [
                        event["timestamp"],
                        event["file_name"],
                        event["file_path"],
                        event["language"],
                        event["project"],
                        event["action"],
                    ]
                )

        sublime.status_message(
            "TimeTracker: Exported " + str(len(events)) + " events to " + export_file
        )


class TimeTrackerResetDataCommand(sublime_plugin.ApplicationCommand):
    """Reset all time tracking data (with confirmation)."""

    def run(self):
        def on_confirm(result):
            if result == sublime.DIALOG_YES:
                storage_path = get_storage_path()
                import shutil

                shutil.rmtree(storage_path, ignore_errors=True)
                os.makedirs(storage_path, exist_ok=True)
                sublime.status_message("TimeTracker: All data reset")

        sublime.yes_no_cancel_dialog(
            "Are you sure you want to delete all time tracking data?\n\nThis cannot be undone.",
            yes_title="Delete",
            no_title="Cancel",
            on_confirm=on_confirm,
        )


class TimeTrackerSettingsCommand(sublime_plugin.ApplicationCommand):
    """Open TimeTracker settings."""

    def run(self):
        sublime.run_command(
            "open_file",
            {"file": "${packages}/TimeTracker/settings/TimeTracker.sublime-settings"},
        )


def plugin_loaded():
    print("TimeTracker v1.0.0 loaded")
    # Ensure storage directory exists
    get_storage_path()


def plugin_unloaded():
    # Flush any remaining events
    tracker._flush_buffer()
    print("TimeTracker unloaded")
