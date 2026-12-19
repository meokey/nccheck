"""Plugin-style machine configs: model plugins and unit plugins.

Machine data is added by dropping in a JSON file, never by editing
the engine or an existing config:

- A **model plugin** (``config/models/<id>.json``) carries one
  machine model's full parameter set under that model's identity
  (vendor-published / nominal fallback values).
- A **unit plugin** (``config/units/<id>.json``, or a user units
  directory given with ``--units-dir`` / ``NCCHECK_UNITS_DIR``)
  carries one physical machine: its identity, an optional
  ``extends: "<model plugin id>"``, and only the fields that
  differ from the model layer (measured values, the TL0 anchor,
  private thresholds). Loading deep-merges the unit layer over
  the model layer recursively (nested dicts merge key by key at
  every depth; scalars and lists replace whole).

Binding rules for a unit plugin:

- The unit's identity block MUST declare brand + model (fail
  closed otherwise -- a unit's parameters are meaningless without
  the model they belong to).
- With ``extends``, that model plugin is the base; a dangling
  reference, or one whose identity contradicts the unit's
  declared model, fails closed.
- Without ``extends``, the base is bound by the declared model
  identity: a model plugin whose brand + model match (a variant
  excludes a candidate only when both sides state one and they
  differ). No matching model plugin is a NORMAL state, not an
  error: the unit then loads standalone, provided its own content
  is complete (every required registry section present); if
  sections are missing and no base exists to inherit them from,
  loading fails closed naming the file and the missing sections.

Selection (``resolve_registry``):

1. an explicit selection -- a plugin id, or a path to a plugin
   file or to a plain pre-plugin registry JSON (which still loads
   exactly as before);
2. automatic match against the checked file's declared machine
   identity (unit plugins first, then model plugins), at the
   granularity the file's format supports;
3. the single discovered unit plugin, when exactly one exists;
4. otherwise the shipped fallbacks (legacy private registry, then
   the example model plugin).

Ambiguity at any step is a clean error listing the candidates --
a registry is never picked silently. Every validation failure is
a PluginError naming the file and the problem; nothing loads
partially.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from .parser import DeclaredMachine
from .registry import (MachineIdentity, PluginChain, Registry,
                       identity_from_block)
from .validate import loads_json

TOOL_DIR = Path(__file__).resolve().parents[2]
CONFIG_DIR = TOOL_DIR / "config"
MODELS_DIR = CONFIG_DIR / "models"
SHIPPED_UNITS_DIR = CONFIG_DIR / "units"
LEGACY_PRIVATE = CONFIG_DIR / "z1pro-registry.private.json"
LEGACY_EXAMPLE = CONFIG_DIR / "machine.example.json"
EXAMPLE_MODEL_ID = "example-z1"

ENV_UNITS_DIR = "NCCHECK_UNITS_DIR"

# Top-level sections a complete registry must carry (the ones
# Registry.from_data reads unconditionally).
REQUIRED_SECTIONS = ("reachable_box_plate", "north_wall", "setter",
                     "frames", "limits")


class PluginError(Exception):
    """A plugin resolution / validation failure. The message names
    the file and the problem; the CLI prints it and exits 2."""


# ------------------------------------------------------------ helpers

def _read_json(path: Path) -> dict:
    try:
        data = loads_json(path.read_text(encoding="utf-8-sig"))
    except OSError as exc:
        raise PluginError(f"{path}: cannot read file ({exc})")
    except ValueError as exc:
        # JSONDecodeError, plus the finite gate's refusal of
        # NaN/Infinity literals in safety-bearing config.
        raise PluginError(f"{path}: invalid JSON ({exc})")
    if not isinstance(data, dict):
        raise PluginError(f"{path}: top level must be a JSON object")
    return data


def _same(a: str | None, b: str | None) -> bool:
    return bool(a and b and a.strip().lower() == b.strip().lower())


def _identity_match(brand: str | None, model: str | None,
                    variant: str | None, variant_known: bool,
                    ident: MachineIdentity) -> bool:
    """Does a declaration (brand / model / variant) match a
    plugin's identity? Brand and model must both be stated and
    equal; a variant excludes the match only when both sides can
    state one and they differ (the v0.3.1 granularity rule)."""
    if not _same(brand, ident.brand) or not _same(model, ident.model):
        return False
    if variant_known and variant and ident.variant and \
            not _same(variant, ident.variant):
        return False
    return True


def _require_sections(data: dict, path: Path, context: str) -> None:
    missing = [s for s in REQUIRED_SECTIONS if s not in data]
    if missing:
        raise PluginError(
            f"{path}: {context}; missing required section(s): "
            f"{', '.join(missing)}")


def _merge(base: dict, over: dict) -> dict:
    """Deep-merge the unit layer over the model layer,
    recursively: nested dicts merge key by key at every depth
    (a unit overriding one sub-key of e.g. north_wall.wire_band
    or limits.axis_feed_max keeps the sibling sub-keys), while
    scalars and lists replace whole. ``extends`` is resolution
    metadata, never registry data."""
    merged = dict(base)
    for key, value in over.items():
        if key == "extends":
            continue
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


# A plugin id is a file stem, never a path: letters, digits,
# dot, dash, underscore, no leading dot and no ".." -- an
# extends/selection id containing a separator must not escape
# the models/units directories it is resolved against.
_PLUGIN_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def _valid_plugin_id(plugin_id: str) -> bool:
    return bool(_PLUGIN_ID_RE.fullmatch(plugin_id)) \
        and ".." not in plugin_id


def _scan(directory: Path | None) -> list[tuple[str, Path]]:
    """(plugin id, path) for every *.json in a directory."""
    if directory is None or not directory.is_dir():
        return []
    return [(p.stem, p) for p in sorted(directory.glob("*.json"))]


def units_dirs(units_dir: str | Path | None) -> list[Path]:
    """Unit-plugin search directories. An explicitly given
    directory (flag or NCCHECK_UNITS_DIR) replaces the shipped
    one, so a user's own directory is authoritative."""
    chosen = units_dir or os.environ.get(ENV_UNITS_DIR)
    if chosen:
        return [Path(chosen)]
    return [SHIPPED_UNITS_DIR]


