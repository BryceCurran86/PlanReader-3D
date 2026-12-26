"""Work out something about a list of drawn paths once, however many steps ask for it.

Only for functions that read the list and nothing else that can change. The list is recognised as the same object and is
held while its answers are, so another list can never be taken for it. Callers get their own copy of the outer list.
"""
from __future__ import annotations

import threading
from collections import OrderedDict
from collections.abc import Callable
from functools import wraps
from typing import Any

LISTS_HELD, SHORTEST = 3, 200


def once_per_drawing(work: Callable[..., list[Any]]) -> Callable[..., list[Any]]:
    held: OrderedDict[int, tuple[Any, int, dict[Any, list[Any]]]] = OrderedDict()
    lock = threading.Lock()

    @wraps(work)
    def ask(drawings: Any, *args: Any, **kwargs: Any) -> list[Any]:
        if not isinstance(drawings, (list, tuple)) or len(drawings) < SHORTEST:
            return work(drawings, *args, **kwargs)
        key = (tuple(frozenset(a) if isinstance(a, set) else a for a in args), tuple(sorted(kwargs.items())))
        with lock:
            entry = held.get(id(drawings))
            if entry is None or entry[0] is not drawings or entry[1] != len(drawings):
                entry = held[id(drawings)] = (drawings, len(drawings), {})
            held.move_to_end(id(drawings))
            while len(held) > LISTS_HELD:
                held.popitem(last=False)
        if key not in entry[2]:
            entry[2][key] = list(work(drawings, *args, **kwargs))
        return list(entry[2][key])

    return ask
