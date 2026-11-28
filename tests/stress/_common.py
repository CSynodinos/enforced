"""
What the stress scripts share: the command line (``--rounds``, ``--seed``), decorating under a chosen
``COMPILE_AFTER``, the outcome of one call as data, and a report that exits non-zero on a failure.

The scripts set ``COMPILE_AFTER`` themselves, whatever ``ENFORCED_COMPILE_AFTER`` says: each one is about
a tier, or the boundary between the two.
"""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
import argparse
import asyncio
import inspect
import sys
import traceback
import warnings

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from enforced import InvalidDataError                               # noqa: E402
import enforced._environment as environment                         # noqa: E402

from enforced._colours import strip_colours                         # noqa: E402

#* Colours are not switched off here (under pytest that would reach every later test): the text is stripped.

#* Never reached: a wrapper made under it stays on the general path for good.
NEVER = 10 ** 9


@contextmanager
def compile_after(n: int) -> Iterator[None]:
    """Decorate under ``COMPILE_AFTER = n`` (a wrapper takes the value when it is made)."""
    before = environment.COMPILE_AFTER
    environment.COMPILE_AFTER = n
    try:
        yield
    finally:
        environment.COMPILE_AFTER = before


def is_compiled(fn: Any) -> bool:
    return "__enforced_source__" in vars(fn)


def outcome(call: Callable[[], Any]) -> tuple[Any, ...]:
    """
    What a call did, as data that compares with ``==``: the result (a coroutine awaited, a generator
    read out), or the error with its text, ``errors()`` and ``json()``; and the warnings it issued.
    """
    with warnings.catch_warnings(record = True) as caught:
        warnings.simplefilter("always")
        try:
            result = call()
            if inspect.iscoroutine(result):
                result = asyncio.run(result)
            elif inspect.isgenerator(result):
                result = list(result)
            done: tuple[Any, ...] = ("ok", type(result).__name__, repr(result))
        except InvalidDataError as error:
            done = ("error", type(error).__name__, strip_colours(str(error)), error.errors(), strip_colours(error.json()))
        except Exception as error:                                  # noqa: BLE001
            done = ("raised", type(error).__name__, strip_colours(str(error)))
    return done, [(w.category.__name__, str(w.message)) for w in caught]


class Report:
    """Counts checks and failures; ``finish`` prints a summary and exits 1 if anything failed."""

    def __init__(self, name: str) -> None:
        self.name, self.checks, self.failures, self.notes = name, 0, [], []

    def check(self, ok: bool, what: str, detail: str = "") -> bool:
        self.checks += 1
        if not ok:
            self.failures.append(f"{what}" + (f"\n        {detail}" if detail else ""))
        return ok

    def note(self, text: str) -> None:
        """An observation that is no failure: behaviour to confirm with the owner."""
        self.notes.append(text)

    def run(self, what: str, body: Callable[[], None]) -> None:
        """Run one group of checks; an exception in it is a failure, not a crash of the script."""
        try:
            body()
        except Exception:                                           # noqa: BLE001
            self.check(False, f"{what}: raised", traceback.format_exc().strip().replace("\n", "\n        "))

    def finish(self, exit: bool = True) -> bool:
        for text in self.notes:
            print(f"  NOTE  {text}")
        for text in self.failures[:20]:
            print(f"  FAIL  {text}")
        if len(self.failures) > 20:
            print(f"  ... and {len(self.failures) - 20} more failures")
        passed = not self.failures
        print(f"{self.name}: {self.checks - len(self.failures)} of {self.checks} checks passed"
              f"{'' if passed else ', ' + str(len(self.failures)) + ' failed'}")
        if exit and not passed:
            sys.exit(1)
        return passed


def arguments(description: str, rounds: int) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description = description)
    parser.add_argument("--rounds", type = int, default = rounds, help = f"how many rounds (default: {rounds})")
    parser.add_argument("--seed", type = int, default = 1, help = "which random cases (default: 1)")
    return parser.parse_args()
