"""Typed experiment templates rendered into one reviewable, test-only pytest file.

Nothing from an issue, comment, repository file or model response is ever copied into code or executed.
A template accepts only validated values (identifiers matched by regular expressions, JSON literals and a
small set of constructors) and renders them with ``repr``. ``eval`` and ``exec`` are never used. The rendered
file is hashed, shown to the approver and bound into the approval scope.

Templates
* ``click_option``  declare one Click option with literal keyword arguments, invoke the command with literal
                    arguments through ``click.testing.CliRunner``, and record the value the callback received, the
                    exit status, and stdout and stderr separately (complete up to RAW_OUTPUT characters). Optional:
                    ``prog_name`` (the program name the report ran, so usage and error lines read the same) and
                    ``echo`` (literal text the reported command prints before and after the value).
* ``python_call``   call one public function of the package under investigation with literal or constructed
                    arguments (``datetime``, ``date``, ``timedelta``), optionally under a frozen clock, and record
                    the return value or the exception.
"""
from __future__ import annotations

import json
import re

from ..models import digest
from .models import Expectation, ExperimentSpec

IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,60}$")
PUBLIC = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,60}$")
DOTTED = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,4}$")
OPTION_DECL = re.compile(r"^(--?[A-Za-z][A-Za-z0-9_-]{0,40}(/--?[A-Za-z][A-Za-z0-9_-]{0,40})?|[a-z_][a-z0-9_]{0,40})$")
ARGV_ITEM = re.compile(r"^[^\x00-\x1f\x7f]{0,200}$")  # rendered with repr: quoted text, spaces and empty values are fine
PROG_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.\- ]{0,60}$")
RAW_OUTPUT = 65536
EXCEPTION = re.compile(r"^[A-Z][A-Za-z0-9_]{0,60}$")
CLOCK = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
CLICK_KWARGS = {"is_flag", "flag_value", "default", "type", "multiple", "count", "required", "show_default",
                "secondary"}
CLICK_TYPES = {"str": "click.STRING", "int": "click.INT", "float": "click.FLOAT", "bool": "click.BOOL"}
DELTA_KEYS = {"days", "seconds", "microseconds", "milliseconds", "minutes", "hours", "weeks"}
TEST_FILE = ".rr/scenarios/test_rr_scenarios.py"
OBSERVATIONS = "/work/.rr-out/observations"


class TemplateError(ValueError):
    pass


