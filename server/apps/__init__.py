"""Plugin registry: apps, routes, Device-tab status and phone-app tabs, from server/ and the extra roots in config.json
(see pixelbricks.py for what each file may define).

Every module is re-imported when its file changes, so editing an app shows up in the preview without a restart; so are
the helper modules apps import (CORE_HELPERS here, and everything in an extra root's lib/). A module that fails to import
is reported in `errors` instead of taking the server down.
"""
import importlib
import importlib.util
import json
import pathlib
import sys
import traceback

import config

DIR = pathlib.Path(__file__).parent
SERVER = DIR.parent
CORE_HELPERS = ("scene", "panel", "weather", "nws", "lwi", "config", "mapdata", "planecard", "places")   # server/*.py that apps import
_loaded = {}   # path -> (mtime, module)
_mtimes = {}   # helper path -> mtime when last (re)loaded
errors = {}    # file name -> traceback text


def roots():
    """server/ first, then the modules shipped with the repo (modules/*), then each extra root that exists."""
    return [SERVER] + sorted(d for d in (config.ROOT / "modules").glob("*") if d.is_dir()) \
        + [r for r in config.extra_dirs() if r.is_dir()]


def _libs():
    """Helper modules: {module name: file}. An extra root's lib/ is put on the import path."""
    out = {n: SERVER / f"{n}.py" for n in CORE_HELPERS if (SERVER / f"{n}.py").exists()}
    for r in roots()[1:]:
        lib = r / "lib"
        if lib.is_dir():
            if str(lib) not in sys.path:
                sys.path.insert(1, str(lib))
            out.update({f.stem: f for f in sorted(lib.glob("*.py")) if not f.name.startswith("_")})
    return out


def _reload_helpers():
    for name, f in _libs().items():
        mod = sys.modules.get(name)
        if mod is None:
            continue
        mtime = f.stat().st_mtime
        if _mtimes.setdefault(name, mtime) != mtime:
            try:
                importlib.reload(mod)
                _loaded.clear()  # apps hold references into the old module objects, so re-import them too
            except Exception:
                errors[f.name] = traceback.format_exc()
            _mtimes[name] = mtime


def _module_files():
    """Every app module and plugin routes module, in load order."""
    files = []
    for r in roots():
        files += [f for f in sorted((r / "apps").glob("*.py")) if not f.name.startswith("_")]
        files += sorted((r / "plugins").glob("*/routes.py"))
    return files


def _modules():
    _reload_helpers()
    mods = []
    for f in _module_files():
        key = f"{f.parent.name}/{f.name}" if f.name == "routes.py" else f.name
        try:
            mtime = f.stat().st_mtime
            cached = _loaded.get(f)
            if not cached or cached[0] != mtime:
                spec = importlib.util.spec_from_file_location(f"pixelbricks_{abs(hash(str(f)))}_{f.stem}", f)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                _loaded[f] = (mtime, mod)
            errors.pop(key, None)
            mods.append(_loaded[f][1])
        except Exception:
            errors[key] = traceback.format_exc()
    return mods


def _merged(attr):
    out = {}
    for m in _modules():
        out.update(getattr(m, attr, {}))
    return out


def _show_list():
    """The names in show.json: server/show.json, replaced by the last extra root that has its own."""
    for r in reversed(roots()):
        f = r / "show.json"
        if f.exists():
            try:
                errors.pop(f"{r.name}/show.json", None)
                return set(json.loads(f.read_text()))
            except ValueError:
                errors[f"{r.name}/show.json"] = traceback.format_exc()
    return None


def shown(name):
    """True if this app (the part before any "/") or plugin is on the show list (no readable list shows everything)."""
    show = _show_list()
    return show is None or name.split("/")[0] in show


def registry():
    """{app name: fn} for the apps on the show list."""
    return {k: v for k, v in _merged("APPS").items() if shown(k)}


def titles():
    """{app name: the name the phone app shows for it}, from TITLES (without one it shows the app's name)."""
    return _merged("TITLES")


def all_settings():
    """{app name: [settings section]}: the SETTINGS of apps, and the weather sources' own (under "weather"). A section
    is {"title", "note", "keys": {file name: label}, "section": config name, "fields": [{"name", "label", "type":
    "choice" | "number" | "text", ...}], "shown": fn?} (docs/PLUGINS.md)."""
    out = {}
    for m in _modules():
        for app, sections in getattr(m, "SETTINGS", {}).items():
            out.setdefault(app, []).extend(sections)
    import weather
    out.setdefault("weather", []).extend(weather.source_settings())
    return out


def settings():
    """The sections to offer now, for the apps on show."""
    out = {a: [s for s in v if s.get("shown", lambda: True)()] for a, v in all_settings().items() if shown(a)}
    return {a: v for a, v in out.items() if v}


def ttl(app, default):
    return _merged("TTL").get(app, default)


def can_restore(app):
    """False if the app says it has nothing left to show (the schedule then brings back the default app)."""
    if app not in registry():
        return False
    fn = _merged("CAN_RESTORE").get(app)
    return True if fn is None else bool(fn())


def routes():
    return [r for m in _modules() for r in getattr(m, "ROUTES", [])]


def status_rows():
    """The Device tab's Feeds rows, from every STATUS function (a failing one shows as its own error row)."""
    rows = []
    for label, fn in _merged("STATUS").items():
        try:
            rows += fn()
        except Exception as e:
            rows.append({"label": label, "state": "bad", "text": f"status failed: {type(e).__name__}"})
    return rows


def plugins():
    """{plugin id: (directory, plugin.json contents)} for the phone app. A later root overrides an earlier one."""
    out = {}
    for r in roots():
        for f in sorted((r / "plugins").glob("*/plugin.json")):
            try:
                out[f.parent.name] = (f.parent, json.loads(f.read_text()))
                errors.pop(f"{f.parent.name}/plugin.json", None)
            except ValueError:
                errors[f"{f.parent.name}/plugin.json"] = traceback.format_exc()
    return {pid: v for pid, v in out.items() if shown(pid)}


def signature():
    """Changes whenever any app, routes or helper file changes (used to invalidate cached scenes)."""
    files = _module_files() + list(_libs().values())
    return tuple(sorted((str(f), f.stat().st_mtime) for f in files))
