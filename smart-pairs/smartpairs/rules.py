"""
Language-specific rules for SmartPairs.
"""


class LanguageRules:
    """Language-specific pairing rules."""

    RULES = {
        "python": {
            "triple_quotes": True,
            "enabled_pairs": ["()", "[]", "{}", '""', "''", '""""""', "'''"],
            "special_rules": {
                "f-strings": True,
                "docstrings": True,
            },
        },
        "javascript": {
            "template_literals": True,
            "enabled_pairs": ["()", "[]", "{}", '""', "''", "``"],
            "jsx_rules": True,
        },
        "typescript": {
            "template_literals": True,
            "enabled_pairs": ["()", "[]", "{}", '""', "''", "``"],
            "tsx_rules": True,
        },
        "json": {
            "strict_mode": True,
            "enabled_pairs": ["{}", "[]", '""'],
            "no_single_quotes": True,
        },
        "html": {
            "tag_completion": True,
            "enabled_pairs": ["<>", "()", "[]", "{}", '""', "''"],
            "self_closing_tags": [
                "img",
                "br",
                "hr",
                "input",
                "meta",
                "link",
                "area",
                "base",
                "col",
                "embed",
                "param",
                "source",
                "track",
                "wbr",
            ],
        },
        "xml": {
            "tag_completion": True,
            "enabled_pairs": ["<>", "()"],
        },
        "rust": {
            "lifetime_rules": True,
            "enabled_pairs": [
                "()",
                "[]",
                "{}",
                '""',
                "'",
            ],  # Single quote for lifetimes
            "raw_strings": True,
        },
        "go": {
            "raw_strings": True,
            "enabled_pairs": ["()", "[]", "{}", '""', "``"],
        },
        "shell": {
            "command_substitution": True,
            "enabled_pairs": ["()", "{}", '""', "''", "``", "$()"],
        },
        "markdown": {
            "code_blocks": True,
            "enabled_pairs": ["()", "[]", "{}", '""', "''", "``"],
        },
    }

    @classmethod
    def get_rules(cls, language):
        """Get rules for a specific language."""
        return cls.RULES.get(
            language.lower(),
            {
                "enabled_pairs": ["()", "[]", "{}", '""', "''", "``"],
            },
        )

    @classmethod
    def is_pair_enabled(cls, language, pair):
        """Check if a specific pair is enabled for a language."""
        rules = cls.get_rules(language)
        enabled = rules.get("enabled_pairs", ["()", "[]", "{}", '""', "''", "``"])
        return pair in enabled

    @classmethod
    def should_complete_tag(cls, language, tag_name):
        """Check if a tag should be auto-completed with closing tag."""
        if language.lower() not in ("html", "xml"):
            return False

        rules = cls.get_rules(language)
        self_closing = rules.get("self_closing_tags", [])
        return tag_name.lower() not in self_closing

    @staticmethod
    def detect_language(view) -> str:
        """Detect the language from the view."""
        scope = view.scope_name(0)

        lang_map = {
            "source.python": "python",
            "source.js": "javascript",
            "source.ts": "typescript",
            "source.jsx": "javascript",
            "source.tsx": "typescript",
            "source.rust": "rust",
            "source.go": "go",
            "text.html": "html",
            "text.xml": "xml",
            "source.json": "json",
            "source.shell": "shell",
            "source.yaml": "yaml",
            "text.markdown": "markdown",
        }

        for key, lang in lang_map.items():
            if key in scope:
                return lang

        # Try file extension
        file_name = view.file_name()
        if file_name:
            import os

            ext = os.path.splitext(file_name)[1].lower()
            ext_map = {
                ".py": "python",
                ".js": "javascript",
                ".ts": "typescript",
                ".jsx": "javascript",
                ".tsx": "typescript",
                ".rs": "rust",
                ".go": "go",
                ".html": "html",
                ".htm": "html",
                ".xml": "xml",
                ".json": "json",
                ".sh": "shell",
                ".bash": "shell",
                ".zsh": "shell",
                ".yaml": "yaml",
                ".yml": "yaml",
                ".md": "markdown",
            }
            return ext_map.get(ext, "default")

        return "default"