def _literal(value, where: str):
    """JSON literals only: str (bounded), int, float, bool, None."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        if abs(value) > 10**12:
            raise TemplateError(f"{where}: integer out of range")
        return value
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            raise TemplateError(f"{where}: non-finite float")
        return value
    if isinstance(value, str):
        if len(value) > 200 or "\x00" in value:
            raise TemplateError(f"{where}: string too long or invalid")
        return value
    raise TemplateError(f"{where}: only JSON literals are allowed, not {type(value).__name__}")


def _expectation(e: Expectation | None, where: str) -> None:
    if e is None:
        return
    if e.kind == "equals":
        _literal(e.value, where)
    if e.kind == "raises" and not (e.exception and EXCEPTION.match(e.exception)):
        raise TemplateError(f"{where}: raises needs an exception class name")
    if e.kind == "as_observed_on" and not (e.version and re.match(r"^[\w.+-]{1,40}$", e.version)):
        raise TemplateError(f"{where}: as_observed_on needs a version label")


# ------------------------------------------------------------------ validation
def validate_click_option(params: dict) -> dict:
    allowed = {"decls", "kwargs", "argv", "prog_name", "echo"}
    if set(params) - allowed:
        raise TemplateError(f"click_option: unknown fields {sorted(set(params) - allowed)}")
    decls = params.get("decls")
    if not isinstance(decls, list) or not 1 <= len(decls) <= 3 or not all(isinstance(d, str) and OPTION_DECL.match(d) for d in decls):
        raise TemplateError("click_option: decls must be 1-3 option names such as '--name' or '--on/--off'")
    kwargs = params.get("kwargs") or {}
    if not isinstance(kwargs, dict):
        raise TemplateError("click_option: kwargs must be an object")
    unknown = set(kwargs) - CLICK_KWARGS
    if unknown:
        raise TemplateError(f"click_option: keyword arguments not supported by the template: {sorted(unknown)}")
    clean = {}
    for key, value in kwargs.items():
        if key == "type":
            if value not in CLICK_TYPES:
                raise TemplateError("click_option: type must be one of " + ", ".join(sorted(CLICK_TYPES)))
            clean[key] = value
        elif key == "secondary":
            raise TemplateError("click_option: secondary flags are expressed in decls ('--on/--off')")
        else:
            clean[key] = _literal(value, f"click_option.kwargs.{key}")
    argv = params.get("argv") or []
    if not isinstance(argv, list) or len(argv) > 16 or not all(isinstance(a, str) and ARGV_ITEM.match(a) for a in argv):
        raise TemplateError("click_option: argv must be up to 16 printable arguments")
    out = {"decls": list(decls), "kwargs": clean, "argv": list(argv)}
    prog = params.get("prog_name")
    if prog is not None:
        if not isinstance(prog, str) or not PROG_NAME.match(prog):
            raise TemplateError("click_option: prog_name must be a short program name")
        out["prog_name"] = prog
    echo = params.get("echo")
    if echo is not None:
        if not isinstance(echo, dict) or set(echo) != {"prefix", "suffix"}:
            raise TemplateError("click_option: echo takes exactly a prefix and a suffix")
        out["echo"] = {k: _literal(echo[k], f"click_option.echo.{k}") for k in ("prefix", "suffix")}
        if not all(isinstance(v, str) for v in out["echo"].values()):
            raise TemplateError("click_option: echo prefix and suffix must be text")
    return out


def _value(v, where: str):
    if isinstance(v, dict) and len(v) == 1:
        (kind, arg), = v.items()
        if kind == "lit":
            return {"lit": _literal(arg, where)}
        if kind == "float":
            if arg not in ("inf", "-inf", "nan"):
                raise TemplateError(f"{where}: float takes 'inf', '-inf' or 'nan'")
            return {"float": arg}
        if kind in ("datetime", "date"):
            n = 3 if kind == "date" else 6
            if not isinstance(arg, list) or not 3 <= len(arg) <= n or not all(isinstance(x, int) and not isinstance(x, bool) for x in arg):
                raise TemplateError(f"{where}: {kind} takes 3-{n} integers")
            return {kind: list(arg)}
        if kind in ("timedelta", "clock_offset"):
            if not isinstance(arg, dict) or not arg or set(arg) - DELTA_KEYS:
                raise TemplateError(f"{where}: {kind} takes keyword integers among {sorted(DELTA_KEYS)}")
            if not all(isinstance(x, int) and not isinstance(x, bool) and abs(x) <= 10**9 for x in arg.values()):
                raise TemplateError(f"{where}: {kind} values must be bounded integers")
            return {kind: dict(sorted(arg.items()))}
    raise TemplateError(f"{where}: values must be {{'lit': ...}}, {{'float': 'inf'}}, {{'datetime': [...]}}, {{'date': [...]}}, "
                        "{'timedelta': {...}} or {'clock_offset': {...}}")


def validate_python_call(params: dict, package: str) -> dict:
    allowed = {"module", "function", "args", "kwargs", "clock"}
    if set(params) - allowed:
        raise TemplateError(f"python_call: unknown fields {sorted(set(params) - allowed)}")
    module, function = params.get("module", ""), params.get("function", "")
    if not DOTTED.match(module) or not (module == package or module.startswith(package + ".")):
        raise TemplateError(f"python_call: module must be the package under investigation ({package}) or one of its modules")
    if any(part.startswith("_") for part in module.split(".")) or not PUBLIC.match(function):
        raise TemplateError("python_call: only public modules and functions can be called")
    args = [_value(a, f"python_call.args[{i}]") for i, a in enumerate(params.get("args") or [])]
    kwargs = params.get("kwargs") or {}
    if not isinstance(kwargs, dict) or not all(IDENT.match(k) for k in kwargs):
        raise TemplateError("python_call: keyword names must be identifiers")
    kw = {k: _value(v, f"python_call.kwargs.{k}") for k, v in sorted(kwargs.items())}
    if len(args) > 6 or len(kw) > 6:
        raise TemplateError("python_call: too many arguments")
    clock = params.get("clock")
    if clock is not None and not (isinstance(clock, str) and CLOCK.match(clock)):
        raise TemplateError("python_call: clock must be YYYY-MM-DDTHH:MM:SS")
    if clock is None and any("clock_offset" in v for v in [*args, *kw.values()]):
        raise TemplateError("python_call: clock_offset needs a frozen clock")
    return {"module": module, "function": function, "args": args, "kwargs": kw, "clock": clock}


def validate(spec: ExperimentSpec, package: str | None) -> ExperimentSpec:
    _expectation(spec.symptom, f"{spec.id}.symptom")
    _expectation(spec.expected, f"{spec.id}.expected")
    if spec.template == "click_option":
        params = validate_click_option(spec.params)
    elif spec.template == "python_call":
        if not package:
            raise TemplateError("python_call needs the profile's package name")
        params = validate_python_call(spec.params, package)
    else:
        raise TemplateError(f"{spec.template} is not a rendered template")
    return spec.model_copy(update={"params": params})


# ------------------------------------------------------------------ rendering
def _py_value(v: dict) -> str:
    (kind, arg), = v.items()
    if kind == "lit":
        return repr(arg)
    if kind == "float":
        return f"float({arg!r})"
    if kind == "datetime":
        return "datetime.datetime(" + ", ".join(str(int(x)) for x in arg) + ")"
    if kind == "date":
        return "datetime.date(" + ", ".join(str(int(x)) for x in arg) + ")"
    if kind == "timedelta":
        return "datetime.timedelta(" + ", ".join(f"{k}={int(x)}" for k, x in arg.items()) + ")"
    if kind == "clock_offset":
        return "(datetime.datetime.now() + datetime.timedelta(" + ", ".join(f"{k}={int(x)}" for k, x in arg.items()) + "))"
    raise TemplateError(kind)


HEADER = '''"""Generated by Regression Replay from approved experiment specs. Test-only; not part of the project.

