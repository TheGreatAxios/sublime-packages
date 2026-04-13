"""
GitQuick - Fast git operations for Sublime Text.
Inline blame, quick commits, stash management, and more.
"""

import sublime
import sublime_plugin
import os
import subprocess
import threading


class GitRepo:
    """Helper class for git repository operations."""

    def __init__(self, path):
        self.path = path
        self.git_dir = self._find_git_dir(path)

    def _find_git_dir(self, start_path):
        """Find the .git directory walking up from start_path."""
        current = start_path
        while current and current != "/":
            git_dir = os.path.join(current, ".git")
            if os.path.isdir(git_dir):
                return current
            parent = os.path.dirname(current)
            if parent == current:
                break
            current = parent
        return None

    def is_valid(self):
        """Check if this is a valid git repository."""
        return self.git_dir is not None

    def run_git(self, args, callback=None):
        """Run a git command. If callback provided, runs async."""
        if not self.is_valid():
            return None

        cmd = ["git"] + args

        if callback:
            # Async execution
            def run():
                try:
                    proc = subprocess.Popen(
                        cmd,
                        cwd=self.git_dir,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        universal_newlines=True,
                    )
                    stdout, stderr = proc.communicate(timeout=30)
                    sublime.set_timeout(
                        lambda: callback(stdout, stderr, proc.returncode),
                        0,
                    )
                except Exception as e:
                    sublime.set_timeout(lambda: callback("", str(e), -1), 0)

            threading.Thread(target=run, daemon=True).start()
            return None
        else:
            # Sync execution
            try:
                proc = subprocess.Popen(
                    cmd,
                    cwd=self.git_dir,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                )
                stdout, stderr = proc.communicate(timeout=30)
                return (stdout, stderr, proc.returncode)
            except Exception as e:
                return ("", str(e), -1)

    def get_blame(self, file_path, line):
        """Get git blame info for a specific line."""
        rel_path = os.path.relpath(file_path, self.git_dir)
        result = self.run_git(
            ["blame", "-L", "{},{}".format(line, line), "--porcelain", rel_path]
        )

        if result and result[2] == 0:
            lines = result[0].strip().split("\n")
            if lines:
                # Parse porcelain format
                parts = lines[0].split()
                if len(parts) >= 2:
                    commit_hash = parts[0]
                    author = "Unknown"
                    date = "Unknown"

                    for line in lines[1:]:
                        if line.startswith("author "):
                            author = line[7:]
                        elif line.startswith("author-time "):
                            timestamp = int(line[12:])
                            from datetime import datetime

                            date = datetime.fromtimestamp(timestamp).strftime(
                                "%Y-%m-%d"
                            )

                    return {
                        "hash": commit_hash[:7],
                        "author": author,
                        "date": date,
                    }
        return None

    def get_branches(self):
        """Get list of branches."""
        result = self.run_git(["branch", "-vv"])
        branches = []

        if result and result[2] == 0:
            for line in result[0].strip().split("\n"):
                if not line:
                    continue

                current = line.startswith("*")
                name = line[2:].split()[0] if " " in line[2:] else line[2:]
                branches.append(
                    {
                        "name": name,
                        "current": current,
                    }
                )

        return branches

    def get_stash_list(self):
        """Get list of stashes."""
        result = self.run_git(["stash", "list"])
        stashes = []

        if result and result[2] == 0:
            for i, line in enumerate(result[0].strip().split("\n")):
                if line:
                    parts = line.split(": ", 1)
                    if len(parts) >= 2:
                        stashes.append(
                            {
                                "index": str(i),
                                "name": parts[0],
                                "message": parts[1],
                            }
                        )

        return stashes

    def get_status(self):
        """Get repository status."""
        result = self.run_git(["status", "--porcelain"])
        status = {"staged": [], "unstaged": [], "untracked": []}

        if result and result[2] == 0:
            for line in result[0].strip().split("\n"):
                if len(line) >= 2:
                    staged = line[0]
                    unstaged = line[1]
                    file_path = line[3:]

                    if staged != " " and staged != "?":
                        status["staged"].append(file_path)
                    if unstaged != " ":
                        status["unstaged"].append(file_path)
                    if staged == "?":
                        status["untracked"].append(file_path)

        return status


