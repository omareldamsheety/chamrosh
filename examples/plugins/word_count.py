"""Example plugin: copy this file to ~/.chamrosh/plugins/ and it is loaded.

A plugin is one dict and one function. Nothing else is required.
"""

TOOL = {
    "name": "word_count",
    "description": "Count the words in a piece of text.",
    "parameters": {
        "type": "object",
        "properties": {
            "text": {"type": "string", "description": "The text to count."},
        },
        "required": ["text"],
    },
}


def run(text):
    words = text.split()
    return f"{len(words)} words, {len(text)} characters"
