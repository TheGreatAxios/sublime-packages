"""
TerminalQuick - Quick pop-up terminal panel for Sublime Text.
Project-aware shell support with command history.
"""

import sublime
import sublime_plugin
import os
import subprocess
import threading
import queue


class TerminalSession:
    """Manages a terminal session with subprocess."""

    def __init__(self, cwd, shell=None):
        self.cwd = cwd
        self.shell = shell or self._detect_shell()
        self.process = None
        self.output_queue = queue.Queue()
        self.history = []
        self.running = False

    def _detect_shell(self):
        """Detect the user's preferred shell."""
        # Check environment variables
        for env_var in ["SHELL", "COMSPEC"]:
            if env_var in os.environ:
                return os.environ[env_var]

        # Default shell detection by platform
        if os.name == "nt":
            return "cmd.exe"
        else:
            # Try common shells
            for shell in ["/bin/zsh", "/bin/bash", "/bin/fish"]:
                if os.path.exists(shell):
                    return shell
            return "/bin/sh"

    def start(self) -> bool:
        """Start the terminal session."""
        try:
            self.process = subprocess.Popen(
                [self.shell, "-i"],  # Interactive mode
                cwd=self.cwd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True,
            )
            self.running = True

            # Start output reader thread
            threading.Thread(target=self._read_output, daemon=True).start()
            return True
        except Exception as e:
            print("TerminalQuick: Failed to start shell: " + str(e))
            return False

    def _read_output(self):
        """Read output from the shell process."""
        if not self.process or not self.process.stdout:
            return

        try:
            for line in iter(self.process.stdout.readline, ""):
                if not line:
                    break
                self.output_queue.put(line.rstrip())
        except Exception:
            pass
        finally:
            self.running = False

    def send_command(self, command: str):
        """Send a command to the shell."""
        if self.process and self.process.stdin:
            self.process.stdin.write(command + "\n")
            self.process.stdin.flush()
            self.history.append(command)

    def get_output(self):
        """Get all pending output lines."""
        lines = []
        while not self.output_queue.empty():
            try:
                lines.append(self.output_queue.get_nowait())
            except queue.Empty:
                break
        return lines

    def terminate(self):
        """Terminate the session."""
        if self.process:
            self.process.terminate()
            self.running = False


class TerminalQuickManager:
    """Manages terminal sessions across windows."""

    _instance = None
    _sessions = {}

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def get_or_create_session(self, window):
        """Get or create a terminal session for a window."""
        window_id = window.id()

        if window_id in self._sessions:
            session = self._sessions[window_id]
            if session.running:
                return session

        # Create new session
        project_path = self._get_project_path(window)
        session = TerminalSession(project_path)

        if session.start():
            self._sessions[window_id] = session
            return session
        return None

    def _get_project_path(self, window: sublime.Window) -> str:
        """Get the project root path."""
        folders = window.folders()
        if folders:
            return folders[0]

        # Use first open file's directory
        view = window.active_view()
        if view and view.file_name():
            return os.path.dirname(view.file_name())

        return os.path.expanduser("~")

    def close_session(self, window_id: int):
        """Close a terminal session."""
        if window_id in self._sessions:
            self._sessions[window_id].terminate()
            del self._sessions[window_id]


# Global manager
terminal_manager = TerminalQuickManager()


class TerminalQuickTogglePanelCommand(sublime_plugin.WindowCommand):
    """Toggle the terminal panel."""

    PANEL_NAME = "terminal_quick"

    def run(self):
        # Check if panel is visible
        if self.is_panel_visible():
            self.window.run_command(
                "hide_panel", {"panel": "output." + self.PANEL_NAME}
            )
            return

        # Get or create session
        session = terminal_manager.get_or_create_session(self.window)
        if not session:
            sublime.status_message("TerminalQuick: Failed to start terminal")
            return

        # Create/show panel
        panel = self.window.create_output_panel(self.PANEL_NAME)
        panel.settings().set("line_numbers", False)
        panel.settings().set("gutter", False)
        panel.settings().set("word_wrap", True)
        panel.set_read_only(True)

        # Show initial message
        initial_msg = (
            "Terminal started: "
            + session.shell
            + "\nWorking directory: "
            + session.cwd
            + "\n\n"
        )
        panel.run_command("append", {"characters": initial_msg})

        self.window.run_command("show_panel", {"panel": "output." + self.PANEL_NAME})

        # Start output polling
        self._poll_output()

    def is_panel_visible(self) -> bool:
        """Check if the terminal panel is currently visible."""
        # Check if panel exists and is visible
        panel = self.window.find_output_panel(self.PANEL_NAME)
        return panel is not None

    def _poll_output(self, poll_count=0):
        """Poll for new output from the terminal (max 3000 polls = 5 minutes)."""
        session = terminal_manager._sessions.get(self.window.id())
        if not session or not session.running:
            return

        # Safety limit: stop polling after ~5 minutes of inactivity
        if poll_count > 3000:
            print("TerminalQuick: Polling timeout reached, stopping output poll")
            return

        panel = self.window.find_output_panel(self.PANEL_NAME)
        if not panel:
            return

        lines = session.get_output()
        if lines:
            panel.set_read_only(False)
            for line in lines:
                panel.run_command("append", {"characters": line + "\n"})
            panel.set_read_only(True)
            panel.show(panel.size())
            poll_count = 0  # Reset counter on activity

        # Schedule next poll
        sublime.set_timeout(lambda: self._poll_output(poll_count + 1), 100)


