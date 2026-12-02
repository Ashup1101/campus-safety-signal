"""Live comment rules (v24): what a student nearby may post under a live official alert.

The notes filter does the heavy lifting (no names, no descriptions of people, no contact details,
no links or money). On top of it: while the alert is live, nothing may say the area is safe or
the danger is over, because only IU says that (its all-clear). Alarming words are held for a
moderator. The text is checked, never rewritten: it shows exactly as typed or not at all.
"""

import re
import unicodedata
from dataclasses import dataclass, replace
from typing import Literal

from campus_safety.notes.config import NotesConfig
from campus_safety.notes.filter import Names, check

State = Literal["visible", "held", "refused"]

# Claims that only IU's all-clear may make, refused while the alert is live.
_OVER = re.compile(
    r"\b(all[\s-]*clear|(?:it'?s|is|now|area|campus|everything)\s+(?:safe|fine|clear|ok(?:ay)?)"
    r"|safe\s+(?:now|again)|(?:it'?s|is|threat|danger|lockdown)\s+(?:over|done|lifted)"
    r"|no\s+(?:more\s+)?(?:threat|danger))\b",
    re.IGNORECASE,
)
REASONS = {
    "hidden characters": "Please remove the hidden characters.",
    "email": "Please leave out email addresses.",
    "link": "Please leave out links.",
    "phone number": "Please leave out phone numbers.",
    "money": "Please leave out money requests.",
    "description of a person": "Please don't describe people.",
    "name": "Please leave out names.",
}
ONLY_IU = "Only IU can say it is safe or over. Please wait for IU's all-clear."


@dataclass(frozen=True)
class CommentVerdict:
    state: State
    reason: str | None = None  # plain words for the poster


def check_comment(text: str, live: bool, cfg: NotesConfig, names: Names) -> CommentVerdict:
    clean = unicodedata.normalize("NFKC", text).strip()
    if not clean:
        return CommentVerdict("refused", "Write a few words first.")
    limit = cfg.comments.text_limit
    if len(clean) > limit:
        return CommentVerdict("refused", f"Keep it under {limit} characters.")
    if live:
        lowered = clean.lower()
        tags = (tag.lower() for tag in cfg.after_all_clear_tags)
        if _OVER.search(clean) or any(tag in lowered for tag in tags):
            return CommentVerdict("refused", ONLY_IU)
    verdict = check(text, replace(cfg, text_limit=limit), names)
    if verdict.outcome == "blocked":
        return CommentVerdict("refused", REASONS.get(verdict.reason or "", "Please rephrase it."))
    if verdict.outcome == "held":
        return CommentVerdict("held", "Held for review")
    return CommentVerdict("visible")