def _model_dirs(extra: list[Path] | None = None,
                base: list[Path] | None = None) -> list[Path]:
    dirs = list(base) if base is not None else [MODELS_DIR]
    for d in extra or []:
        if d is not None and d not in dirs:
            dirs.append(d)
    return dirs


def _sibling_models(path: Path) -> list[Path]:
    """The models directory beside a plugin file's own directory
    (``<root>/units/x.json`` -> ``<root>/models``), so a user
    layout mirroring the shipped one resolves its own models."""
    sibling = path.parent.parent / "models"
    return [sibling] if sibling.is_dir() else []


# ------------------------------------------------------- plugin loads

def _load_model_data(path: Path) -> tuple[dict, MachineIdentity]:
    data = _read_json(path)
    ident = identity_from_block(data.get("machine"))
    if not (ident.brand and ident.model):
        raise PluginError(
            f"{path}: model plugin must declare brand and model in "
            f"its 'machine' identity block")
    _require_sections(data, path, "model plugin is incomplete")
    return data, ident


def _registry_from(path: Path, build) -> Registry:
    """Build a Registry, wrapping validation failures as
    PluginError naming the file (the CLI exits 2 on those; a
    bare ValueError/KeyError from a malformed config would be a
    traceback, and a non-finite or inverted safety value must
    never load partially)."""
    try:
        return build()
    except PluginError:
        raise
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        raise PluginError(f"{path}: {exc}") from None


def _model_registry(path: Path) -> Registry:
    data, ident = _load_model_data(path)
    reg = _registry_from(path, lambda: Registry.from_data(data))
    reg.plugin_chain = PluginChain(
        model_id=path.stem, model_path=path, binding="model",
        declared_model=ident.label())
    reg.source_path = path
    return reg


def _find_model(model_id: str,
                model_dirs: list[Path]) -> Path | None:
    if not _valid_plugin_id(model_id):
        return None
    for d in model_dirs:
        cand = d / f"{model_id}.json"
        if cand.is_file():
            return cand
    return None


def _unit_registry(path: Path, model_dirs: list[Path]) -> Registry:
    data = _read_json(path)
    ident = identity_from_block(data.get("machine"))
    if not (ident.brand and ident.model):
        raise PluginError(
            f"{path}: unit plugin must declare brand and model in "
            f"its 'machine' identity block (both are mandatory "
            f"for a unit plugin)")
    declared = ident.label()
    base_data: dict | None = None
    model_id: str | None = None
    model_path: Path | None = None
    binding = "standalone"
    extends = data.get("extends")
    if extends:
        model_id = str(extends)
        if not _valid_plugin_id(model_id):
            raise PluginError(
                f"{path}: unit plugin extends {model_id!r}, which "
                f"is not a valid plugin id (letters, digits, dot, "
                f"dash, underscore; never a path)")
        model_path = _find_model(model_id, model_dirs)
        if model_path is None:
            raise PluginError(
                f"{path}: unit plugin extends model plugin "
                f"'{model_id}', which was not found in the models "
                f"directories ({', '.join(str(d) for d in model_dirs)})")
        base_data, base_ident = _load_model_data(model_path)
        if not _identity_match(ident.brand, ident.model,
                               ident.variant,
                               ident.variant is not None, base_ident):
            raise PluginError(
                f"{path}: declared model '{declared}' contradicts "
                f"the identity of the extended model plugin "
                f"{model_path} ('{base_ident.label()}')")
        binding = "inherited"
    else:
        candidates: list[tuple[str, Path]] = []
        for d in model_dirs:
            for mid, mpath in _scan(d):
                mident = identity_from_block(
                    _read_json(mpath).get("machine"))
                if _identity_match(ident.brand, ident.model,
                                   ident.variant,
                                   ident.variant is not None, mident):
                    candidates.append((mid, mpath))
        if len(candidates) > 1:
            raise PluginError(
                f"{path}: declared model '{declared}' matches "
                f"multiple model plugins ({', '.join(mid for mid, _ in candidates)}); "
                f"name the base with 'extends' to disambiguate")
        if candidates:
            model_id, model_path = candidates[0]
            base_data, _ = _load_model_data(model_path)
            binding = "inherited"
    if base_data is not None:
        merged = _merge(base_data, data)
    else:
        merged = {k: v for k, v in data.items() if k != "extends"}
    _require_sections(
        merged, path,
        "unit plugin is incomplete and no model plugin base "
        "supplies the rest" if base_data is None else
        "resolved registry is incomplete")
    reg = _registry_from(path, lambda: Registry.from_data(merged))
    reg.plugin_chain = PluginChain(
        unit_id=path.stem, unit_path=path, model_id=model_id,
        model_path=model_path, binding=binding,
        declared_model=declared,
        unit_overrides=tuple(sorted(
            k for k in data if k not in ("_comment", "extends"))))
    reg.source_path = path
    return reg


