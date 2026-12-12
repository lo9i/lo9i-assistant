"""A reply that still asks the user to come back later to check something ("write to me in an hour and I'll
check", "escribime en unos 20 minutos"), which the assistant should never do: it schedules a check instead
(core/conversation/checks.py). `found` finds the sentence and how long it asks to wait, `without` takes the sentence
out of the reply. A sentence counts when it asks the user to get in touch and names a wait in minutes or hours."""

import re
from dataclasses import dataclass

_NUMBERS = {
    "a": 1, "an": 1, "one": 1, "un": 1, "una": 1, "uno": 1, "two": 2, "dos": 2, "three": 3, "tres": 3,
    "four": 4, "cuatro": 4, "five": 5, "cinco": 5, "six": 6, "seis": 6, "ten": 10, "diez": 10,
    "fifteen": 15, "quince": 15, "twenty": 20, "veinte": 20, "thirty": 30, "treinta": 30,
}  # fmt: skip
_NUMBER = r"\d+(?:[.,]\d+)?|" + "|".join(_NUMBERS)
_HEDGE = r"(?:about|around|roughly|approximately|another|~|unos|unas|aproximadamente|alrededor\s+de|otros|otras)"
_UNIT = r"(?P<unit>min(?:ute)?s?|minutos?|h(?:ours?|rs?)?|horas?)"
_WAIT = re.compile(
    rf"\b(?:in|after|en|dentro\s+de|después\s+de|despues\s+de)\s+(?:{_HEDGE}\s+)?"
    rf"(?:(?P<half>half\s+an\s+hour|media\s+hora)|(?P<number>{_NUMBER})\s*{_UNIT}\b)",
    re.IGNORECASE,
)
_ASKS = re.compile(
    r"\b(?:write|message|text|ping|ask|tell|let\s+me\s+know|get\s+back|check\s+back|come\s+back|reach\s+out|"
    r"talk\s+to\s+me|send\s+me|escrib[ií](?:me|r)|escr[ií]beme|av[ií]s(?:ame|a)|volv[eé]|vuelve|volv[eé]s|"
    r"preguntame|pregúntame|pregunt[aá]|consult(?:ame|a)|habl[aá]me|mand[aá]me|decime|dime)\b",
    re.IGNORECASE,
)
# A sentence ends at . ! or ? before a space, or at a line's end; "1.5 hours" stays whole.
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class ComeBack:
    sentence: str
    minutes: int


def found(text: str) -> ComeBack | None:
    for sentence in _SENTENCE_END.split(text):
        wait = _WAIT.search(sentence)
        if wait and _ASKS.search(sentence):
            return ComeBack(sentence.strip(), _minutes(wait))
    return None


def without(text: str, sentence: str) -> str:
    """`text` without `sentence`, with the blank space it leaves tidied."""
    left = text.replace(sentence, "", 1)
    left = re.sub(r"[ \t]{2,}", " ", left)
    return re.sub(r"\n{3,}", "\n\n", left).strip()


def _minutes(wait: re.Match[str]) -> int:
    if wait.group("half"):
        return 30
    number = wait.group("number").lower()
    amount = _NUMBERS.get(number) or float(number.replace(",", "."))
    hours = wait.group("unit").lower().startswith("h")
    return max(1, round(amount * 60 if hours else amount))