def get_repo_for_view(view: sublime.View):
    """Get git repository for a view."""
    file_path = view.file_name()
    if not file_path:
        return None

    repo = GitRepo(os.path.dirname(file_path))
    return repo if repo.is_valid() else None


# =============================================================================
# Blame
# =============================================================================


class GitQuickToggleBlameCommand(sublime_plugin.TextCommand):
    """Toggle inline blame annotations."""

    BLAME_KEY = "gitquick-blame"

    def run(self, edit):
        # Check if blame is currently showing
        existing = self.view.get_regions(self.BLAME_KEY)

        if existing:
            # Clear existing blame
            self.view.erase_regions(self.BLAME_KEY)
            self.view.erase_phantoms(self.BLAME_KEY)
            sublime.status_message("GitQuick: Blame hidden")
            return

        # Show blame
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        file_path = self.view.file_name()
        if not file_path:
            return

        phantoms = []

        # Get blame for visible lines
        visible_region = self.view.visible_region()
        start_line = self.view.rowcol(visible_region.begin())[0] + 1
        end_line = self.view.rowcol(visible_region.end())[0] + 1

        for line_num in range(
            start_line, min(end_line + 1, start_line + 50)
        ):  # Limit to 50 lines
            blame = repo.get_blame(file_path, line_num)
            if blame:
                point = self.view.text_point(line_num - 1, 0)
                phantom = sublime.Phantom(
                    sublime.Region(point, point),
                    '<span style="color: #888; margin-left: 20px;">'
                    + blame["author"]
                    + " \u2022 "
                    + blame["date"]
                    + "</span>",
                    sublime.LAYOUT_INLINE,
                )
                phantoms.append(phantom)

        if phantoms:
            phantom_set = sublime.PhantomSet(self.view, self.BLAME_KEY)
            phantom_set.update(phantoms)
            sublime.status_message(
                "GitQuick: Blame shown for " + str(len(phantoms)) + " lines"
            )
        else:
            sublime.status_message("GitQuick: No blame info available")


# =============================================================================
# Quick Commit
# =============================================================================


class GitQuickQuickCommitCommand(sublime_plugin.TextCommand):
    """Quick commit with message input."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        def on_done(message):
            if not message:
                return

            def callback(stdout, stderr, returncode):
                if returncode == 0:
                    sublime.status_message("GitQuick: Committed - " + message[:50])
                else:
                    sublime.status_message("GitQuick: Commit failed - " + stderr[:100])

            # Stage all changes and commit
            repo.run_git(["add", "-A"], lambda s, e, r: None)
            repo.run_git(["commit", "-m", message], callback)

        self.view.window().show_input_panel("Commit message:", "", on_done, None, None)


class GitQuickAmendLastCommitCommand(sublime_plugin.TextCommand):
    """Quick amend last commit."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        def on_confirm(result):
            if result == sublime.DIALOG_YES:

                def callback(stdout, stderr, returncode):
                    if returncode == 0:
                        sublime.status_message("GitQuick: Last commit amended")
                    else:
                        sublime.status_message(
                            "GitQuick: Amend failed - " + stderr[:100]
                        )

                repo.run_git(["commit", "--amend", "--no-edit"], callback)

        sublime.yes_no_cancel_dialog(
            "Amend the last commit with current staged changes?",
            yes_title="Amend",
            no_title="Cancel",
            on_confirm=on_confirm,
        )


# =============================================================================
# Stash Management
# =============================================================================


class GitQuickStashListCommand(sublime_plugin.TextCommand):
    """Interactive stash manager."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        stashes = repo.get_stash_list()

        if not stashes:
            sublime.status_message("GitQuick: No stashes found")
            return

        items = [s["name"] + ": " + s["message"] for s in stashes]

        def on_select(index):
            if index < 0:
                return

            actions = ["Apply", "Pop", "Drop", "Show"]

            def on_action(action_index):
                if action_index < 0:
                    return

                action = actions[action_index].lower()
                stash_ref = "stash@{{" + str(index) + "}}"

                def callback(stdout, stderr, returncode):
                    if returncode == 0:
                        sublime.status_message("GitQuick: Stash " + action + "ed")
                    else:
                        sublime.status_message("GitQuick: Failed - " + stderr[:100])

                if action == "apply":
                    repo.run_git(["stash", "apply", stash_ref], callback)
                elif action == "pop":
                    repo.run_git(["stash", "pop", stash_ref], callback)
                elif action == "drop":
                    repo.run_git(["stash", "drop", stash_ref], callback)
                elif action == "show":
                    result = repo.run_git(["stash", "show", "-p", stash_ref])
                    if result:
                        # Show in new view
                        new_view = self.view.window().new_file()
                        new_view.set_name("Stash " + stash_ref)
                        new_view.run_command("append", {"characters": result[0]})
                        new_view.set_read_only(True)

            self.view.window().show_quick_panel(actions, on_action)

        self.view.window().show_quick_panel(items, on_select)


class GitQuickStashPopCommand(sublime_plugin.TextCommand):
    """Pop the latest stash."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        def callback(stdout, stderr, returncode):
            if returncode == 0:
                sublime.status_message("GitQuick: Stash popped")
            else:
                sublime.status_message("GitQuick: Failed - " + stderr[:100])

        repo.run_git(["stash", "pop"], callback)