def load_config_path(path: str | Path,
                     model_dirs: list[Path] | None = None) -> Registry:
    """Load one config file given by path: a unit plugin (in a
    units directory, or carrying ``extends``), a model plugin (in
    a models directory), or a plain pre-plugin registry JSON,
    which loads exactly as before."""
    path = Path(path)
    if not path.is_file():
        raise PluginError(f"config file not found: {path}")
    dirs = _model_dirs((model_dirs or []) + _sibling_models(path))
    if path.parent.name == "models":
        return _model_registry(path)
    if path.parent.name == "units" or "extends" in _read_json(path):
        return _unit_registry(path, dirs)
    return _registry_from(path, lambda: Registry.load(path))


# ---------------------------------------------------------- selection

def _declared_matches(declared: DeclaredMachine,
                      entries: list[tuple[str, Path]]) \
        -> list[tuple[str, Path]]:
    out = []
    for pid, path in entries:
        ident = identity_from_block(_read_json(path).get("machine"))
        if _identity_match(declared.brand, declared.model,
                           declared.variant, declared.variant_known,
                           ident):
            out.append((pid, path))
    return out


def _ambiguous(what: str, entries: list[tuple[str, Path]]) -> PluginError:
    listing = ", ".join(f"{pid} ({path})" for pid, path in entries)
    return PluginError(
        f"ambiguous machine selection: {what} matches multiple "
        f"plugins: {listing}; pass --machine <plugin-id or path> "
        f"to choose")


def resolve_registry(selection: str | None = None, *,
                     declared: DeclaredMachine | None = None,
                     units_dir: str | Path | None = None,
                     models_dir: str | Path | None = None) -> Registry:
    """Resolve the machine registry to check against, following
    the selection order in the module docstring."""
    base_model_dirs = [Path(models_dir)] if models_dir else [MODELS_DIR]
    if selection:
        sel = Path(selection)
        if sel.is_file():
            return load_config_path(sel, model_dirs=base_model_dirs)
        udirs = units_dirs(units_dir)
        if not _valid_plugin_id(selection):
            raise PluginError(
                f"no machine plugin or config file named "
                f"'{selection}' (a plugin id is never a path; "
                f"pass an existing file path to load by path)")
        for d in udirs:
            cand = d / f"{selection}.json"
            if cand.is_file():
                return _unit_registry(
                    cand, _model_dirs(_sibling_models(cand),
                                      base=base_model_dirs))
        for d in base_model_dirs:
            cand = d / f"{selection}.json"
            if cand.is_file():
                return _model_registry(cand)
        raise PluginError(
            f"no machine plugin or config file named '{selection}' "
            f"(searched unit directories: "
            f"{', '.join(str(d) for d in udirs)}; models directory: "
            f"{', '.join(str(d) for d in base_model_dirs)})")

    udirs = units_dirs(units_dir)
    units = [entry for d in udirs for entry in _scan(d)]
    models = [entry for d in base_model_dirs for entry in _scan(d)]

    if declared is not None and (declared.brand or declared.model):
        umatch = _declared_matches(declared, units)
        if len(umatch) > 1:
            raise _ambiguous(
                f"the file's declared machine "
                f"'{declared.label}'", umatch)
        if umatch:
            path = umatch[0][1]
            return _unit_registry(
                path, _model_dirs(_sibling_models(path),
                                  base=base_model_dirs))
        mmatch = _declared_matches(declared, models)
        if len(mmatch) > 1:
            raise _ambiguous(
                f"the file's declared machine "
                f"'{declared.label}'", mmatch)
        if mmatch:
            return _model_registry(mmatch[0][1])

    if len(units) == 1:
        path = units[0][1]
        return _unit_registry(
            path, _model_dirs(_sibling_models(path),
                              base=base_model_dirs))
    if len(units) > 1:
        raise _ambiguous("the default selection", units)

    if LEGACY_PRIVATE.is_file():
        return _registry_from(
            LEGACY_PRIVATE, lambda: Registry.load(LEGACY_PRIVATE))
    example = _find_model(EXAMPLE_MODEL_ID, base_model_dirs)
    if example is not None:
        return _model_registry(example)
    return _registry_from(
        LEGACY_EXAMPLE, lambda: Registry.load(LEGACY_EXAMPLE))