Each test records what it observed to {obs} and, when the spec defines the expected behaviour,
asserts it. Values are rendered from validated literals; no text from issues or comments is executed.
"""
import datetime
import json
import pathlib
import warnings

OBSERVATIONS = pathlib.Path({obs!r})


def _record(experiment, spec_digest, observation):
    OBSERVATIONS.mkdir(parents=True, exist_ok=True)
    payload = {{"experiment_id": experiment, "spec_digest": spec_digest, **observation}}
    (OBSERVATIONS / (experiment + ".json")).write_text(json.dumps(payload, sort_keys=True, default=repr))


def _describe(value):
    try:
        json.dumps(value)
        as_json = value
    except (TypeError, ValueError):
        as_json = None
    return {{"returned": repr(value), "returned_type": type(value).__name__, "returned_json": as_json}}


def _satisfies(observation, expectation):
    if expectation is None:
        return True
    kind = expectation["kind"]
    if kind == "raises":
        return observation.get("exception") == expectation["exception"]
    if kind == "no_exception":
        return observation.get("exception") is None
    value = expectation["value"]
    return (observation.get("exception") is None
            and observation.get("returned_type") == (expectation.get("type_name") or type(value).__name__)
            and observation.get("returned_json") == value)
'''

CLICK_TEST = '''

def test_{id}():
    import click
    from click.testing import CliRunner

    seen = {{}}
    observation = {{"phase": "setup"}}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            @click.command()
            @click.option({decls}, **{kwargs})
            def cli(**kwargs):
                seen.update(kwargs){echo}

            observation["phase"] = "invoke"
            try:
                runner = CliRunner(mix_stderr=False)
            except TypeError:  # Click 8.2+ always keeps stderr apart
                runner = CliRunner()
            result = runner.invoke(cli, {argv}, catch_exceptions=True{prog})
            observation["exit_code"] = result.exit_code
            stdout = result.stdout
            try:
                stderr = result.stderr
            except ValueError:
                stderr = None
            observation["stdout"] = stdout[:{raw}]
            observation["stderr"] = None if stderr is None else stderr[:{raw}]
            shown = result.output if stderr is None or stderr in result.output else result.output + stderr
            observation["output"] = shown[-500:]
            if result.exception is not None and not isinstance(result.exception, SystemExit):
                observation["exception"] = type(result.exception).__name__
                observation["message"] = str(result.exception)[:300]
            elif len(seen) == 1:
                (name, value), = seen.items()
                observation["parameter"] = name
                observation.update(_describe(value))
            else:
                observation["exception"] = "NoValueRecorded"
        except Exception as exc:  # setup failures mean the template does not apply to this version
            observation["exception"] = type(exc).__name__
            observation["message"] = str(exc)[:300]
    observation["warnings"] = sorted({{type(w.message).__name__ + ": " + str(w.message)[:160] for w in caught}})
    _record({id!r}, {digest!r}, observation)
    assert _satisfies(observation, {expected}), "observed " + json.dumps(observation, default=repr)[:600]
'''

CALL_TEST = '''

def test_{id}():
    import importlib

    observation = {{"phase": "setup"}}
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            function = getattr(importlib.import_module({module!r}), {function!r})
            clock = {clock}
            frozen = None
            if clock is not None:
                import freezegun
                frozen = freezegun.freeze_time(clock)
                frozen.start()
            try:
                observation["phase"] = "invoke"
                args = [{args}]
                kwargs = {{{kwargs}}}
                observation.update(_describe(function(*args, **kwargs)))
            except Exception as exc:
                observation["exception"] = type(exc).__name__
                observation["message"] = str(exc)[:300]
            finally:
                if frozen is not None:
                    frozen.stop()
        except Exception as exc:
            observation["exception"] = type(exc).__name__
            observation["message"] = str(exc)[:300]
    observation["warnings"] = sorted({{type(w.message).__name__ + ": " + str(w.message)[:160] for w in caught}})
    _record({id!r}, {digest!r}, observation)
    assert _satisfies(observation, {expected}), "observed " + json.dumps(observation, default=repr)[:600]
'''


def _expected_literal(e: Expectation | None) -> str:
    """Relative predicates are resolved after execution from measurements, so the test only records."""
    return "None" if e is None or e.relative else repr(json.loads(e.model_dump_json()))


def render(specs: list[ExperimentSpec], package: str | None) -> str:
    """Render validated specs into one deterministic test file. Each test records the fingerprint of the spec as
    approved (not of its normalised copy), so observations can be matched to the approved plan."""
    seen, parts = set(), [HEADER.format(obs=OBSERVATIONS)]
    for raw in sorted(specs, key=lambda s: s.id):
        spec = validate(raw, package)
        if spec.id in seen:
            raise TemplateError(f"duplicate experiment id {spec.id}")
        seen.add(spec.id)
        p = spec.params
        if spec.template == "click_option":
            kwargs = "{" + ", ".join(f"{k!r}: " + (CLICK_TYPES[v] if k == "type" else repr(v)) for k, v in sorted(p["kwargs"].items())) + "}"
            echo = ("\n                (_name, _value), = kwargs.items()\n"
                    f"                click.echo({p['echo']['prefix']!r} + format(_value) + {p['echo']['suffix']!r})"
                    if p.get("echo") else "")
            prog = f", prog_name={p['prog_name']!r}" if p.get("prog_name") else ""
            parts.append(CLICK_TEST.format(id=spec.id, decls=", ".join(repr(d) for d in p["decls"]), kwargs=kwargs,
                                           argv=repr(p["argv"]), digest=raw.fingerprint(), echo=echo, prog=prog,
                                           raw=RAW_OUTPUT, expected=_expected_literal(spec.expected)))
        else:
            parts.append(CALL_TEST.format(id=spec.id, module=p["module"], function=p["function"],
                                          clock=repr(p["clock"]), args=", ".join(_py_value(a) for a in p["args"]),
                                          kwargs=", ".join(f"{k!r}: {_py_value(v)}" for k, v in p["kwargs"].items()),
                                          digest=raw.fingerprint(), expected=_expected_literal(spec.expected)))
    return "".join(parts)


def test_file_digest(source: str) -> str:
    return digest(source)