# =============================================================================
# Branch Operations
# =============================================================================


class GitQuickBranchSwitchCommand(sublime_plugin.TextCommand):
    """Quick branch switcher."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        branches = repo.get_branches()
        items = [("* " if b["current"] else "  ") + b["name"] for b in branches]

        def on_select(index):
            if index < 0:
                return

            branch = branches[index]
            if branch["current"]:
                sublime.status_message("GitQuick: Already on this branch")
                return

            def callback(stdout, stderr, returncode):
                if returncode == 0:
                    sublime.status_message("GitQuick: Switched to " + branch["name"])
                else:
                    sublime.status_message("GitQuick: Failed - " + stderr[:100])

            repo.run_git(["checkout", branch["name"]], callback)

        self.view.window().show_quick_panel(items, on_select)


class GitQuickBranchCreateCommand(sublime_plugin.TextCommand):
    """Create and switch to a new branch."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        def on_done(branch_name):
            if not branch_name:
                return

            def callback(stdout, stderr, returncode):
                if returncode == 0:
                    sublime.status_message(
                        "GitQuick: Created and switched to " + branch_name
                    )
                else:
                    sublime.status_message("GitQuick: Failed - " + stderr[:100])

            repo.run_git(["checkout", "-b", branch_name], callback)

        self.view.window().show_input_panel("New branch name:", "", on_done, None, None)


# =============================================================================
# Quick Actions
# =============================================================================


class GitQuickUnstageAllCommand(sublime_plugin.TextCommand):
    """Unstage all changes."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        def callback(stdout, stderr, returncode):
            if returncode == 0:
                sublime.status_message("GitQuick: All changes unstaged")
            else:
                sublime.status_message("GitQuick: Failed - " + stderr[:100])

        repo.run_git(["reset", "HEAD"], callback)


class GitQuickDiscardChangesCommand(sublime_plugin.TextCommand):
    """Discard all changes with confirmation."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        def on_confirm(result):
            if result == sublime.DIALOG_YES:

                def callback(stdout, stderr, returncode):
                    if returncode == 0:
                        sublime.status_message("GitQuick: Changes discarded")
                    else:
                        sublime.status_message("GitQuick: Failed - " + stderr[:100])

                repo.run_git(["checkout", "--", "."], callback)

        sublime.yes_no_cancel_dialog(
            "Discard all uncommitted changes?\n\nThis cannot be undone.",
            yes_title="Discard",
            no_title="Cancel",
            on_confirm=on_confirm,
        )


class GitQuickViewLogCommand(sublime_plugin.TextCommand):
    """View commit history in a panel."""

    def run(self, edit):
        repo = get_repo_for_view(self.view)
        if not repo:
            sublime.status_message("GitQuick: No git repository found")
            return

        result = repo.run_git(["log", "--oneline", "--graph", "--decorate", "-20"])

        if result and result[2] == 0:
            # Create output panel
            window = self.view.window()
            panel = window.create_output_panel("gitquick_log")
            panel.set_read_only(False)
            panel.run_command("select_all")
            panel.run_command("right_delete")
            panel.run_command("append", {"characters": result[0]})
            panel.set_read_only(True)
            window.run_command("show_panel", {"panel": "output.gitquick_log"})
        else:
            sublime.status_message("GitQuick: Could not get log")


def plugin_loaded():
    print("GitQuick v1.0.0 loaded")


def plugin_unloaded():
    print("GitQuick unloaded")
