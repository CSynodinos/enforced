"""
What only a path needs is loaded on that path (0.4.0 on Python 3.15 through PEP 810; 0.5.2 on every Python,
PLAN_imports.md): ``json`` and ``pickle`` (an error's ``json()`` and pickling), the data types with ``ipaddress`` /
``urllib.parse`` (``Url``, ``IpAddress``, ``HostPort`` checking a value), ``decimal`` / ``fractions`` (the first
``TypeModel[...]``), and dispatch, the options sets and ``protect``'s results (their first use, PEP 562).
"""
import subprocess

import pytest
import sys

LAZY = (
    "json", "pickle", "ipaddress", "urllib.parse", "enforced.data_types", "fractions", "decimal",
    "enforced._dispatch.api", "enforced._options", "enforced.utils",
    )


def _run(code: str) -> str:
    #* A fresh interpreter: this one has imported everything already.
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
        #* What the interpreter had before enforced (coverage, under CI, imports urllib.parse and ipaddress itself).
        "before = {name for name in ('ipaddress', 'urllib.parse') if name in sys.modules}\n"
        "loaded = lambda name: name in sys.modules and name not in before\n"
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
        "print('enforced.data_types' in sys.modules, text)\n"     # no SecretStr can exist yet: not loaded
        "from enforced.data_types import IpAddress, Url, SecretStr\n"
        "print(loaded('ipaddress'), loaded('urllib.parse'))\n"
        "print(IpAddress('::0001'), Url('HTTP://X.example:81/a').port)\n"
        "print('ipaddress' in sys.modules, 'urllib.parse' in sys.modules)\n"
        "print(to_json({SecretStr('k'): SecretStr('v')}))\n"
        )
    assert out.splitlines() == [
        "True [{\"type\":",
        "InvalidDataError",
        "False {\"a\": 1}",
        "False False",                        # the types are defined without them
        "::1 81",
        "True True",
        "{\"**********\": \"**********\"}",   # masked once the module is there
        ]


def test_a_model_loads_decimal_and_fractions_when_it_is_defined():
    out = _run(
        "import sys\n"
        "from enforced import TypeModel\n"
        "print('decimal' in sys.modules, 'fractions' in sys.modules)\n"
        "from decimal import Decimal\n"
        "class Price(TypeModel[Decimal]):\n"
        "    @classmethod\n"
        "    def clean(cls, raw): return raw\n"
        "print(Price(Decimal('1.10')), 'fractions' in sys.modules)\n"
        "try:\n"
        "    TypeModel[list]\n"
        "except TypeError as e:\n"
        "    print(str(e).endswith('str, int, float, complex, bytes, Decimal, Fraction'))\n"
        )
    assert out.splitlines() == ["False False", "1.10 True", "True"]


def test_the_names_imported_at_their_first_use_are_the_real_ones():
    out = _run(
        "import sys, enforced\n"
        "print('dispatch' in dir(enforced), 'enforced._dispatch.api' in sys.modules)\n"
        "from enforced import *\n"
        "import enforced._dispatch.api as d, enforced.utils as u, enforced._options as o\n"
        "print(dispatch is d.dispatch, dispatchmethod is d.dispatchmethod, Ok is u.Ok, Err is u.Err,\n"
        "      protect is u.protect, unwrap_protected is u.unwrap_protected,\n"
        "      with_options is o.with_options, EnforcedOptions is o.EnforcedOptions)\n"
        "print('dispatch' in vars(enforced))\n"            # set on the module once read
        "try:\n"
        "    enforced.nothing_here\n"
        "except AttributeError as e:\n"
        "    print(e)\n"
        )
    assert out.splitlines() == [
        "True False",
        "True True True True True True True True",
        "True",
        "module 'enforced' has no attribute 'nothing_here'",
        ]


def test_dir_and_a_missing_name_in_this_interpreter():
    #* The same as above, in the interpreter coverage measures.
    import enforced
    names = dir(enforced)
    assert set(enforced.__all__) <= set(names) and names == sorted(names)
    with pytest.raises(AttributeError, match = "has no attribute 'nothing_here'"):
        enforced.nothing_here                   # noqa: B018
