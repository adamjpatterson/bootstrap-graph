"""Default human-input policy for direct, non-interactive Host execution.

The control panel supplies its own callback for browser and HTTP clients.
"""


def ask_human(question, timeout=0):
    """Return immediately without reading or writing terminal streams."""
    return {"status": "unavailable", "answer": None}
