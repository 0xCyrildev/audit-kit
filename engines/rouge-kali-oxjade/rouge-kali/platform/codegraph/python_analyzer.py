"""Python source analysis for the CODE-GRAPH layer, using the stdlib ``ast`` module.

Pipeline
--------
1. Walk ``*.py`` under a root, parse each with ``ast``.
2. Emit a ``source_function`` node per function/method and build a PROJECT-WIDE
   symbol table (module dotted name -> functions / classes / import bindings).
3. Build the CALL GRAPH: edges source_function -> source_function rel ``calls``.
   Calls are resolved statically: lexically-scoped local defs, ``self.m()``,
   ``from mod import f`` / ``import mod`` (+ aliases, relative imports and
   re-exports) across files. A cross-file call that cannot be resolved through
   an import is left out (no guessing by bare name across files).
4. Detect SINKS (schema_ext.SINKS): a dangerous call site becomes a ``sink`` node
   plus an edge source_function -> sink rel ``reaches``.
5. TAINT: if a sink's argument derives from the enclosing function's PARAMETERS,
   and that function is an entry (or is reachable from an entry via ``calls``
   edges), ALSO emit an ``unconfirmed`` ``finding`` node with an edge
   finding -> sink rel ``affects``. This is the "untrusted input reaches RCE sink"
   signal; the rce/verify.py oracle confirms it later.
6. CROSS-MODULE TAINT TRACE: starting from every entry function's parameters,
   taint is propagated through resolved calls (argument -> callee parameter),
   across files, bounded by ``_MAX_TAINT_DEPTH`` and a visited-set. The trace
   that reaches a sink is recorded on the finding (``evidence`` names the entry
   point, the call chain and the sink location; ``props.path`` lists the
   function ids).

Every emitted node sets ``source_tool`` to ``"codegraph"``.

Standard library only (ast, os).
"""

import ast
import os

from . import schema_ext

SOURCE_TOOL = "codegraph"

# Decorator dotted-name suffixes that mark a function as a request handler
# (and therefore an entry point where arguments are attacker-controlled).
_ROUTE_DECORATOR_SUFFIXES = ("route", "get", "post", "put", "delete", "patch")

# Bounds for the inter-procedural taint trace (keeps it cheap and terminating).
_MAX_TAINT_DEPTH = 12          # max call-chain length followed from an entry
_MAX_STATES_PER_ENTRY = 2000   # max (function, tainted-params) states per entry
_MAX_REEXPORT_DEPTH = 5        # max ``from x import y`` re-export hops followed


# ---------------------------------------------------------------------------
# AST helpers
# ---------------------------------------------------------------------------
def _dotted_name(node):
    """Return the dotted name of a call target / decorator, or None.

    Examples: ast for ``os.system``   -> "os.system"
              ast for ``system``      -> "system"
              ast for ``self.run``    -> "self.run"
              ast for ``a.b.c()``     -> "a.b.c"
    """
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
    elif isinstance(cur, ast.Call):
        # e.g. foo().bar -> stop; not resolvable to a simple dotted name.
        return None
    else:
        # Subscript / literal / etc. — not a plain dotted name.
        if not parts:
            return None
    parts.reverse()
    return ".".join(parts)


def _base_name(call_func):
    """Return the simple (last) name of a call target, for call-graph matching."""
    if isinstance(call_func, ast.Name):
        return call_func.id
    if isinstance(call_func, ast.Attribute):
        return call_func.attr
    return None


def _func_arg_names(func_node):
    """Return the list of parameter names of a FunctionDef/AsyncFunctionDef."""
    a = func_node.args
    names = []
    for group in (getattr(a, "posonlyargs", []), a.args, a.kwonlyargs):
        names.extend(arg.arg for arg in group)
    if a.vararg:
        names.append(a.vararg.arg)
    if a.kwarg:
        names.append(a.kwarg.arg)
    return names


def _is_route_decorated(func_node):
    """True if any decorator looks like a web route (@app.route/@router.get/...)."""
    for dec in func_node.decorator_list:
        target = dec.func if isinstance(dec, ast.Call) else dec
        name = _dotted_name(target)
        if not name:
            continue
        last = name.rsplit(".", 1)[-1]
        if last in _ROUTE_DECORATOR_SUFFIXES:
            return True
    return False


