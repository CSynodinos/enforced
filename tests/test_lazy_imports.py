"""
Lazy imports on Python 3.15 (PEP 810, ``__lazy_modules__``; 0.4.0, PLAN_0.4.0.md section 4). What only a path
needs is loaded on that path: ``json`` and ``pickle`` (an error's ``json()`` and pickling), ``to_json``'s module with
the data types, and ``ipaddress`` / ``urllib.parse`` (``Url``, ``IpAddress``, ``HostPort`` checking a value). Before
3.15 the lists are unused names: the imports are as ever, which the rest of the suite runs on.
"""
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(sys.version_info < (3, 15), reason = "lazy imports are Python 3.15's (PEP 810)")

LAZY = ("json", "pickle", "ipaddress", "urllib.parse", "enforced.data_types")


def _run(code: str) -> str:
    #* A fresh interpreter: this one has imported everything already. -X lazy_imports isn't given: the default.
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, check = True)
    return done.stdout.strip()


def test_importing_enforced_leaves_what_only_a_path_needs_unloaded():
    loaded = _run(
        "import sys\n"
        f"before = {{name for name in {LAZY!r} if name in sys.modules}}\n"
        "import enforced\n"
        f"print(sorted(name for name in {LAZY!r} if name in sys.modules and name not in before))"
        )
    assert loaded == "[]"


def test_each_lazy_module_is_loaded_where_it_is_needed_and_works():
    out = _run(
        "import pickle as p, sys\n"           # pickle itself is the test's: an error must pickle all the same
        "import enforced\n"
        "from enforced import validate, to_json, InvalidDataError\n"
        "@validate\n"
        "def f(x: int) -> int: return x\n"
        "try:\n"
        "    f('a')\n"
        "except InvalidDataError as e:\n"
        "    error = e\n"
        "text = error.json()\n"
        "print('json' in sys.modules, text[:9])\n"
        "print(type(p.loads(p.dumps(error))).__name__)\n"
        "text = to_json({'a': 1})\n"
        "print('enforced.data_types' in sys.modules, text)\n"
        "print('enforced.data_types' in sys.modules, 'ipaddress' in sys.modules)\n"
        "from enforced.data_types import IpAddress, Url\n"
        "print('ipaddress' in sys.modules, 'urllib.parse' in sys.modules)\n"
        "print(IpAddress('::0001'), Url('HTTP://X.example:81/a').port)\n"
        "print('ipaddress' in sys.modules, 'urllib.parse' in sys.modules)\n"
        )
    assert out.splitlines() == [
        "True [{\"type\":",
        "InvalidDataError",
        "True {\"a\": 1}",                   # to_json loaded the data types...
        "True False",                         # ... which don't need ipaddress yet
        "False False",
        "::1 81",
        "True True",
        ]
