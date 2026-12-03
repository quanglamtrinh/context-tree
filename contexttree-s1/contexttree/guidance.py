"""Task guidance: the one versioned, model-agnostic text ContextTree may add to a prompt (provider-neutral, Qt-free).

It replaces the S2 discovery instruction. The same text reaches the agent whichever way it is delivered: as the final
part of a prompt prepared in ContextTree, or as context the hook adds next to a prompt typed in the terminal. It reads
correctly in both places, holds no template or placeholder, and names nothing of ContextTree. Its version is recorded
by ContextTree and never written into the text. A person allows it for a version; a changed text needs consent again.
"""
from __future__ import annotations

VERSION = "guidance-1"
TEXT = """Keep your response natural and directly focused on the request.

If the task is clear and manageable, answer or proceed normally.

If it is broad, or has parts that would benefit from separate work, propose a manageable plan before implementing the whole task. Under a heading that reads exactly "Proposed tasks:", give a short numbered list. Give each task a concise title and a brief description, and mention important dependencies when useful. Then recommend where to start, and ask how to proceed.

If a plan has already been agreed, or you are clearly asked to proceed, continue without unnecessary confirmation.

Use the same format for genuinely useful independent follow-up work. Do not invent requirements, and do not turn routine steps into separate tasks."""
# Every guidance text by version, so that a delivery can be recognized verbatim in persisted history.
TEXTS = {VERSION: TEXT}
# How the guidance follows a prepared prompt: as its own final part, after one blank line.
SEPARATOR = "\n\n"


def compose(prompt: str, include: bool) -> str:
    """The exact text a prepared prompt is copied as: the prompt, then, when included, the guidance as its final
    part. Deterministic; it never passes through a drafting job."""
    return prompt.rstrip() + SEPARATOR + TEXT if include else prompt


def found_in(text: str) -> str | None:
    """The version whose guidance text appears verbatim in ``text`` (a persisted user message), if any. An edited
    guidance is not the guidance: only the exact text counts as delivered."""
    normalized = text.replace("\r\n", "\n")
    return next((version for version, body in TEXTS.items() if body in normalized), None)