def _is_entry(func_node, is_toplevel):
    """Heuristic: is this function an entry point (attacker-reachable surface)?

    True when the function is module-level, decorated as a web route, or named
    like a handler (handle*/main/view*).
    """
    name = func_node.name
    if is_toplevel:
        return True
    if _is_route_decorated(func_node):
        return True
    if name == "main" or name.startswith("handle") or name.startswith("view"):
        return True
    return False


def _tainted_names(func_node, seed=None):
    """Names within ``func_node`` that derive from its parameters.

    ``seed`` (optional) restricts the starting set to those parameter names
    (used by the inter-procedural trace); default is every parameter.

    Starts from the parameter names and grows the set across simple assignments
    ``x = <expr involving a tainted name>`` with a couple of fixed-point passes.
    Conservative: only direct name flow, no attribute/field tracking.
    """
    tainted = set(_func_arg_names(func_node)) if seed is None else set(seed)

    assigns = []  # (target_names, names_used_in_value)
    for child in _walk_within_function(func_node):
        if isinstance(child, ast.Assign):
            tgt_names = [t.id for t in child.targets if isinstance(t, ast.Name)]
            used = {n.id for n in ast.walk(child.value) if isinstance(n, ast.Name)}
            assigns.append((tgt_names, used))
        elif isinstance(child, (ast.AnnAssign, ast.AugAssign)):
            if isinstance(child.target, ast.Name) and child.value is not None:
                used = {n.id for n in ast.walk(child.value) if isinstance(n, ast.Name)}
                assigns.append(([child.target.id], used))

    # Fixed point (bounded) so chains x=param; y=x; z=y propagate.
    for _ in range(len(assigns) + 1):
        changed = False
        for tgt_names, used in assigns:
            if used & tainted:
                for t in tgt_names:
                    if t not in tainted:
                        tainted.add(t)
                        changed = True
        if not changed:
            break
    return tainted


def _call_arg_is_tainted(call_node, tainted):
    """True if any positional/keyword argument references a tainted name."""
    arg_subtrees = list(call_node.args) + [kw.value for kw in call_node.keywords]
    for sub in arg_subtrees:
        for n in ast.walk(sub):
            if isinstance(n, ast.Name) and n.id in tainted:
                return True
    return False


def _has_shell_true(call_node):
    """True if the call passes shell=True (keyword constant True)."""
    for kw in call_node.keywords:
        if kw.arg == "shell":
            v = kw.value
            if isinstance(v, ast.Constant) and v.value is True:
                return True
    return False


def _walk_within_function(func_node):
    """Yield nodes belonging to ``func_node`` but NOT inside a nested def.

    This attributes calls/assignments to their *nearest* enclosing function, so a
    nested helper's body is analysed under its own source_function node instead.
    """
    def _iter(node):
        # Do not cross into a nested function/class — it is analysed separately.
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return
        yield node
        for child in ast.iter_child_nodes(node):
            yield from _iter(child)

    for stmt in func_node.body:
        yield from _iter(stmt)


def _match_sink(dotted, call_node, lang="python"):
    """Return the matching sink descriptor for ``dotted`` call target, or None."""
    if dotted is None:
        return None
    for sink in schema_ext.SINKS.get(lang, []):
        pat = sink["pattern"]
        if pat.endswith(".*"):
            prefix = pat[:-2]
            # match subprocess.call / subprocess.run / subprocess.Popen / ...
            if dotted == prefix or dotted.startswith(prefix + "."):
                if sink.get("requires_shell_true") and not _has_shell_true(call_node):
                    continue
                return sink
        else:
            # match exact dotted, or a bare last-segment call (e.g. "system" after
            # `from os import system`) only for single-segment patterns.
            if dotted == pat:
                if sink.get("requires_shell_true") and not _has_shell_true(call_node):
                    continue
                return sink
            if "." not in pat and dotted.rsplit(".", 1)[-1] == pat and "." not in dotted:
                if sink.get("requires_shell_true") and not _has_shell_true(call_node):
                    continue
                return sink
    return None