class TerminalQuickSendCommandCommand(sublime_plugin.TextCommand):
    """Send a command to the terminal."""

    def run(self, edit, command=None):
        window = self.view.window()
        if not window:
            return

        session = terminal_manager._sessions.get(window.id())
        if not session:
            sublime.status_message("TerminalQuick: No active terminal session")
            return

        if command:
            session.send_command(command)
            sublime.status_message("TerminalQuick: Sent command")
        else:
            # Show input panel
            def on_done(cmd):
                if cmd:
                    session.send_command(cmd)
                    sublime.status_message("TerminalQuick: Executed: " + cmd)

            window.show_input_panel("Command:", "", on_done, None, None)


class TerminalQuickRunLastCommandCommand(sublime_plugin.TextCommand):
    """Run the last command in the terminal."""

    def run(self, edit):
        window = self.view.window()
        if not window:
            return

        session = terminal_manager._sessions.get(window.id())
        if not session:
            sublime.status_message("TerminalQuick: No active terminal session")
            return

        if session.history:
            last_cmd = session.history[-1]
            session.send_command(last_cmd)
            sublime.status_message("TerminalQuick: Re-ran: " + last_cmd)
        else:
            sublime.status_message("TerminalQuick: No command history")


class TerminalQuickClearCommand(sublime_plugin.TextCommand):
    """Clear the terminal panel."""

    def run(self, edit):
        window = self.view.window()
        if not window:
            return

        panel = window.find_output_panel("terminal_quick")
        if panel:
            panel.set_read_only(False)
            panel.run_command("select_all")
            panel.run_command("right_delete")
            panel.set_read_only(True)
            sublime.status_message("TerminalQuick: Terminal cleared")


class TerminalQuickKillProcessCommand(sublime_plugin.TextCommand):
    """Send SIGINT to the current process."""

    def run(self, edit):
        window = self.view.window()
        if not window:
            return

        session = terminal_manager._sessions.get(window.id())
        if not session or not session.process:
            sublime.status_message("TerminalQuick: No active process")
            return

        try:
            import signal

            session.process.send_signal(signal.SIGINT)
            sublime.status_message("TerminalQuick: Sent interrupt signal")
        except Exception as e:
            sublime.status_message("TerminalQuick: Failed to send signal - " + str(e))


class TerminalQuickNewTabCommand(sublime_plugin.WindowCommand):
    """Create a new terminal session."""

    def run(self):
        # Close existing session for this window
        terminal_manager.close_session(self.window.id())

        # Create new session
        session = terminal_manager.get_or_create_session(self.window)
        if session:
            sublime.status_message(
                "TerminalQuick: New session started - " + session.shell
            )

            # Show the panel
            self.window.run_command("terminal_quick_toggle_panel")
        else:
            sublime.status_message("TerminalQuick: Failed to start new session")


class TerminalQuickRunInTerminalCommand(sublime_plugin.TextCommand):
    """Run selected text or current line in terminal."""

    def run(self, edit):
        window = self.view.window()
        if not window:
            return

        # Get selected text or current line
        selection = self.view.sel()
        if len(selection) == 1 and selection[0].empty():
            # No selection, get current line
            line = self.view.line(selection[0])
            command = self.view.substr(line).strip()
        else:
            # Get selected text
            command = self.view.substr(selection[0]).strip()

        if not command:
            sublime.status_message("TerminalQuick: No command to run")
            return

        # Ensure terminal is open
        session = terminal_manager.get_or_create_session(window)
        if not session:
            sublime.status_message("TerminalQuick: Failed to start terminal")
            return

        # Toggle panel if not visible
        if not window.find_output_panel("terminal_quick"):
            window.run_command("terminal_quick_toggle_panel")

        session.send_command(command)
        sublime.status_message("TerminalQuick: Running: " + command[:50] + "...")


def plugin_loaded():
    print("TerminalQuick v1.0.0 loaded")


def plugin_unloaded():
    # Clean up all sessions
    manager = TerminalQuickManager()
    for window_id in list(manager._sessions.keys()):
        manager.close_session(window_id)
    print("TerminalQuick unloaded")
