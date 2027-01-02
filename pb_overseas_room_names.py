"""Room names used in America, Canada, the United Kingdom and New Zealand, in the words the plan reading knows.

The reading sorts rooms by Australian names: a robe is a cupboard, a laundry is a wet area. ``known_name`` gives that name for a label read on
a plan from elsewhere, and ``on_the_plan`` gives the customer their own word back.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Optional

_NORTH_AMERICA = (
    (r"(?:WALK[ -]?IN|W\.?I\.?)\s*(?:CLOSET|CLO?S?\.?|C\.?)", "WIR"), (r"(?:COAT|BROOM|HALL)\s+CLOSET", "CUPBOARD"), (r"LINEN\s+(?:CLOSET|CLO\.?)", "LINEN"),
    (r"CLOSETS?|CLOS?\.", "ROBE"), (r"(?:GREAT|KEEPING|HEARTH|FAMILY|LIVING)\s*(?:ROOM|RM\.?)", "LIVING"), (r"BONUS\s*(?:ROOM|RM\.?)|REC(?:REATION)?\.?\s*(?:ROOM|RM\.?)|(?:GAMES?|PLAY)\s*ROOM", "RUMPUS"),
    (r"(?:BREAKFAST|MORNING)(?:\s+(?:NOOK|ROOM|AREA))?|NOOK|DINETTE|EAT[ -]IN", "MEALS"), (r"DEN|LIBRARY", "STUDY"), (r"(?:HALF|1/2|POWDER)\s*(?:BATH|ROOM|RM\.?)|WASHROOM", "POWDER"),
    (r"UTILITY(?:\s*(?:ROOM|RM\.?))?", "LAUNDRY"), (r"(?:MASTER|PRIMARY|OWNER'?S)\s*(?:BATH(?:ROOM)?|BA\.?)", "ENSUITE"),
    (r"(?:PRIMARY|OWNER'?S|MASTER)\s*(?:SUITE|BED(?:ROOM)?|BR\.?)", "MASTER BEDROOM"), (r"(?:MECH(?:ANICAL)?|FURNACE)\.?(?:\s*(?:ROOM|RM\.?))?", "STORAGE"),
    (r"(?:SCREENED|COVERED|FRONT|REAR|BACK|SIDE)\s+PORCH", "PORCH"), (r"(?:COVERED\s+)?VERANDA", "VERANDAH"), (r"OPEN\s+TO\s+BELOW", "VOID"),
    (r"BRIDGE|CATWALK", "HALL"), (r"HIS|HERS", "WIR"), (r"ELEV\.|ELEVATOR", "LIFT"), (r"LOFT", "RETREAT"), (r"LANAI", "ALFRESCO"), (r"STOOP", "PORCH"), (r"MUD\s*(?:ROOM|RM\.?)", "MUD ROOM"),
)
_EVERYWHERE = ((r"EN[ -]SUITE(?:\s*(?:BATH|SHOWER)?\s*ROOM)?", "ENSUITE"), (r"HALLWAY", "HALL"), (r"CUP'?B?'?D", "CUPBOARD"), (r"SCULLERY", "PANTRY"))
_UNITED_KINGDOM = (
    (r"BATHROM", "BATHROOM"),
    (r"(?:AIRING|STORE|BOILER)\s+CUPBOARD|A/?C\s+CUPBOARD", "CUPBOARD"), (r"(?:BUILT[ -]IN\s+)?WARDROBES?", "ROBE"), (r"DRESSING(?:\s*(?:ROOM|AREA))?", "WIR"),
    (r"UTILITY(?:\s*ROOM)?", "LAUNDRY"), (r"(?:DOWNSTAIRS\s+)?CLOAK(?:S|ROOM)?|CLKS?", "POWDER"), (r"SNUG", "SITTING"), (r"RECEPTION(?:\s*ROOM)?|DRAWING\s*ROOM", "LIVING"),
    (r"CONSERVATORY|ORANGERY|GARDEN\s+ROOM", "SUN ROOM"), (r"LANDING", "HALL"), (r"BREAKFAST(?:\s+(?:ROOM|AREA))?", "MEALS"), (r"LARDER", "PANTRY"), (r"PLAY\s*ROOM|GAMES\s*ROOM", "RUMPUS"), (r"SHOWER\s*ROOM", "BATHROOM"),
    (r"BOX\s*ROOM", "STORE"), (r"(?:KITCHEN|KIT)\s*/\s*DINER", "KITCHEN / DINING"), (r"(?:LIVING|LOUNGE)\s*/\s*DINER", "LIVING / DINING"),
)
_NEW_ZEALAND = (
    (r"PLAY\s*ROOM", "RUMPUS"),
    (r"BED", "BEDROOM"), (r"EN-?S", "ENSUITE"), (r"W/?D|W'?ROBE|WARDROBES?", "ROBE"), (r"SEP(?:ARATE)?\.?\s*(?:WC|TOILET)", "WC"), (r"DRESSING(?:\s*ROOM)?", "WIR"),
)
_BY_COUNTRY = {"US": _NORTH_AMERICA, "CA": ((r"WASHROOM", "BATHROOM"), *_NORTH_AMERICA), "GB": _UNITED_KINGDOM, "NZ": _NEW_ZEALAND}
_COMPILED = {c: tuple((re.compile(rf"{was}", re.IGNORECASE), now) for was, now in rows + _EVERYWHERE) for c, rows in _BY_COUNTRY.items()}
_NEW_OR_EXISTING_RE = re.compile(r"^\((?:N|E|R|NEW|EX(?:IST(?:ING)?)?\.?)\)\s*", re.IGNORECASE)          # how a renovation marks what is new, existing or remodelled
_NUMBER_AFTER_RE = re.compile(r"\s*#?\s*(\d{1,2})$")


def known_name(label: str, country: Optional[str]) -> Optional[str]:
    """The name the reading knows for a room label that is nothing but an overseas room name, or None. "UTILITY TRENCH" is not a room."""
    said = " ".join(label.split()).strip(" .:") + ("." if label.rstrip().endswith(".") else "")
    said = _NEW_OR_EXISTING_RE.sub("", said)
    said = said[1:-1].strip() if said.startswith("(") and said.endswith(")") else said                     # (OPEN TO BELOW)
    numbered = _NUMBER_AFTER_RE.search(said)
    plain = said[:numbered.start()] if numbered else said
    for was, now in _COMPILED.get(country or "", ()):
        if was.fullmatch(plain) or was.fullmatch(plain.rstrip(".")):
            return now + (f" {int(numbered.group(1))}" if numbered else "") if now != plain.upper() else None
    return None


def kind_of_room(label: str) -> str:
    said = _NEW_OR_EXISTING_RE.sub("", " ".join(label.split())).upper().strip(" .:")
    return _NUMBER_AFTER_RE.sub("", said)


def meaning_one_thing(said_for: Iterable[tuple[str, str]], printed: Iterable[str]) -> set[str]:
    """The kinds of room that can be given the plan's own word back. Where a set prints HALL and LANDING, both are read as a hall: calling
    every hall a landing would be wrong, so neither is renamed. ``said_for`` is (the reading's name, the plan's), ``printed`` every label."""
    words: dict[str, set[str]] = {}
    for known, said in said_for:
        words.setdefault(kind_of_room(known), set()).add(kind_of_room(said))
    as_printed = {kind_of_room(label) for label in printed}
    return {kind for kind, said in words.items() if len(said) == 1 and kind not in as_printed}


def on_the_plan(text: str, names: Mapping[str, str]) -> str:
    """``text`` with each room called what its plan calls it. ``names`` is the reading's name to the plan's."""
    for known in sorted(names, key=len, reverse=True):
        text = re.sub(rf"(?<![A-Z]){re.escape(known)}(?![A-Z])", lambda _m, k=known: names[k], text)
    return text


__all__ = ["kind_of_room", "known_name", "meaning_one_thing", "on_the_plan"]