def _snippet(src, node):
    """Best-effort source snippet for a node, collapsed to one line."""
    seg = None
    try:
        seg = ast.get_source_segment(src, node)
    except Exception:
        seg = None
    if seg is None:
        try:
            seg = ast.unparse(node)
        except Exception:
            seg = "<call>"
    return " ".join(seg.split())[:160]


# ---------------------------------------------------------------------------
# Function collection
# ---------------------------------------------------------------------------
class _FuncInfo(object):
    __slots__ = ("id", "name", "relpath", "line", "args", "is_entry", "node",
                 "module", "cls", "parent", "kind", "strong_entry")

    def __init__(self, fid, name, relpath, line, args, is_entry, node,
                 module=None, cls=None, parent=None, kind="function"):
        self.id = fid
        self.name = name
        self.relpath = relpath
        self.line = line
        self.args = args
        self.is_entry = is_entry
        self.node = node
        self.module = module      # _ModuleInfo the function lives in
        self.cls = cls            # enclosing class name if a method, else None
        self.parent = parent      # enclosing _FuncInfo if nested, else None
        self.kind = kind          # "function" | "method" | "static" | "class"
        # a "real" request-handler-looking entry (vs. merely module-level)
        self.strong_entry = (
            _is_route_decorated(node) or name == "main"
            or name.startswith("handle") or name.startswith("view"))


def _method_kind(func_node):
    for dec in func_node.decorator_list:
        name = _dotted_name(dec.func if isinstance(dec, ast.Call) else dec)
        if name == "staticmethod":
            return "static"
        if name == "classmethod":
            return "class"
    return "method"


def _collect_functions(tree, relpath, module=None):
    """Walk a module tree; return a list of _FuncInfo for every function/method."""
    out = []

    def _visit(node, is_toplevel, cls, parent):
        for child in node.body:
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                fid = "source_function:{}:{}:{}".format(relpath, child.name, child.lineno)
                fi = _FuncInfo(
                    fid=fid,
                    name=child.name,
                    relpath=relpath,
                    line=child.lineno,
                    args=_func_arg_names(child),
                    is_entry=_is_entry(child, is_toplevel),
                    node=child,
                    module=module,
                    cls=cls,
                    parent=parent,
                    kind=_method_kind(child) if cls else "function",
                )
                out.append(fi)
                # Descend into the function body (nested funcs are not top-level).
                _visit(child, is_toplevel=False, cls=None, parent=fi)
            elif isinstance(child, ast.ClassDef):
                # Methods are not module-level entries unless route-decorated/named.
                _visit(child, is_toplevel=False, cls=child.name, parent=parent)

    _visit(tree, is_toplevel=True, cls=None, parent=None)
    return out


# ---------------------------------------------------------------------------
# Project-wide symbol table + call resolution
# ---------------------------------------------------------------------------
class _ModuleInfo(object):
    """Per-file symbol table: definitions and import bindings of one module."""
    __slots__ = ("relpath", "name", "is_pkg", "funcs", "methods", "nested",
                 "by_name", "imports")

    def __init__(self, relpath):
        self.relpath = relpath
        parts = relpath[:-3].replace("\\", "/").split("/")
        self.is_pkg = parts[-1] == "__init__"
        if self.is_pkg:
            parts = parts[:-1]
        self.name = ".".join(parts)   # dotted module name relative to root
        self.funcs = {}     # top-level function name -> _FuncInfo
        self.methods = {}   # (class name, method name) -> _FuncInfo
        self.nested = {}    # (parent function id, name) -> _FuncInfo
        self.by_name = {}   # bare name -> [_FuncInfo]  (same-file fallback)
        # local binding -> ("module", dotted) | ("symbol", dotted module, name)
        self.imports = {}

    def add_function(self, fi):
        self.by_name.setdefault(fi.name, []).append(fi)
        if fi.cls is not None:
            self.methods.setdefault((fi.cls, fi.name), fi)
        elif fi.parent is not None:
            self.nested.setdefault((fi.parent.id, fi.name), fi)
        else:
            self.funcs[fi.name] = fi   # last definition wins, as at runtime

    def collect_imports(self, tree):
        """Record import bindings (module-level and function-local alike)."""
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.asname:
                        self.imports[alias.asname] = ("module", alias.name)
                    else:
                        # ``import a.b.c`` binds ``a``; ``a.b.c.f`` resolves by prefix.
                        head = alias.name.split(".", 1)[0]
                        self.imports.setdefault(head, ("module", head))
            elif isinstance(node, ast.ImportFrom):
                base = self._from_base(node)
                if base is None:
                    continue
                for alias in node.names:
                    if alias.name == "*":
                        self.imports.setdefault("*", []).append(base)
                    else:
                        self.imports[alias.asname or alias.name] = (
                            "symbol", base, alias.name)

    def _from_base(self, node):
        """Absolute dotted module named by a ``from X import ...`` statement."""
        if not node.level:
            return node.module
        pkg = self.name.split(".") if self.name else []
        if not self.is_pkg:
            pkg = pkg[:-1]
        up = node.level - 1
        if up > len(pkg):
            return None
        if up:
            pkg = pkg[:-up]
        if node.module:
            pkg = pkg + node.module.split(".")
        return ".".join(pkg)


