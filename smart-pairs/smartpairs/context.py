"""
Context detection for smart pairing decisions.
"""

import sublime


class ContextDetector:
    """Detects context for smart pairing decisions."""

    @staticmethod
    def get_context(view: sublime.View, point: int) -> dict:
        """
        Get the context at a given point in the view.

        Returns a dict with:
        - in_string: bool
        - in_comment: bool
        - in_regex: bool
        - scope: str
        - prev_char: str
        - next_char: str
        """
        scope = view.scope_name(point)
        prev_char = view.substr(point - 1) if point > 0 else ""
        next_char = view.substr(point) if point < view.size() else ""

        return {
            "in_string": ContextDetector._is_in_string(scope),
            "in_comment": ContextDetector._is_in_comment(scope),
            "in_regex": ContextDetector._is_in_regex(scope),
            "scope": scope,
            "prev_char": prev_char,
            "next_char": next_char,
        }

    @staticmethod
    def _is_in_string(scope: str) -> bool:
        """Check if the cursor is inside a string."""
        return "string.quoted" in scope or "string" in scope

    @staticmethod
    def _is_in_comment(scope: str) -> bool:
        """Check if the cursor is inside a comment."""
        return "comment" in scope

    @staticmethod
    def _is_in_regex(scope: str) -> bool:
        """Check if the cursor is inside a regex."""
        return "string.regexp" in scope

    @staticmethod
    def is_word_char(char: str) -> bool:
        """Check if a character is a word character."""
        return char.isalnum() or char == "_"

    @staticmethod
    def should_auto_pair(view: sublime.View, point: int, char: str) -> bool:
        """
        Determine if we should auto-pair a character at the given point.
        """
        context = ContextDetector.get_context(view, point)

        # Don't auto-pair inside comments (except for some cases)
        if context["in_comment"]:
            return False

        # In strings, only auto-pair the quote that started the string
        if context["in_string"]:
            if char in ('"', "'", "`"):
                # Check if we're at the end of the string
                # Simple heuristic: if next char is the same quote, skip it
                if context["next_char"] == char:
                    return False  # Will skip instead
                # If prev char is not escape and we're in a string context,
                # we might be closing the string
                return True
            return False

        # Don't auto-pair before word characters
        if ContextDetector.is_word_char(context["next_char"]):
            return False

        return True

    @staticmethod
    def should_skip_closing(view: sublime.View, point: int, char: str) -> bool:
        """
        Determine if we should skip typing a closing character.
        """
        context = ContextDetector.get_context(view, point)

        # Check if the next character matches what we're typing
        if context["next_char"] == char:
            return True

        return False
