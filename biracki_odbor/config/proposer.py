"""Who proposes members of the extended board, in the law's own words.

Presidential elections are direct: a party, coalition or group of
citizens is a «предлагач кандидата» proposing one candidate (Закон о
избору председника Републике, чл. 12). Every other level has electoral
lists, so the proposer is a «подносилац изборне листе». When both kinds
of election are held together, чл. 31 names both: «предлагач
проглашеног кандидата, односно подносилац проглашене изборне листе».

Pure functions over election-type keys (declension.TYPE_KEYS); the
decision generators and the reasoning placeholders use them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

PRESIDENTIAL = "presidential"
LIST_LEVELS = frozenset({"parliamentary", "provincial", "local"})
MP_SUFFIX = " кандидата за народне посланике"


@dataclass(frozen=True)
class ProposerTerms:
    nominative: str        # Против овог решења {nominative} … може поднети приговор
    genitive: str          # на предлог {genitive}
    genitive_plural: str   # на основу предлога {genitive_plural}


_CANDIDATE = ProposerTerms(
    "предлагач проглашеног кандидата",
    "предлагача проглашеног кандидата",
    "предлагача проглашених кандидата",
)
_LIST = ProposerTerms(
    "подносилац проглашене изборне листе",
    "подносиоца проглашене изборне листе",
    "подносилаца проглашених изборних листа",
)


def _kinds(types: Iterable[str]) -> tuple[bool, bool]:
    ts = set(types)
    return PRESIDENTIAL in ts, bool(ts & LIST_LEVELS)


def terms_for(types: Iterable[str], list_suffix: str = "") -> ProposerTerms:
    """Wording for an election with these types. No types at all keeps
    the list wording the app has always used. `list_suffix` (e.g.
    MP_SUFFIX) follows the list part only: «…изборне листе кандидата за
    народне посланике», never «…кандидата кандидата».
    """
    candidate, lists = _kinds(types)
    lst = ProposerTerms(*(f + list_suffix for f in (
        _LIST.nominative, _LIST.genitive, _LIST.genitive_plural)))
    if candidate and lists:
        return ProposerTerms(
            f"{_CANDIDATE.nominative}, односно {lst.nominative}",
            f"{_CANDIDATE.genitive}, односно {lst.genitive}",
            f"{_CANDIDATE.genitive_plural}, односно {lst.genitive_plural}",
        )
    return _CANDIDATE if candidate else lst


def placeholders(types: Iterable[str]) -> dict[str, str]:
    """Codes for the user-editable reasoning texts (образложење)."""
    types = list(types)
    plain, mp = terms_for(types), terms_for(types, MP_SUFFIX)
    return {
        "predlagac": plain.nominative,
        "predlagaca": plain.genitive,
        "predlagaca_mn": plain.genitive_plural,
        "predlagac_np": mp.nominative,
        "predlagaca_mn_np": mp.genitive_plural,
    }


def entity_genitive(levels: Iterable[str]) -> str:
    """«на предлог …» for one proposer, from the levels it takes part in
    (its own plus linked entities): «предлагача кандидата»,
    «подносиоца Изборне листе» (capitalised as the
    decisions always printed it), or both for a party in both elections."""
    candidate, lists = _kinds(levels)
    if candidate and lists:
        return "предлагача кандидата и подносиоца Изборне листе"
    return "предлагача кандидата" if candidate else "подносиоца Изборне листе"


def has_presidential(types: Iterable[str]) -> bool:
    return PRESIDENTIAL in set(types)


def is_concurrent(types: Iterable[str]) -> bool:
    """Presidential and parliamentary on the same day (ЗИПР глава V)."""
    ts = set(types)
    return PRESIDENTIAL in ts and "parliamentary" in ts