class _Project(object):
    """All modules under the analysed root, with cross-file symbol resolution."""

    def __init__(self):
        self.modules = {}     # dotted name -> _ModuleInfo
        self.by_relpath = {}  # relpath -> _ModuleInfo

    def add(self, mod):
        self.by_relpath[mod.relpath] = mod
        self.modules.setdefault(mod.name, mod)

    def find_module(self, dotted):
        """Module for an absolute dotted name, or None.

        Exact match first. Because ``root`` need not be the import root (it may
        be a package dir, or a parent of one), fall back to a suffix match in
        either direction -- but only when it is UNIQUE (no guessing).
        """
        if not dotted:
            return None
        mod = self.modules.get(dotted)
        if mod is not None:
            return mod
        cands = [m for name, m in self.modules.items()
                 if name and (name.endswith("." + dotted) or dotted.endswith("." + name))]
        return cands[0] if len(cands) == 1 else None

    def lookup(self, mod, name, depth=0):
        """Resolve top-level ``name`` in ``mod`` -> ("func", fi) | ("class", mod,
        cls) | ("module", mod) | None, following re-exports (bounded)."""
        if mod is None or depth > _MAX_REEXPORT_DEPTH:
            return None
        fi = mod.funcs.get(name)
        if fi is not None:
            return ("func", fi)
        if any(c == name for c, _ in mod.methods):
            return ("class", mod, name)
        binding = mod.imports.get(name)
        if binding is not None:
            if binding[0] == "module":
                target = self.find_module(binding[1])
                return ("module", target) if target is not None else None
            base = self.find_module(binding[1])
            if base is not None:
                hit = self.lookup(base, binding[2], depth + 1)
                if hit is not None:
                    return hit
            # ``from pkg import mod`` where mod is a submodule
            sub = self.find_module(binding[1] + "." + binding[2])
            return ("module", sub) if sub is not None else None
        for base_name in mod.imports.get("*", ()):
            hit = self.lookup(self.find_module(base_name), name, depth + 1)
            if hit is not None and hit[0] != "module":
                return hit
        return None

    def _as_callee(self, hit, attrs):
        """Turn a lookup hit + remaining attribute chain into (fi, self_offset)."""
        while hit is not None:
            if hit[0] == "func":
                return (hit[1], 0) if not attrs else None
            if hit[0] == "class":
                mod, cls = hit[1], hit[2]
                if not attrs:                      # Class(...) -> __init__
                    init = mod.methods.get((cls, "__init__"))
                    return (init, 1) if init is not None else None
                if len(attrs) == 1:                # Class.method(...)
                    m = mod.methods.get((cls, attrs[0]))
                    if m is None:
                        return None
                    return (m, 1 if m.kind == "class" else 0)
                return None
            # module: consume one attribute (symbol or submodule)
            mod = hit[1]
            if not attrs:
                return None
            nxt = self.lookup(mod, attrs[0])
            if nxt is None:
                sub = self.find_module(mod.name + "." + attrs[0]) if mod.name else None
                nxt = ("module", sub) if sub is not None else None
            hit, attrs = nxt, attrs[1:]
        return None

    def resolve_call(self, fi, call):
        """Resolve a call site inside ``fi`` -> list of (callee _FuncInfo, offset).

        ``offset`` is the number of leading callee parameters NOT supplied by the
        call's arguments (the implicit self/cls). Unresolvable -> [].
        """
        mod = fi.module
        func = call.func
        dotted = _dotted_name(func)
        if dotted is None:
            # e.g. ``foo().bar(x)`` -- only the legacy same-file name match applies.
            return self._same_file_fallback(mod, func)
        parts = dotted.split(".")
        head, attrs = parts[0], parts[1:]

        # self.method(...) / cls.method(...) inside a class
        if head in ("self", "cls") and len(attrs) == 1:
            owner = fi
            while owner is not None and owner.cls is None:
                owner = owner.parent
            if owner is not None:
                m = mod.methods.get((owner.cls, attrs[0]))
                if m is not None:
                    return [(m, 0 if m.kind == "static" else 1)]
            return self._same_file_fallback(mod, func)

        # lexically nested defs: own children, then each enclosing function's
        if not attrs:
            scope = fi
            while scope is not None:
                nested = mod.nested.get((scope.id, head))
                if nested is not None:
                    return [(nested, 0)]
                scope = scope.parent

        callee = self._as_callee(self.lookup(mod, head), attrs)
        if callee is not None:
            return [callee]
        return self._same_file_fallback(mod, func)

    @staticmethod
    def _same_file_fallback(mod, func):
        """Legacy single-file behaviour: match any same-file def by bare name."""
        base = _base_name(func)
        out = []
        for cand in mod.by_name.get(base, ()) if base else ():
            implicit = cand.cls is not None and cand.kind != "static" \
                and isinstance(func, ast.Attribute)
            out.append((cand, 1 if implicit else 0))
        return out


