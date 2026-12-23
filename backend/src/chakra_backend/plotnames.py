"""The working title of a new plot: a made-up name put together from word lists (spec `plot-v2-only-workflow`, decision 65).

The lists are plain files, one entry per line, in the data folder: `karma/kathasutra/names` (psychological terms, obsession terms, manipulation terms, book names, film names, filler words). Nothing here
names a machine. A name is made by mixing words from the lists with a filler word (`The Mirror of Hunger`); if a project already has it, or it is a book or a film, one word is swapped for another
psychological term, or a word is cut, until it is new. It is only the project's working title: the Core idea gives the proper one.
"""
from __future__ import annotations

import random
import re
from pathlib import Path

from . import studio

LISTS = ("psychological-terms", "obsession-terms", "manipulation-terms", "book-names", "film-names", "fillers")
PATTERNS = ("The {a} {b}", "{a} {f} {b}", "The {a} {f} {b}", "{a} {b}", "The {a}", "{a} and {b}")  # {f} is a filler word; a pattern without it is used as is
TRIES = 300


def names_dir(ctx) -> Path:
    return studio.studio_root(ctx).parent / "karma" / "kathasutra" / "names"


def _read(ctx, name: str) -> list[str]:
    f = names_dir(ctx) / f"{name}.txt"
    return [x.strip() for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.is_file() else []


def _title(words: list[str]) -> str:
    small = {"the", "of", "for", "in", "and", "without", "beyond", "behind", "under", "after", "before", "inside", "against"}
    return " ".join(w if (i and w.lower() in small) else w[:1].upper() + w[1:] for i, w in enumerate(words))[:80]


def _words_of(titles: list[str], skip: set[str]) -> list[str]:
    return sorted({w for t in titles for w in re.findall(r"[A-Za-z']{4,}", t) if w.lower() not in skip})


def working_title(ctx, taken: set[str], rng: random.Random | None = None) -> str:
    """A new made-up title that no project and no known book or film has. Empty when the lists are not there (the project then keeps the name it was given)."""
    rng = rng or random.Random()
    lists = {n: _read(ctx, n) for n in LISTS}
    psych = lists["psychological-terms"]
    if not psych:
        return ""
    fillers = [f.lower() for f in lists["fillers"]] or ["of"]
    skip = set(fillers)
    side = [*lists["obsession-terms"], *lists["manipulation-terms"]] or psych
    borrowed = _words_of([*lists["book-names"], *lists["film-names"]], skip)  # a word from a book or film title, now and then (one time in four)

    def other() -> str:
        return rng.choice(borrowed) if borrowed and rng.random() < 0.25 else rng.choice(side)
    used = {t.lower() for t in [*taken, *lists["book-names"], *lists["film-names"]]}

    def make() -> list[str]:
        pattern = rng.choice(PATTERNS)
        a, b, f = rng.choice(psych), other(), rng.choice(fillers)
        return pattern.format(a=a, b=b, f=f).split()

    words = make()
    for n in range(TRIES):
        title = _title(words)
        if title.lower() not in used:
            return title
        if n % 3 == 0 and len(words) > 2:  # cut a word down
            words.pop(rng.randrange(len(words)))
        elif len(words) > 1:  # swap one word for another psychological term (or an obsession or manipulation term)
            i = rng.randrange(len(words))
            if words[i].lower() not in skip:
                words[i] = rng.choice(psych) if n % 2 else other()
        else:
            words = make()
    return _title(make() + [rng.choice(psych)])
