"""Candidate recognition for the observed scan response format."""

import re


def matches_name(name: str | None) -> bool:
    return bool(name and re.fullmatch(r"B_P_[0-9A-Fa-f]{8}", name))