def _names_tainted(expr, tainted):
    return any(isinstance(n, ast.Name) and n.id in tainted for n in ast.walk(expr))


def _tainted_callee_params(call, tainted, callee, offset):
    """Callee parameter names that receive tainted data at this call site."""
    a = callee.node.args
    positional = [x.arg for x in list(getattr(a, "posonlyargs", [])) + list(a.args)]
    positional = positional[offset:]
    kw_ok = set(x.arg for x in list(a.args)[max(0, offset - len(getattr(a, "posonlyargs", []))):])
    kw_ok.update(x.arg for x in a.kwonlyargs)
    out = set()
    for i, arg in enumerate(call.args):
        if isinstance(arg, ast.Starred):
            if _names_tainted(arg.value, tainted):
                # unknown spread: every remaining positional slot may be tainted
                out.update(positional[i:])
                if a.vararg:
                    out.add(a.vararg.arg)
            break  # positions after a *spread are unknowable
        if not _names_tainted(arg, tainted):
            continue
        if i < len(positional):
            out.add(positional[i])
        elif a.vararg:
            out.add(a.vararg.arg)
    for kw in call.keywords:
        if not _names_tainted(kw.value, tainted):
            continue
        if kw.arg is None:                 # **mapping: may hit any named param
            out.update(kw_ok)
            if a.kwarg:
                out.add(a.kwarg.arg)
        elif kw.arg in kw_ok:
            out.add(kw.arg)
        elif a.kwarg:
            out.add(a.kwarg.arg)
    return frozenset(out)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------
def _iter_py_files(root):
    if os.path.isfile(root):
        if root.endswith(".py"):
            yield root, os.path.basename(root)
        return
    for dirpath, dirnames, filenames in os.walk(root):
        # Skip common noise dirs.
        dirnames[:] = [d for d in dirnames
                       if d not in (".git", "__pycache__", "node_modules", ".venv", "venv")]
        for fn in filenames:
            if fn.endswith(".py"):
                full = os.path.join(dirpath, fn)
                yield full, os.path.relpath(full, root)


def _trace_taint(all_funcs, sites):
    """Inter-procedural taint trace from every entry function's parameters.

    ``sites`` maps function id -> list of (call node, sink_id or None,
    [(callee, offset), ...]). Returns sink_id -> best path (tuple of _FuncInfo,
    entry first, sink's enclosing function last).
    """
    summaries = {}   # (function id, tainted params) -> (sink ids, next states)

    def _summary(fi, seed):
        key = (fi.id, seed)
        hit = summaries.get(key)
        if hit is None:
            tainted = _tainted_names(fi.node, seed)
            sink_ids, nxt = [], []
            for call, sink_id, callees in sites.get(fi.id, ()):
                if sink_id is not None and _call_arg_is_tainted(call, tainted):
                    sink_ids.append(sink_id)
                for callee, offset in callees:
                    params = _tainted_callee_params(call, tainted, callee, offset)
                    if params:
                        nxt.append((callee, params))
            hit = summaries[key] = (sink_ids, nxt)
        return hit

    def _rank(path):
        # prefer real handlers, then the longest (outermost) chain; stable tiebreak
        return (path[0].strong_entry, len(path), path[0].id)

    best = {}
    for entry in all_funcs:
        if not entry.is_entry or not entry.args:
            continue
        visited = set()
        stack = [(entry, frozenset(entry.args), (entry,))]
        while stack and len(visited) < _MAX_STATES_PER_ENTRY:
            fi, seed, path = stack.pop()
            if (fi.id, seed) in visited:
                continue  # cycle / already explored with the same taint
            visited.add((fi.id, seed))
            sink_ids, nxt = _summary(fi, seed)
            for sink_id in sink_ids:
                cur = best.get(sink_id)
                if cur is None or _rank(path) > _rank(cur):
                    best[sink_id] = path
            if len(path) >= _MAX_TAINT_DEPTH:
                continue
            for callee, params in nxt:
                if (callee.id, params) not in visited:
                    stack.append((callee, params, path + (callee,)))
    return best


def _where(fi):
    return "{}:{} (line {})".format(fi.relpath, fi.name, fi.line)


def analyze_path(root):
    """Analyse Python source under ``root``; return {"nodes": [...], "edges": [...]}.

    Nodes/edges conform to CONTRACT.md Section 1 and set source_tool "codegraph".
    """
    nodes = []
    edges = []

    all_funcs = []                 # list[_FuncInfo]
    by_id = {}                     # function id -> _FuncInfo
    sources = {}                   # relpath -> source text
    project = _Project()           # project-wide symbol table

    # ---- Pass A: collect every function, emit source_function nodes ----
    for full, relpath in sorted(_iter_py_files(root), key=lambda t: t[1]):
        try:
            with open(full, "r", encoding="utf-8") as fh:
                src = fh.read()
            tree = ast.parse(src, filename=full)
        except (SyntaxError, UnicodeDecodeError, OSError, ValueError):
            continue  # best-effort: skip unparseable files
        sources[relpath] = src
        mod = _ModuleInfo(relpath)
        mod.collect_imports(tree)
        project.add(mod)
        funcs = _collect_functions(tree, relpath, mod)
        for fi in funcs:
            all_funcs.append(fi)
            by_id[fi.id] = fi
            mod.add_function(fi)
            nodes.append({
                "id": fi.id,
                "type": "source_function",
                "label": fi.name,
                "scope": "unknown",
                "props": {
                    "file": fi.relpath,
                    "line": fi.line,
                    "args": fi.args,
                    "is_entry": fi.is_entry,
                },
                "source_tool": SOURCE_TOOL,
            })

    # ---- Pass B: per function, build call edges + detect sinks (defer findings) ----
    calls_adj = {}                 # caller_id -> set(callee_id)   (for reachability)
    sink_records = []              # dicts describing each detected sink
    seen_sink_ids = set()
    seen_edges = set()
    sites = {}                     # function id -> call sites (for the taint trace)

    def _edge(source, target, rel):
        if (source, target, rel) not in seen_edges:
            seen_edges.add((source, target, rel))
            edges.append({"source": source, "target": target, "rel": rel})

    for fi in all_funcs:
        src = sources.get(fi.relpath, "")
        tainted = _tainted_names(fi.node)
        fsites = sites.setdefault(fi.id, [])

        for child in _walk_within_function(fi.node):
            if not isinstance(child, ast.Call):
                continue
            call = child

            # --- call graph: edges to statically resolved callees (any file) ---
            callees = [(c, off) for c, off in project.resolve_call(fi, call)
                       if c.id != fi.id]   # ignore trivial self-recursion edge noise
            for callee, _off in callees:
                _edge(fi.id, callee.id, "calls")
                calls_adj.setdefault(fi.id, set()).add(callee.id)

            # --- sink detection ---
            dotted = _dotted_name(call.func)
            sink = _match_sink(dotted, call, "python")
            if sink is None:
                if callees:
                    fsites.append((call, None, callees))
                continue

            line = getattr(call, "lineno", fi.line)
            sink_id = "sink:{}:{}".format(fi.relpath, line)
            snippet = _snippet(src, call)
            if sink_id not in seen_sink_ids:
                seen_sink_ids.add(sink_id)
                nodes.append({
                    "id": sink_id,
                    "type": "sink",
                    "label": sink["label"],
                    "scope": "unknown",
                    "props": {
                        "cwe": sink["cwe"],
                        "vuln_class": sink["vuln_class"],
                        "snippet": snippet,
                        "label": sink["label"],
                        "file": fi.relpath,
                        "line": line,
                    },
                    "source_tool": SOURCE_TOOL,
                })
            # function reaches the sink
            _edge(fi.id, sink_id, "reaches")
            fsites.append((call, sink_id, callees))

            sink_records.append({
                "func": fi,
                "sink_id": sink_id,
                "line": line,
                "snippet": snippet,
                "sink": sink,
                "tainted": _call_arg_is_tainted(call, tainted),
            })

    # ---- reachability from entry functions over "calls" edges ----
    # (BFS keeping a parent pointer so a call-graph-only path can be reported.)
    reach_parent = {}
    frontier = []
    for fi in sorted(all_funcs, key=lambda f: (not f.strong_entry, f.id)):
        if fi.is_entry:
            reach_parent[fi.id] = None
            frontier.append(fi.id)
    idx = 0
    while idx < len(frontier):
        cur = frontier[idx]
        idx += 1
        for callee in sorted(calls_adj.get(cur, ())):
            if callee not in reach_parent:
                reach_parent[callee] = cur
                frontier.append(callee)

    # ---- inter-procedural (cross-module) taint trace from entry parameters ----
    traced = _trace_taint(all_funcs, sites)

    # ---- Pass C: emit findings for tainted sinks reachable from an entry ----
    seen_finding_ids = set()
    for rec in sink_records:
        fi = rec["func"]
        if not rec["tainted"]:
            continue
        if fi.id not in reach_parent:
            continue
        finding_id = "finding:codegraph:{}:{}".format(fi.relpath, rec["line"])
        if finding_id in seen_finding_ids:
            continue
        seen_finding_ids.add(finding_id)
        sink = rec["sink"]

        path = traced.get(rec["sink_id"])
        if path is not None:
            flow = "param-taint"       # entry parameter traced into the sink args
        else:
            # Sink args derive from this function's own params and the function
            # is reachable from an entry, but no argument flow was traced.
            flow = "call-graph"
            chain, cur = [], fi.id
            while cur is not None:
                chain.append(by_id[cur])
                cur = reach_parent[cur]
            path = tuple(reversed(chain))
        entry = path[0]
        evidence = "{} | entry: {} | path: {} -> sink: {} at {}:{}{}".format(
            rec["snippet"], _where(entry),
            " -> ".join(_where(p) for p in path),
            sink["label"], fi.relpath, rec["line"],
            "" if flow == "param-taint" else " (reachable via call graph; "
                                             "argument flow not traced)")

        nodes.append({
            "id": finding_id,
            "type": "finding",
            "label": "untrusted input reaches {}".format(sink["label"]),
            "scope": "unknown",
            "props": {
                "severity": "high",
                "status": "unconfirmed",
                "cwe": sink["cwe"],
                "vuln_class": sink["vuln_class"],
                "evidence": evidence,
                "file": fi.relpath,
                "line": rec["line"],
                "entry": entry.id,
                "entry_file": entry.relpath,
                "path": [p.id for p in path],
                "cross_file": len(set(p.relpath for p in path)) > 1,
                "flow": flow,
            },
            "source_tool": SOURCE_TOOL,
        })
        edges.append({"source": finding_id, "target": rec["sink_id"], "rel": "affects"})

    return {"nodes": nodes, "edges": edges}
