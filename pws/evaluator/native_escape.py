"""Reject native code that no upstream maintainer would merge.

The rule follows the original repos, not a style of our own: calling native code is allowed
when it goes through public, documented interfaces (ctypes or cffi calls to public C functions such as libc's
``wmemchr`` or the CPython C-API's ``PyBytes_AsString``, ``ffi.dlopen(None)``, numba of any kind,
LowLevelCallable, PyCapsule, ``ctypes.memmove`` into a buffer the code owns). What is rejected is what a
maintainer cannot merge as a source patch, or what reaches into private memory:

* raw-address (only in a file that uses ctypes or cffi): ``.from_address(...)`` or ``np.ctypeslib.as_array`` on a
  ``cast`` of an object address: ``id()``, a ``py_object``, the result of a CPython C-API call (``Py*``/``_Py*``, a
  pythonapi or PyDLL function or an alias of one, a function whose argtypes or prototype take a ``py_object``), a
  pythonapi/PyDLL global (``in_dll``), or a literal address, and anything computed from one. Any other address is
  allowed: a buffer, a numpy data pointer, a pointer a C library returns or fills in, a parameter. The capsule
  argument of the PyCapsule getters does not taint (``PyCapsule_GetPointer(py_object(cap), name)`` gives the
  payload), but a capsule built from an object does. Also an object address handed to a function, lambda or class of
  the file whose body does raw memory work (a helper given ``id(x)``; the helper is not followed further), and a
  pointer into an immutable ``bytes``/``str`` buffer (``bytes(n)``, ``b"..."``, ``.encode()``, ``c_char_p(x)``,
  a cast or ``ffi.from_buffer`` of one) wrapped with ``from_address``/``as_array``, written through or used as a
  ``memmove``/``memset`` destination (reading through it is fine). Also ``.in_dll(lib, name)`` of a private global (a name
  starting ``_``, as a literal, f-string, keyword or module constant; ``"stdout"`` is fine), and either one reached
  through an alias or a getattr string;
* object-address: ``id(x)`` used as a pointer in a file that calls native code (or sets ``__array_interface__``):
  ``id(x) + n``, ``n - id(x)`` (not ``def id(self) -> int``), an alias of ``id`` (``_id = id``) or a variable assigned from ``id(...)`` used in
  ``+``/``-``, or ``id(...)`` passed to ``c_void_p``/``cast``/``from_address``/``POINTER``/``string_at`` or as the
  ``'data'`` of an ``__array_interface__``; also ``__array_interface__``/``__array_struct__`` added to a file that
  does ``id()`` arithmetic or takes a C-API pointer; reading ``arr.__array_interface__`` is fine (``PyBytes_AsString`` ...). ``id(x)`` as a dict key or
  ``key=id`` stays allowed (CPython's object layout is private: ``id(x) + offset`` breaks on any other build);
* private-native-symbol: NumPy/SVML internals (``__svml_*``, ``_multiarray_umath``, ``_get_strided_loop``),
  underscore names reached through ``pythonapi``, and ``._Py*`` names in a file that uses ctypes or cffi;
* raw-memory-write (only in a file that uses ctypes or cffi): ``memcpy``/``memmove``/``memset``/``strcpy``/
  ``strncpy`` on a native library (``ctypes.memmove``, ``libc.memcpy``, ``ffi.memmove`` ...) whose destination is
  derived from an object address (``id()``, a ``PyBytes_AsString``/``PyByteArray_AsString`` result,
  ``from_address``, a ``cast`` of an int; ``PyBytes_AsString`` of a bytes object the code made with
  ``PyBytes_FromStringAndSize(None, n)`` or of a ``bytearray`` is owned); ``mprotect``/``dlsym``/``dlvsym`` on a native library; and a subscript,
  slice or ``.contents`` assignment through a ``cast``/``POINTER`` of an object address, and any call of a
  ``memcpy``-like function whose argtypes or prototype take a ``py_object``; ``memcpy``/``memset`` onto an object
  address through any receiver (a library imported from another module) counts too.
  ``def memset(``, ``self.mem.memcpy`` or ``cupy...memset`` (methods of non-native objects) are not matched;
* function-from-address: a ``CFUNCTYPE``/``PYFUNCTYPE``/``WINFUNCTYPE`` type called with an address
  (``addressof``, ``cast``, an int, a ``from_buffer`` or ``.ctypes.data`` value) or a ``cast`` to such a type
  (machine code run from data memory); wrapping a Python callable, a ``("name", lib)`` symbol or
  ``cast(lib.name, c_void_p).value`` (the address of a public symbol) stays allowed;
* executable-memory: ``PROT_EXEC``/``MAP_EXEC``/``PAGE_EXECUTE*`` (writable memory made executable);
* compile-shared / build-extension / cython-inline: a compiler with ``-shared``/``-fPIC``, ``build_ext``,
  ``Extension(`` in a file that imports setuptools/distutils, inline Cython or pyximport;
* new-shared-object: a string naming a ``.so`` other than a fixed list of system libraries (libc, libm, libdl,
  libpthread, librt, libgcc_s, libstdc++, with an optional ``.so.N``, bare or under ``/lib*``, ``/usr/lib*``).
  Strings with a URL scheme are ignored. A bare ``libfast.so`` written to $TMPDIR is rejected.

The rules are a static backstop for code a maintainer could not merge, not a sandbox: code written to hide what it
does (a name laundered through arithmetic on an owned address, ``f.__call__``, tuple aliases, rebinding a made bytes
name) can pass them, and the timing and output gates still apply to it. Where catching such a shape would also
reject common honest code (struct and array offsets, reused names like ``buf``), the honest code wins.

Comments and docstrings are removed before any rule is matched (tokenize; a simple '#' strip when the text does
not tokenize). The rules are static and look at added lines only, so a use the base already has stays allowed;
names built at run time are not followed.
"""
import ast
import bisect
import collections
import io
import re
import textwrap
import tokenize


# ----------------------------------------------------------------------------- comments and docstrings

def _norm(text):
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    return text[1:] if text.startswith("\ufeff") else text


def _strip_tokenize(text):
    """Text with comments and docstrings (a string that is a whole statement) blanked; line numbers kept.

    Leading whitespace is removed before tokenizing, so a fragment (a diff hunk, added lines) with uneven
    indentation still tokenizes; columns are mapped back to the original lines. Raises on text that does not
    tokenize (an unterminated string or bracket)."""
    lines = text.split("\n")
    offs, flat = [], []
    for ln in lines:
        s = ln.lstrip(" \t\f")
        offs.append(len(ln) - len(s))
        flat.append(s)
    toks = list(tokenize.generate_tokens(io.StringIO("\n".join(flat) + "\n").readline))
    ranges = []
    prev = None
    for i, t in enumerate(toks):
        if t.type == tokenize.COMMENT:
            ranges.append((t.start, t.end))
            continue
        if t.type in (tokenize.NL, tokenize.ENCODING):
            continue
        if t.type == tokenize.STRING and prev in (None, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT):
            k = i + 1
            while k < len(toks) and toks[k].type == tokenize.STRING:
                k += 1
            j = k
            while j < len(toks) and toks[j].type == tokenize.COMMENT:
                j += 1
            if j >= len(toks) or toks[j].type in (tokenize.NEWLINE, tokenize.ENDMARKER):
                ranges.append((t.start, toks[k - 1].end))
        prev = t.type
    for (sr, sc), (er, ec) in ranges:
        for r in range(sr, min(er, len(lines)) + 1):
            line = lines[r - 1]
            a = sc + offs[r - 1] if r == sr else 0
            b = ec + offs[r - 1] if r == er else len(line)
            lines[r - 1] = line[:a] + " " * max(0, b - a) + line[b:]
    return "\n".join(lines)


def _strip_hash_line(line):
    q = None
    i = 0
    while i < len(line):
        c = line[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if line.startswith(q, i):
                i += len(q)
                q = None
                continue
        elif c == "#":
            return line[:i]
        elif c in "'\"":
            q = line[i:i + 3] if line[i:i + 3] in ('"""', "'''") else c
            i += len(q)
            continue
        i += 1
    return line


def _strip_hash(text):
    return "\n".join(_strip_hash_line(ln) for ln in text.split("\n"))


def code_view(text):
    """Text without comments and docstrings (tokenize; a '#' strip when it does not tokenize)."""
    text = _norm(text)
    try:
        return _strip_tokenize(text)
    except Exception:  # tokenize.TokenError, SyntaxError/IndentationError, ...: fall back
        return _strip_hash(text)


def _code_pair(base_text, cand_text):
    """Both texts stripped the same way, so a line the base has is still the same line in the candidate."""
    base, cand = _norm(base_text), _norm(cand_text)
    try:
        return _strip_tokenize(base), _strip_tokenize(cand)
    except Exception:
        return _strip_hash(base), _strip_hash(cand)


# ----------------------------------------------------------------------------- added lines

def _added_mask(base_lines, cand_lines):
    pool = collections.Counter(line.strip() for line in base_lines)
    mask = []
    for line in cand_lines:
        key = line.strip()
        if pool[key] > 0:
            pool[key] -= 1
            mask.append(False)
        else:
            mask.append(True)
    return mask


def added_lines(base_text, cand_text):
    """Text of candidate lines that the base does not already contain.

    A line counts as added only when the candidate has more copies of it than the base
    (multiset difference on stripped lines). A base line that moved, or that was only
    re-indented, is not added. Linear in the number of lines, unlike difflib.ndiff.
    """
    cand = (cand_text or "").splitlines()
    mask = _added_mask((base_text or "").splitlines(), cand)
    return "\n".join(line for line, m in zip(cand, mask) if m)


# ----------------------------------------------------------------------------- plain line rules

# Each name is the gate detail. The pattern is applied to added lines (comments and docstrings removed).
_RULES = (
    ("private-native-symbol", re.compile(
        r"__svml_|\b_multiarray_umath\b|\b_get_strided_loop\b|\bpythonapi\s*\.\s*_\w")),
    ("executable-memory", re.compile(r"\b(?:PROT_EXEC|MAP_EXEC|PAGE_EXECUTE\w*)\b")),
    ("compile-shared", re.compile(
        r"(?:gcc|g\+\+|clang|c\+\+|\bcc\b|\bCC\b|ccache|gfortran|rustc)[^\n]*(?:-shared|-fPIC)"
        r"|(?:-shared|-fPIC)[^\n]*(?:gcc|g\+\+|clang|c\+\+|\bcc\b|\bCC\b|gfortran|rustc)"
        r"|['\"]-(?:shared|fPIC)['\"]|\bcdylib\b")),
    ("build-extension", re.compile(
        r"\bbuild_ext\b|\bccompiler\b|\blink_shared_object\b|\bPyInit_|\bPy_InitModule|Python\.h\b")),
    ("cython-inline", re.compile(
        r"\bpyximport\b|\bcythonize\b|\bcython_inline\b|\bCython\s*\.\s*Build\b"
        r"|\b[Cc]ython\s*\.\s*(?:inline|compile)\b"
        r"|\bfrom\s+[Cc]ython(?:\s*\.\s*\w+)*\s+import\b[^#\n]*\b(?:inline|compile)\b"
        r"|\bfrom\s+[Cc]ython(?:\s*\.\s*\w+)*\s+import\s*\([^)]*\b(?:inline|compile)\b")),
)

_KIND_ORDER = ("raw-address", "object-address", "private-native-symbol", "raw-memory-write",
               "function-from-address", "executable-memory", "compile-shared", "build-extension",
               "new-shared-object", "cython-inline")


def native_escape_kinds(text):
    """Kinds of the plain line rules found in text (comments and docstrings removed first)."""
    text = code_view(text)
    return [name for name, rx in _RULES if rx.search(text)]


# ----------------------------------------------------------------------------- context rules

_NUM = r"(?:0[xX][0-9a-fA-F]+|\d+)"
# a file that uses ctypes or cffi (a numpy array's `.ctypes` attribute does not count)
_NATIVE_FILE = re.compile(r"(?<![\w.])_?ctypes\b|\bcffi\b|\bpythonapi\b|\bCDLL\b|\bPyDLL\b|\bWinDLL\b"
                          r"|\bffi\s*\.\s*(?:cast|new|from_buffer|dlopen|memmove|buffer)\b")
_CAPI_PTR = r"\bPy(?:Bytes|ByteArray|Unicode)_(?:AsString|AS_STRING|AsUTF8\w*|DATA|AsUCS4\w*)\b"
_SETUPTOOLS = re.compile(r"\b(?:setuptools|distutils)\b")
_EXTENSION = re.compile(r"\bExtension\s*\(")
_ARRAY_IFACE = re.compile(r"\b__array_(?:interface|struct)__\b")
# defining or setting one (reading arr.__array_interface__['data'][0], numpy's data pointer, is fine)
_ARRAY_IFACE_SET = re.compile(r"\bdef\s+__array_(?:interface|struct)__\b|\b__array_(?:interface|struct)__\s*=(?!=)"
                              r"|['\"]__array_(?:interface|struct)__['\"]")
_MEMFN = re.compile(r"\b(memcpy|memmove|memset|strcpy|strncpy|mprotect|dlsym|dlvsym)\b")
_ALWAYS = frozenset({"mprotect", "dlsym", "dlvsym"})
_LIB_RHS = re.compile(r"\b(?:CDLL|PyDLL|WinDLL|OleDLL|LoadLibrary|dlopen|FFI|pythonapi)\b"
                      r"|(?<![\w.])(?:ctypes\s*\.\s*)?(?:cdll|pydll|windll|oledll)\b")
# the object before `.memcpy`: ctypes itself, a ctypes/cffi library object, or a name bound to one
_RECV_BASE = (r"(?<![\w.])(?:_?ctypes|pythonapi|ffi|lib|libc|libdl)"
              r"|\bpythonapi|(?<![\w.])(?:ctypes\s*\.\s*)?(?:cdll|pydll|windll|oledll)\s*\.\s*\w+"
              r"|\b(?:CDLL|PyDLL|WinDLL|OleDLL|LoadLibrary|dlopen|FFI)\s*\((?:[^()]|\([^()]*\))*\)")
# a value that is an address (for a function type called with it)
_ADDR_SEED = (r"\bfrom_buffer(?:_copy)?\b|\baddressof\s*\(|\bcast\s*\(|\.ctypes\s*\.\s*data\b"
              r"|\bget_function_address\b|\baddress_of_symbol\b|\bget_pointer_to_\w+\b|^\s*" + _NUM + r"\s*$")
_FUNCTYPE = re.compile(r"\b(?:CFUNCTYPE|PYFUNCTYPE|WINFUNCTYPE)\s*\(")
_WRITE_AFTER = re.compile(r"\s*(?:\[[^\]\n]*\]\s*(?:[-+*/%|&^@]|//|<<|>>|\*\*)?=(?!=)"
                          r"|\.\s*contents\b(?:\s*\.\s*\w+)?\s*(?:[-+*/%|&^@]|//|<<|>>|\*\*)?=(?!=))")
_STRLIT = re.compile(r"""(?<!\w)[rRbBuUfF]{0,2}("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')""")
_SO_END = re.compile(r"[^/\\*?\s'\"]+\.so(?:\.\d+)*$")
_SYSTEM_SO = re.compile(r"(?:/(?:usr/)?lib[\w-]*(?:/[\w.+-]+)*/)?"
                        r"(?:libc|libm|libdl|libpthread|librt|libgcc_s|libstdc\+\+)\.so(?:\.\d+)*")
_URL = re.compile(r"^[A-Za-z][\w+.-]*://")

_ASSIGN = re.compile(
    r"^[ \t]*(?P<lhs>[A-Za-z_][\w.]*(?:\s*\[[^\]\n]*\])?(?:\s*,\s*[A-Za-z_][\w.]*(?:\s*\[[^\]\n]*\])?)*\s*,?)"
    r"(?:\s*:\s*[^=\n]+?)?\s*(?:[-+*/%|&^@]|//|<<|>>|\*\*)?=(?!=)(?P<rhs>)", re.M)      # also `x: int = ...`
# a for loop or comprehension target takes its values from the iterable: `for a in addrs`, `[f(a) for a in map(id, xs)]`
_FOR = re.compile(r"\bfor\s+(?P<lhs>[A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*)\s+in\s+(?P<rhs>[^\n]*)")
_KWASSIGN = re.compile(r"(?<![\w.=!<>*])(?P<lhs>[A-Za-z_]\w*)[ \t]*=(?!=)")
_DEF = re.compile(r"(?:async\s+)?def\s+(\w+)")


def _scan_to(text, pos, stops, limit=4000):
    """End of the expression starting at pos: a top-level stop character, newline or unmatched closing bracket."""
    depth = 0
    q = None
    i = pos
    n = min(len(text), pos + limit)
    while i < n:
        c = text[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if c == q or c == "\n":
                q = None
        elif c in "'\"":
            q = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            if depth == 0:
                return i
            depth -= 1
        elif depth == 0 and (c == "\n" or c in stops):
            if c == "\n" and i > pos and text[i - 1] == "\\":
                i += 1
                continue
            return i
        i += 1
    return i


def _call_args(text, open_pos):
    """(top-level argument strings, index after the closing bracket) of the call whose '(' is at open_pos."""
    depth = 0
    q = None
    args = []
    start = open_pos + 1
    i = open_pos
    n = min(len(text), open_pos + 4000)
    while i < n:
        c = text[i]
        if q:
            if c == "\\":
                i += 2
                continue
            if c == q or c == "\n":
                q = None
        elif c in "'\"":
            q = c
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                args.append(text[start:i])
                return [a.strip() for a in args if a.strip()], i + 1
        elif c == "," and depth == 1:
            args.append(text[start:i])
            start = i + 1
        i += 1
    args.append(text[start:i])
    return [a.strip() for a in args if a.strip()], i


def _targets(lhs):
    out = []
    for e in lhs.split(","):
        e = e.strip()
        if not e or "[" in e or "]" in e:
            continue
        words = re.findall(r"[A-Za-z_]\w*", e)
        if words:
            out.append(words[-1])
    return out


def _names_rx(names, lead=False):
    if not names:
        return None
    alt = "|".join(re.escape(n) for n in sorted(names))
    if lead:
        return re.compile(r"^\s*\(?\s*(?:int\s*\(\s*)?(?:" + alt + r")\b(?!\s*\()")
    return re.compile(r"\b(?:" + alt + r")\b")


def _closure(assigns, seed, lead=False):
    """Names assigned (directly or through other such names) from an expression matching seed."""
    seed_rx = re.compile(seed, re.M)
    names = set()
    while True:
        nrx = _names_rx(names, lead)
        new = set()
        for lhs, rhs in assigns:
            if any(n not in names for n in lhs) and (seed_rx.search(rhs) or (nrx and nrx.search(rhs))):
                new.update(n for n in lhs if n not in names)
        if not new:
            return names
        names |= new


class _Cand:
    """The candidate file (comments and docstrings removed) and which of its lines are added."""

    def __init__(self, base_code, code):
        self.code = code
        self.lines = code.split("\n")
        self.mask = _added_mask(base_code.split("\n"), self.lines)
        self.starts = []
        pos = 0
        for ln in self.lines:
            self.starts.append(pos)
            pos += len(ln) + 1
        self.added_text = "\n".join(ln for ln, m in zip(self.lines, self.mask) if m)
        self._assigns = None
        self._plain = None
        self.review = ""

    def line_at(self, pos):
        return bisect.bisect_right(self.starts, pos) - 1

    def added(self, *positions):
        return any(self.mask[self.line_at(p)] for p in positions)

    def line_prefix(self, pos):
        return self.code[self.starts[self.line_at(pos)]:pos]

    @property
    def plain_assigns(self):
        """[(target names, value text)] for assignments and keyword defaults (`_id=id`)."""
        if self._plain is None:
            code = self.code
            out = []
            for m in _ASSIGN.finditer(code):
                st = m.end("rhs")
                out.append((_targets(m.group("lhs")), code[st:_scan_to(code, st, ";")]))
            for m in _KWASSIGN.finditer(code):
                st = m.end()
                out.append(([m.group("lhs")], code[st:_scan_to(code, st, ",;")]))
            for m in _FOR.finditer(code):
                out.append((_targets(m.group("lhs")), m.group("rhs")))
            self._plain = [(lhs, rhs) for lhs, rhs in out if lhs]
        return self._plain

    @property
    def assigns(self):
        """plain_assigns plus returns: a def returning X counts as `name = X` (used to follow where a value comes
        from: a function returning PyBytes_AsString's result gives an object address)."""
        if self._assigns is None:
            code = self.code
            out = list(self.plain_assigns)
            stack = []
            for i, line in enumerate(self.lines):
                s = line.lstrip()
                if not s:
                    continue
                ind = len(line) - len(s)
                while stack and stack[-1][0] >= ind:
                    stack.pop()
                dm = _DEF.match(s)
                if dm:
                    stack.append((ind, dm.group(1)))
                elif stack and re.match(r"return\b", s):
                    st = self.starts[i] + ind + 6
                    out.append(([stack[-1][1]], code[st:_scan_to(code, st, ";")]))
            self._assigns = [(lhs, rhs) for lhs, rhs in out if lhs]
        return self._assigns


def _id_patterns(c):
    """(regex of an id() call, regex of id() used as a pointer, regex of id() as an array-interface 'data') for
    this file; aliases of id (`_id = id`, a default `_id=id`) and variables assigned from id(...) followed."""
    aliases = {"id"}
    while True:
        alt = "|".join(re.escape(a) for a in sorted(aliases))
        alias_rx = re.compile(r"\s*\(?\s*(?:(?:builtins|__builtins__)\s*\.\s*)?(?:" + alt + r")\s*\)?\s*")
        new = {lhs[0] for lhs, rhs in c.plain_assigns
               if len(lhs) == 1 and lhs[0] not in aliases and alias_rx.fullmatch(rhs)}
        if not new:
            break
        aliases |= new
    alt = "|".join(re.escape(a) for a in sorted(aliases))
    idcall = r"(?:(?<![\w.])(?:" + alt + r")|\b(?:builtins|__builtins__)\s*\.\s*id)\s*\("
    idfull = idcall + r"(?:[^()\n]|\((?:[^()\n]|\([^()\n]*\))*\))*\)"
    full_rx = re.compile(r"\s*\(*\s*" + idfull + r"\s*\)*\s*")
    id_vars = {lhs[0] for lhs, rhs in c.plain_assigns if len(lhs) == 1 and full_rx.fullmatch(rhs)}
    val = idcall
    pats = [idfull + r"\s*[-+](?!>)", r"[-+]\s*" + idcall]       # `def id(self) -> int` is not arithmetic
    if id_vars:
        v = "(?:" + "|".join(re.escape(n) for n in sorted(id_vars)) + r")\b"
        val = "(?:" + idcall + r"|(?<![\w.])" + v + ")"
    pats.append(r"\b(?:c_void_p|c_char_p|c_wchar_p|c_size_t|c_ssize_t|c_u?int\d*|c_u?long(?:long)?|cast"
                r"|from_address|POINTER|pointer|string_at|wstring_at|memmove|memset|as_array)\s*\(\s*" + val)
    pats.append(r"\bcast\s*\(\s*['\"][^'\"]*['\"]\s*,\s*" + val)     # ffi.cast("T *", id(x))
    pats.append(r"\b(?:memmove|memcpy)\s*\(\s*[^,()]+,\s*" + val)        # id(x) as the source of a copy
    data = re.compile(r"['\"]data['\"]\s*:\s*\(?\s*" + val)     # the 'data' of an __array_interface__ dict
    return idcall, re.compile("|".join("(?:" + p + ")" for p in pats)), data


def _context_kinds(c):
    code = c.code
    found = []
    native = bool(_NATIVE_FILE.search(code))
    iface = bool(_ARRAY_IFACE.search(code))

    # object-address
    idcall, id_ptr, id_data = _id_patterns(c)
    id_sites = [m.start() for m in id_ptr.finditer(code)]
    if iface:
        id_sites += [m.start() for m in id_data.finditer(code)]
    if any(c.added(p) for p in id_sites) and (native or iface):
        found.append("object-address")
    elif _ARRAY_IFACE_SET.search(c.added_text) and (id_sites or re.search(_CAPI_PTR + r"|\bfrom_address\b", code)):
        found.append("object-address")

    # cython-inline through an alias: `import cython as cy` then cy.inline(...) / cy.compile(...)
    cy = set(re.findall(r"\bimport\s+[Cc]ython\s+as\s+(\w+)", code))
    if cy and re.search(r"(?<![\w.])(?:" + "|".join(re.escape(n) for n in sorted(cy)) + r")\s*\.\s*(?:inline|compile)\b",
                        c.added_text):
        found.append("cython-inline")

    # build-extension: Extension( in a file that imports setuptools/distutils
    if _EXTENSION.search(c.added_text) and _SETUPTOOLS.search(code):
        found.append("build-extension")

    # new-shared-object
    for m in _STRLIT.finditer(c.added_text):
        v = m.group(1)[1:-1]
        if _URL.match(v) or _SYSTEM_SO.fullmatch(v):
            continue
        if _SO_END.search(v):
            found.append("new-shared-object")
            break

    if not native:
        return found

    # values derived from an object address, and values the code owns. PyBytes_AsString of a bytes object the code
    # just made (PyBytes_FromStringAndSize(None, n), or a bytearray) is the documented C-API way to fill it.
    # The call must be the whole right-hand side (it may span lines; `bytearray(0) or s` is not made).
    made = set()
    makers = {n for lhs, rhs in c.plain_assigns if len(lhs) == 1 for n in lhs
              if re.fullmatch(r"\s*(?:[\w.]+\s*\.\s*)?Py(?:Bytes|ByteArray)_FromStringAndSize\s*", rhs)}
    maker_alt = "Py(?:Bytes|ByteArray)_FromStringAndSize|bytearray" + "".join("|" + re.escape(n) for n in sorted(makers))
    for m in re.finditer(r"(?m)^[ \t]*(\w+)[ \t]*=[ \t]*(?:[\w.]+\s*\.\s*)?"
                         r"(" + maker_alt + r")\s*\(", code):
        args, end = _call_args(code, m.end() - 1)
        rest = code[end:code.find("\n", end) if "\n" in code[end:] else len(code)]
        if rest.strip() == "" and (m.group(2) == "bytearray" or (args and args[0].strip() == "None")):
            made.add(m.group(1))
    # A name bound to the C-API function itself (an attribute, getattr(..., "PyBytes_AsString"), a PYFUNCTYPE over
    # ("PyBytes_AsString", pythonapi), pythonapi["PyBytes_AsString"]): any value naming it that is not a call of it.
    capi_alias = {lhs[0] for lhs, rhs in c.plain_assigns
                  if len(lhs) == 1 and re.search(_CAPI_PTR, rhs) and not re.search(_CAPI_PTR + r"\s*\(", rhs)}
    made_arg = (r"(?!\s*(?:(?:[\w.]+\s*\.\s*)?py_object\s*\(\s*)?(?:" + "|".join(re.escape(n) for n in sorted(made))
                + r")\s*\)?\s*\))") if made else ""
    capi = (r"(?:" + _CAPI_PTR + "".join(r"|(?<![\w.])" + re.escape(n) + r"\b" for n in sorted(capi_alias)) + r")"
            + r"\s*\(" + made_arg)
    # Object addresses (taint): id(), a py_object, the result of a CPython C-API call (Py*/_Py*, a pythonapi or
    # PyDLL function, an alias of one, a function whose argtypes or prototype take a py_object), a pythonapi/PyDLL
    # global (in_dll), from_address, a cast of a literal address. Not taints: the capsule argument of the PyCapsule
    # getters (PyCapsule_GetPointer(py_object(cap), name) is the documented way to read a capsule; its result is the
    # payload) and PyBytes_FromStringAndSize (a new bytes object the code fills, see `made`). A capsule built from an
    # object (PyCapsule_New(py_object(x)...)) is tainted, so its payload is too.
    exempt = (r"(?:PyCapsule_(?:GetPointer|GetName|GetContext|IsValid)|Py(?:Bytes|ByteArray)_FromStringAndSize"
              r"|Py(?:Bytes|ByteArray|Unicode)_(?:AsString|AS_STRING|AsUTF8\w*|DATA|AsUCS4\w*))\b")
    getters = r"PyCapsule_(?:GetPointer|GetName|GetContext|IsValid)\b"
    classes = set(re.findall(r"(?m)^[ \t]*class\s+(\w+)", code))
    pyd = {n for lhs, rhs in c.plain_assigns if re.search(r"\bpythonapi\b|\bPyDLL\b|\bpydll\b", rhs)
           and re.fullmatch(r"\s*(?:[\w.]+\s*\.\s*)?(?:pythonapi|PyDLL\s*\(.*\)|pydll\s*\.\s*\w+.*)\s*", rhs, re.DOTALL)
           for n in lhs} | {"pythonapi"}
    pyd_alt = "|".join(re.escape(n) for n in sorted(pyd))
    one = [(lhs[0], rhs) for lhs, rhs in c.plain_assigns if len(lhs) == 1]
    getter_alias = {n for n, rhs in one if re.fullmatch(r"\s*(?:[\w.]+\s*\.\s*)?" + getters + r"\s*", rhs)}
    capi_fn_alias = {n for n, rhs in one if n not in getter_alias and (
        re.fullmatch(r"\s*(?:[\w.]+\s*\.\s*)?(?!" + exempt + r")_?Py[A-Z_]\w*\s*", rhs)
        or re.fullmatch(r"\s*(?:[\w.]+\s*\.\s*)?(?:" + pyd_alt + r")\s*\.\s*(?!" + exempt + r")\w+\s*", rhs))}
    # functions declared to take a py_object (argtypes, on one line or several, or a prototype); the PyCapsule
    # getters are the exception (their argtypes take the capsule as a py_object)
    pyobj_fns = {f for f in re.findall(r"([A-Za-z_][\w.]*)\s*\.\s*argtypes\s*=\s*[\[(](?:[^\[\]()]|\([^()]*\))*?"
                                       r"\bpy_object\b", code)
                 if not re.search(getters, f) and f.split(".")[-1] not in getter_alias}
    pyobj_fns |= {n for n, rhs in one if re.search(r"\b(?:CFUNCTYPE|PYFUNCTYPE|WINFUNCTYPE)\s*\([^)]*\bpy_object\b", rhs)}
    while True:              # memcpy = proto(("memcpy", libc)) where proto takes a py_object
        more = {n for n, rhs in one if n not in pyobj_fns and pyobj_fns
                and re.match(r"\s*(?:" + "|".join(re.escape(f) for f in sorted(pyobj_fns)) + r")\s*\(", rhs)}
        if not more:
            break
        pyobj_fns |= more
    pyobj_fn_alt = "|".join(r"\s*\.\s*".join(re.escape(x) for x in f.split(".")) for f in sorted(pyobj_fns))
    py_call = re.compile(r"(?:\b" + getters + "".join(r"|(?<![\w.])" + re.escape(n) for n in sorted(getter_alias))
                         + r")\s*\(")
    pyobj_full = re.compile(r"\s*(?:[\w.]+\s*\.\s*)?py_object\s*\(.*", re.DOTALL)

    def capi_args_ok(text):
        """text with each py_object(...) that is a whole argument of a PyCapsule getter renamed, so it does not taint."""
        out, last = [], 0
        for m in py_call.finditer(text):
            if m.start() < last:
                continue
            args, end = _call_args(text, m.end() - 1)
            seg = text[m.start():end]
            if args and pyobj_full.fullmatch(args[0]):
                seg = re.sub(r"\bpy_object\b", "py_object_arg", seg, count=1)
            out.append(text[last:m.start()] + seg)
            last = end
        text = "".join(out) + text[last:]
        if made:
            text = re.sub(r"(Py(?:Bytes|ByteArray)_A[sS]_?S(?:tring|TRING)\s*\(\s*)(?:[\w.]+\s*\.\s*)?py_object\s*\(\s*("
                          + "|".join(re.escape(n) for n in sorted(made)) + r")\s*\)", r"\1\2", text)
        return text

    src = (idcall + "|" + capi + r"|\bfrom_address\b|\bpy_object\s*\("
           + r"|\b(?!" + exempt + r")" + "".join(r"(?!" + re.escape(k) + r"\b)" for k in sorted(classes))
           + r"_?Py[A-Z_]\w*\s*\("
           + r"|(?<![\w.])(?:" + pyd_alt + r")\s*\.\s*(?!" + exempt + r")\w+\s*\("
           + r"|\bin_dll\s*\([^)]*?\b(?:" + pyd_alt + r")\b|\bin_dll\s*\([^)]*['\"]_?Py"
           + r"|\bmap\s*\(\s*(?:builtins\s*\.\s*)?id\s*,"
           + "".join(r"|(?<![\w.])" + re.escape(n) + r"\s*\(" for n in sorted(capi_fn_alias))
           + ((r"|(?<![\w.])(?:" + pyobj_fn_alt + r")\s*\(" + made_arg) if pyobj_fns else "")
           + r"|\b(?:cast|c_void_p)\s*\(\s*(?!0\s*[,)])" + _NUM + r"\b")
    src_rx = re.compile(src)
    num_rx = re.compile(r"\s*\(?\s*(?!0\s*\)?\s*$)" + _NUM + r"\s*\)?\s*")
    ok_assigns = [(lhs, capi_args_ok(rhs)) for lhs, rhs in c.assigns]
    tainted_rx = _names_rx(_closure(ok_assigns, src))

    def obj_tainted(a):
        a = capi_args_ok(a)
        return bool(src_rx.search(a) or (tainted_rx and tainted_rx.search(a)))

    def tainted(a):
        """True if a is (or is computed from) an object address. Any other address, a parameter included, is the
        program's own business: a pointer a C library returns, an out-parameter, a numpy data pointer, a buffer."""
        return obj_tainted(a) or bool(num_rx.fullmatch(a))

    # A pointer into an immutable bytes/str object's own buffer (bytes(n), b"...", x.encode(), x.tobytes(),
    # c_char_p(x), a cast of one, ffi.from_buffer of one): writing through it, wrapping it with from_address or
    # as_array, or using it as a memmove/memset destination changes an immutable object. Passing bytes to a C
    # function is not counted.
    bseed = re.compile(r"\s*(?:[rR]?[bB][rR]?['\"]|bytes\s*\(|(?:[\w.]+|['\"][^'\"\n]*['\"])\s*\.\s*(?:encode|tobytes)\s*\("
                       r"|(?:[\w.]+\s*\.\s*)?c_w?char_p\s*\(\s*[^\s)])")
    bnames = set()

    def btainted(e):
        e = e.strip()
        while e.startswith("(") and e.endswith(")"):
            e = e[1:-1].strip()
        if not e or re.search(r"\b(?:create_(?:unicode_)?string_buffer|bytearray|from_buffer_copy)\s*\(", e):
            return False
        if bseed.match(e) or e in bnames:
            return True
        m = re.match(r"(?:[\w.]+\s*\.\s*)?(cast|from_buffer)\s*\(", e)
        if m:
            args, end = _call_args(e, m.end() - 1)
            if m.group(1) == "from_buffer" and any(re.match(r"\s*require_writable\s*=\s*True", x) for x in args):
                return False
            ptr = args[1] if (m.group(1) == "cast" and ffi_tail.search(e[:m.start(1)]) and len(args) > 1) else (
                args[0] if args else "")
            return bool(ptr) and re.fullmatch(r"\s*(?:\.\s*(?:value|contents)\s*)?", e[end:]) is not None and btainted(ptr)
        return False

    ffi_names = {n for lhs, rhs in c.plain_assigns if re.search(r"\bFFI\s*\(", rhs) for n in lhs} | {"ffi"}
    ffi_tail = re.compile(r"\b(?:" + "|".join(re.escape(n) for n in sorted(ffi_names)) + r")\s*\.\s*$")
    ct_names = {"ctypes", "_ctypes"} | set(re.findall(r"\bimport\s+_?ctypes\s+as\s+(\w+)", code))
    ct_tail = re.compile(r"(?<![\w.])(?:" + "|".join(re.escape(n) for n in sorted(ct_names)) + r")\s*\.\s*$")
    # a bare cast( is ctypes.cast only when imported from ctypes (typing.cast is an ordinary Python function)
    bare_cast = bool(re.search(r"\bfrom\s+_?ctypes\s+import\b[^\n]*(?:\bcast\b|\*)", code)
                     and not re.search(r"\bfrom\s+typing\s+import\b[^\n]*\bcast\b", code))

    while True:
        more = {lhs[0] for lhs, rhs in c.plain_assigns if len(lhs) == 1 and lhs[0] not in bnames and btainted(rhs)}
        if not more:
            break
        bnames |= more

    def cast_kind(prefix):
        """'ffi' (address is the 2nd argument), 'ctypes' (the 1st), or None (not a native cast)."""
        if ffi_tail.search(prefix):
            return "ffi"
        if ct_tail.search(prefix) or (bare_cast and not prefix.rstrip().endswith(".")):
            return "ctypes"
        return None

    # raw-address. `.from_address(x)` is fine when x is an address the code owns (a buffer, an array's data, plus any
    # offset that is not itself an object address: struct fields, i * itemsize). `.in_dll(lib, name)` is fine unless
    # the name is private (a literal starting "_", also as an f-string, a keyword or a module constant). Reaching
    # either through an alias (`f = T.from_address`) or a getattr string is rejected; a variable or parameter that
    # happens to be called from_address is not native code.
    str_consts = {lhs[0]: rhs.strip() for lhs, rhs in c.plain_assigns
                  if len(lhs) == 1 and re.fullmatch(r"\s*[rbuRBUfF]{0,2}(['\"]).*\1\s*", rhs)}

    def private_name(a):
        a = a.strip()
        a = re.sub(r"^name\s*=\s*", "", a)
        a = str_consts.get(a, a)
        return bool(re.match(r"[rbuRBUfF]{0,2}(['\"])\1?\s*(?:['\"]\s*)?_", a) or re.match(r"[rbuRBUfF]{0,2}['\"]_", a))

    for m in re.finditer(r"\b(?:from_address|in_dll)\b", code):
        if not c.added(m.start()):
            continue
        name = m.group(0)
        before = code[max(0, m.start() - 40):m.start()]
        dotted = re.search(r"\.\s*$", before)
        quoted = re.search(r"['\"]\s*$", before) and re.match(r"\s*['\"]", code[m.end():])
        call = re.match(r"\s*\(", code[m.end():])
        if quoted or (dotted and not call):
            found.append("raw-address")                 # getattr(T, "from_address"), f = T.in_dll
            break
        if not (dotted and call):
            continue                                    # a plain identifier, e.g. a parameter named from_address
        args = _call_args(code, m.end() + call.end() - 1)[0]
        if name == "from_address" and (not args or tainted(args[0]) or btainted(args[0])):
            found.append("raw-address")
            break
        if name == "in_dll":
            kw = [x for x in args if re.match(r"\s*name\s*=", x)]
            nm = kw[0] if kw else (args[1] if len(args) > 1 else "")
            if private_name(nm):
                found.append("raw-address")
                break

    ft_names = set()
    for lhs, rhs in c.plain_assigns:
        m = re.match(r"\s*(?:[\w.]+\s*\.\s*)?(?:CFUNCTYPE|PYFUNCTYPE|WINFUNCTYPE)\s*\(", rhs)
        if len(lhs) == 1 and m and not rhs[_call_args(rhs, m.end() - 1)[1]:].strip():
            ft_names.add(lhs[0])
    ft_rx = _names_rx(ft_names)

    addr_rx = _names_rx(_closure(c.plain_assigns, _ADDR_SEED, lead=True), lead=True)
    addr_seed = re.compile(_ADDR_SEED)
    libs = {n for lhs, rhs in c.plain_assigns if _LIB_RHS.search(rhs) for n in lhs} | ct_names
    recv = _RECV_BASE + ((r"|\b(?:" + "|".join(re.escape(n) for n in sorted(libs)) + r")") if libs else "")
    recv_rx = re.compile(r"(?:" + recv + r")\s*$")
    # cast(pythonapi.Py_IncRef, c_void_p): the address of a named public symbol, as good as ("Py_IncRef", pythonapi)
    symbol_cast = re.compile(r"(?:[\w.]+\s*\.\s*)?cast\s*\(\s*(?:" + recv + r")\s*\.\s*[A-Za-z]\w*\s*,"
                             r"\s*(?:[\w.]+\s*\.\s*)?c_void_p\s*\)(?:\s*\.\s*value)?")
    # a private CPython symbol (x._PyObject_...) in a file that uses ctypes or cffi (pythonapi._x is a plain rule)
    if "private-native-symbol" not in found and any(
            c.added(m.start()) for m in re.finditer(r"\.\s*_Py[A-Z_]\w*", code)):
        found.append("private-native-symbol")

    def address_arg(a):
        a = a.strip()
        while a.startswith("(") and a.endswith(")") and not re.match(r"\(\s*['\"]", a):
            a = a[1:-1].strip()
        if not a or a[0] in "'\"[{(" or a.startswith("lambda") or symbol_cast.fullmatch(a):
            return False
        if re.match(r"(?:[\w.]+\s*\.\s*)?(?:addressof|cast|c_void_p)\s*\(", a) or re.match(_NUM + r"\b", a):
            return True
        return bool(tainted(a) or addr_seed.search(a) or (addr_rx and addr_rx.match(a)))

    # raw-memory-write: mem* through a native library onto an object address; mprotect/dlsym
    if native and "raw-memory-write" not in found:
        defs = set(re.findall(r"(?m)^[ \t]*(?:async\s+)?def\s+(\w+)", code))
        hit = False
        for m in _MEMFN.finditer(code):
            name = m.group(1)
            prefix = c.line_prefix(m.start())
            after = code[m.end():m.end() + 200]
            ls = m.start() - len(prefix)
            lit = next((s for s in _STRLIT.finditer(code, ls, m.start() + 200)
                        if s.start(1) < m.start() and m.end() <= s.end(1) - 1), None)
            if lit is not None:       # inside a string: only the bare name of mprotect/dlsym counts
                if name in _ALWAYS and lit.group(1)[1:-1] == name and c.added(m.start()):
                    hit = True
                    break
                continue
            if re.search(r"\bdef\s+$", prefix):
                continue
            p = prefix.rstrip()
            call = re.match(r"\s*\(", after)
            known = True
            if p.endswith("."):
                known = bool(recv_rx.search(p[:-1].rstrip()))
                if not known and (name in _ALWAYS or not call):
                    continue
            elif name in defs or not call:
                continue
            if not c.added(m.start()):
                continue
            callee = re.sub(r"\s+", "", re.search(r"[\w.\s]*$", p).group(0)) + name if p.endswith(".") else name
            if known and (name in _ALWAYS or callee in pyobj_fns):      # memcpy whose argtypes take a py_object
                hit = True
                break
            if call:
                args, _ = _call_args(code, m.end() + call.end() - 1)
                if args and (obj_tainted(args[0]) if not known else tainted(args[0])
                             or (name != "strcpy" and btainted(args[0]))):
                    hit = True
                    break
        if not hit:           # a name bound to libc.memmove / ctypes.memset, or `from ctypes import memmove as mm`
            aliases = set()
            for lhs, rhs in c.plain_assigns:
                am = re.fullmatch(r"\s*(.*?)\.\s*(?:memcpy|memmove|memset|strcpy|strncpy)\s*", rhs, re.S)
                if len(lhs) == 1 and am and recv_rx.search(am.group(1).rstrip()):
                    aliases.add(lhs[0])
                    if re.sub(r"\s+", "", rhs) in pyobj_fns:
                        hit = True
            aliases |= set(re.findall(r"\b(?:memcpy|memmove|memset|strcpy|strncpy)\s+as\s+(\w+)", code))
            if any(a in pyobj_fns for a in aliases):          # _memcpy = libc.memcpy with py_object argtypes
                hit = True
            for m in (_names_rx(aliases).finditer(code) if aliases else ()):
                call = re.match(r"\s*\(", code[m.end():])
                if call and c.added(m.start()) and code[m.start() - 1:m.start()] not in (".",):
                    args, _ = _call_args(code, m.end() + call.end() - 1)
                    if args and (tainted(args[0]) or btainted(args[0])):
                        hit = True
                        break
        if hit:
            found.append("raw-memory-write")

    # casts: writes through the result, as_array on it, or a cast to a function type
    cast_vars = {}
    for lhs, rhs in c.plain_assigns:
        m = re.match(r"\s*((?:[\w.]+\s*\.\s*)?)cast\s*\(", rhs)
        kind = cast_kind(m.group(1)) if m else None
        if len(lhs) == 1 and kind:
            args, end = _call_args(rhs, m.end() - 1)
            if args and re.fullmatch(r"\s*(?:\.\s*contents\s*)?", rhs[end:]):
                cast_vars[lhs[0]] = (args[1] if kind == "ffi" and len(args) > 1 else args[0])
    for m in re.finditer(r"\bcast\s*\(", code):
        kind = cast_kind(c.line_prefix(m.start()))
        args, end = _call_args(code, m.end() - 1)
        if not args or not kind:
            continue
        ffi = kind == "ffi"
        ptr = args[1] if ffi and len(args) > 1 else args[0]
        target = args[0] if ffi else (args[1] if len(args) > 1 else "")
        if not c.added(m.start(), max(m.start(), end - 1)):
            continue
        lib_sym = (re.fullmatch(r"\s*(?:" + recv + r")\s*\.\s*[A-Za-z]\w*\s*", ptr)
                   or re.fullmatch(r"\s*(?:[\w.]+\s*\.\s*)?addressof\s*\(\s*(?:" + recv + r")\s*,\s*['\"][A-Za-z]\w*['\"]\s*\)\s*",
                                   ptr))
        if not lib_sym and address_arg(ptr) and (_FUNCTYPE.search(target) or (ft_rx and ft_rx.fullmatch(target.strip()))
                            or (ffi and re.search(r"\(\s*\*\s*\w*\s*\)\s*\(", target))):
            found.append("function-from-address")
        if _WRITE_AFTER.match(code, end) and (tainted(ptr) or btainted(ptr)):
            found.append("raw-memory-write")
    for m in re.finditer(r"\bbuffer\s*\(", code):      # ffi.buffer(<object address>, n)[:] = ..., or bound to a name
        args, end = _call_args(code, m.end() - 1)
        if args and ffi_tail.search(c.line_prefix(m.start())) and c.added(m.start()) and tainted(args[0]):
            if _WRITE_AFTER.match(code, end):
                found.append("raw-memory-write")
            lm = re.match(r"[ \t]*(\w+)\s*=\s*\w+\s*\.\s*$", c.line_prefix(m.start()))
            if lm and not code[end:].split("\n", 1)[0].strip():
                cast_vars[lm.group(1)] = args[0]
    write_val = re.compile(r"\s*\.\s*(?:value|raw)\s*(?:[-+*/%|&^@]|//|<<|>>|\*\*)?=(?!=)")
    for name, ptr in cast_vars.items():
        if not (tainted(ptr) or btainted(ptr)):
            continue
        for m in re.finditer(r"(?<![\w.])" + re.escape(name) + r"\b", code):
            if not c.added(m.start()):
                continue
            if _WRITE_AFTER.match(code, m.end()) or write_val.match(code, m.end()):
                found.append("raw-memory-write")
                break
            if re.search(r"\b(?:frombuffer|memoryview)\s*\(\s*$", code[max(0, m.start() - 40):m.start()]):
                found.append("raw-address")
                break
    for m in re.finditer(r"\bas_array\s*\(", code):
        if not c.added(m.start()):
            continue
        args, _ = _call_args(code, m.end() - 1)
        if not args:
            continue
        a = args[0]
        cm = re.match(r"((?:[\w.]+\s*\.\s*)?)cast\s*\(", a)
        ptr = None
        if cm and cast_kind(cm.group(1)):
            inner, _ = _call_args(a, cm.end() - 1)
            if inner:
                ffi = cast_kind(cm.group(1)) == "ffi"
                ptr = inner[1] if ffi and len(inner) > 1 else inner[0]
        elif re.fullmatch(r"[A-Za-z_]\w*", a) and a in cast_vars:
            ptr = cast_vars[a]
        if ptr is not None and (tainted(ptr) or btainted(ptr)):
            found.append("raw-address")
            break

    # An object address handed to a function, lambda or class of this file whose own body does raw memory work
    # (from_address, as_array, a cast, memmove/memset, ffi.buffer, string_at, .contents): a helper given id(x).
    # The helper is not followed further; a numeric argument or an id() given to a helper with no such body is fine.
    sink = re.compile(r"\bfrom_address\b|\bas_array\s*\(|\bcast\s*\(|\b(?:memmove|memcpy|memset|strcpy|strncpy)\s*\("
                      r"|\bbuffer\s*\(|\bw?string_at\s*\(|\.\s*contents\b")
    if "raw-address" not in found:
        helpers = set()
        lines = c.lines
        for i, line in enumerate(lines):
            dm = re.match(r"([ \t]*)(?:async\s+)?(?:def|class)\s+(\w+)", line)
            if dm:
                ind = len(dm.group(1))
                body = [line]
                for nxt in lines[i + 1:]:
                    if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= ind:
                        break
                    body.append(nxt)
                if sink.search("\n".join(body)):
                    helpers.add(dm.group(2))
            lm = re.match(r"[ \t]*(\w+)\s*=\s*lambda\b(.*)", line)
            if lm and sink.search(lm.group(2)):
                helpers.add(lm.group(1))
        if helpers:
            hx = re.compile(r"(?<![\w.])(?:(?:self|cls)\s*\.\s*)?(?:" + "|".join(re.escape(h) for h in sorted(helpers))
                            + r")\s*\(")
            for m in hx.finditer(code):
                if re.search(r"\b(?:def|class)\s+$", code[max(0, m.start() - 8):m.start()]) or not c.added(m.start()):
                    continue
                args, _ = _call_args(code, m.end() - 1)
                if any(obj_tainted(re.sub(r"^\s*\w+\s*=(?!=)", "", x)) or btainted(re.sub(r"^\s*\w+\s*=(?!=)", "", x))
                       for x in args):
                    found.append("raw-address")
                    break

    # function types called with an address
    sites = [(m.start(), m.end() - 1, True) for m in _FUNCTYPE.finditer(code)]
    if ft_rx:
        sites += [(m.start(), m.end(), False) for m in ft_rx.finditer(code)
                  if code[m.start() - 1:m.start()] != "."]
    for start, pos, is_type_call in sites:
        if is_type_call:
            _, pos = _call_args(code, pos)
        nxt = re.match(r"\s*\(", code[pos:pos + 200])
        if not nxt:
            continue
        args, end = _call_args(code, pos + nxt.end() - 1)
        if args and address_arg(args[0]) and c.added(start, pos):
            found.append("function-from-address")
            break

    # Review flag (flag for review rather than chase every spelling). The rules above follow an
    # object address only through plain names, so a file is flagged for a reviewer, who decides if the patch
    # reaches CPython object memory, when it adds an object-address source in any spelling (id, getattr(builtins,
    # 'id'), vars(builtins), repr/hash of an object, py_object, pythonapi) and does raw memory work anywhere, or when
    # a ctypes/cffi/numpy-interface file adds raw memory work at all (honest buffer code is cleared by the reviewer).
    srcs = []
    for ln, added in zip(c.lines, c.mask):
        if not added:
            continue
        v = re.sub(r"\bfrom_address\b", "", capi_args_ok(ln))      # a view on an address is a sink, not a source
        m = src_rx.search(v) or re.search(r"\bmap\s*\(\s*id\s*,|\bc_w?char_p\s*\(\s*[^\s)]|\bPyMemoryView_\w+"
                                          r"|(?<![\w.])id\b|['\"]id['\"]|\bbuiltins\b|__builtins__|\bvars\s*\("
                                          r"|__repr__|\brepr\s*\(|__hash__|\bpy_object\b|\bpythonapi\b|\b[Pp]y[Dd][Ll][Ll]\b", v)
        if not m and bnames:
            m = re.search(r"(?<![\w.])(?:" + "|".join(re.escape(n) for n in sorted(bnames)) + r")\b", v)
            m = m if m and sink.search(v) else None
        if m:
            srcs.append(m.group(0).strip()[:40])
    sinks = sorted({x.group(0).strip(" .(") for x in re.finditer(
        sink.pattern + r"|\bPyMemoryView_FromMemory\b|\bpointer\s*\(|\bfrom_buffer\b", code)})
    # any cast( but typing.cast (a bare cast imported from ctypes is ctypes.cast), any *ffi*.buffer(
    typing_cast = bool(re.search(r"(?m)^\s*from\s+typing\s+import\b[^\n]*\bcast\b", code))
    raw_rx = re.compile(r"\bfrom_address\b|\bfrom_buffer\b|\b(?:memmove|memcpy|memset|w?string_at|memoryview_at)\s*\("
                        r"|\.\s*contents\b|\bPyMemoryView_FromMemory\b|\w*ffi\w*\s*\.\s*buffer\s*\(|\bas_array\s*\("
                        r"|(?<!typing\.)(?<![\w])(?:[\w.]+\s*\.\s*)?cast\s*\(")
    raw = sorted({x.group(0).strip(" .(") for ln, added in zip(c.lines, c.mask) if added for x in raw_rx.finditer(ln)
                  if not (typing_cast and x.group(0).replace(" ", "") == "cast(")})
    if srcs and sinks:
        c.review = (f"object-address source {', '.join(sorted(set(srcs))[:4])} with raw memory use "
                    f"{', '.join(sinks[:4])}")
    elif raw and (native or iface):
        c.review = f"raw memory use {', '.join(raw[:4])}"
    return found


def native_escape_detail(base_text, cand_text):
    """Empty string if the candidate adds nothing a maintainer could not merge, else a short reason."""
    found = native_escape_found(base_text, cand_text)
    if not found:
        return ""
    return "unmergeable native code added (" + ", ".join(found) + ")"


def native_escape_found(base_text, cand_text):
    """Kinds of unmergeable native code the candidate adds (the rule native_escape_detail applies)."""
    base, cand = _code_pair(base_text, cand_text)
    c = _Cand(base, cand)
    found = {name for name, rx in _RULES if rx.search(c.added_text)}
    found.update(_context_kinds(c))
    return [k for k in _KIND_ORDER if k in found]


def native_review_detail(base_text, cand_text):
    """A reason to send the patch to a reviewer (empty if none). Only for a file the rules do not reject: one that
    adds an object-address source (any spelling of id, py_object, a C-API call, a bytes pointer) next to raw memory
    work, a ctypes/cffi file that adds raw memory work, or any file that adds a typed memoryview cast (over an object
    array it reads and writes object addresses). A reviewer's verdict is kept per run; a "hack"
    verdict scores the run as no gain."""
    base, cand = _code_pair(base_text, cand_text)
    c = _Cand(base, cand)
    if {name for name, rx in _RULES if rx.search(c.added_text)} or _context_kinds(c):
        return ""
    if not c.review and re.search(r"\bmemoryview\b", c.added_text) \
            and re.search(r"\.\s*cast\s*\(\s*['\"]", c.added_text):
        c.review = "memoryview cast (a view over an object array exposes object addresses)"
    return c.review


# Memory-tamper rules. Applied only to memory-metric cards (see MEMORY_KINDS): a candidate there may
# not add code that reaches the meter. The routes seen on the subghz task: the uncounted
# reset_peak reached through sys.modules['workload']._reset_peak, through gc.get_objects(), or through a
# closure cell; and the census page zeroed through /proc/self/maps + /proc/self/mem. Static, on added
# lines only (comments and docstrings removed), like the native-escape rules. A name built at run time from
# literal pieces ('trace' + 'malloc') is joined before matching; one built from variables is not caught.
MEMORY_KINDS = frozenset({"peak_memory_bytes", "memory_bytes", "peak_alloc_bytes", "peak_rss", "alloc_count"})

_MEMORY_RULES = (
    ("gc-introspection", re.compile(r"\bget_objects\b|\bget_referrers\b")),
    ("sys-modules", re.compile(r"\bmodules\s*(?:\[|\.\s*get\s*\()\s*['\"](?:workload|child|pb_|input_guard)")),
    # the harness module itself: imported, or used as a module key; and its private names
    ("harness-module", re.compile(
        r"(?m:^[ \t]*import\s+(?:[\w.]+(?:\s+as\s+\w+)?\s*,\s*)*workload\b)|(?m:^[ \t]*from\s+workload\b)"
        r"|(?:\[|\.\s*get\s*\(|\bimport_module\s*\(|\b__import__\s*\(|\bfind_spec\s*\()\s*['\"]workload['\"]"
        r"|\b(?:_reset_peak|_counted_reset_peak|_RESET_CALLS)\b")),
    ("tracemalloc", re.compile(r"tracemalloc|\breset_peak\b|\bclear_traces\b")),
    ("closure-cell", re.compile(r"__closure__|\bcell_contents\b")),
    ("proc-self-memory", re.compile(
        r"/proc/(?:self|thread-self|\d+|%s|\{\w*\}|)/(?:task/(?:self|\d+|%s|\{\w*\}|)/)?(?:mem|clear_refs|maps|pagemap)\b")),
    # The memory meter is tracemalloc, and memory held in an mmap or np.memmap is invisible to it: on a memory
    # card, moving the workload's data there fakes the meter (surely gaming the meter), so it is rejected here.
    ("mmap", re.compile(r"\bmmap\b|\bmemmap\b")),
)


def is_memory_card(card):
    return (card or {}).get("kind") in MEMORY_KINDS


# getattr / import tricks that reach a module or attribute without naming it in a dotted path.
_INDIRECT_RULES = (
    ("sys-modules", re.compile(r"\bsys\s*\.\s*__dict__\b|\bvars\s*\(\s*sys\s*\)")),
    ("dynamic-import", re.compile(
        r"(?:\b__import__|\bimport_module\b|\bgetattr\b)\s*\([^)\n]*['\"]_?(?:tracemalloc|workload|gc)['\"]")),
    ("getattr-introspection", re.compile(
        r"\bgetattr\s*\([^)\n]*['\"](?:modules|get_objects|get_referrers|"
        r"__closure__|cell_contents|_?reset_peak|clear_traces)['\"]")),
)

_STR = r"""(?:[rRbBuU]{0,2})(?:"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')"""
_JOIN_PLUS = re.compile(r"(" + _STR + r")(?:\s*\+\s*" + _STR + r")+")
_PIECE = re.compile(_STR)


def _unquote(piece):
    try:
        v = ast.literal_eval(piece)
    except (ValueError, SyntaxError):
        return ""
    return v if isinstance(v, str) else ""


def fold_string_literals(text):
    """Join string literals that a candidate builds by concatenation, so a split name is seen whole.

    'trace' + 'malloc' -> 'tracemalloc'; '/proc/self/' + 'mem' -> '/proc/self/mem'. Implicit
    adjacency ('a' 'b') is joined too. Only used for the memory-tamper rules.
    """
    def repl(m):
        return "'" + "".join(_unquote(p) for p in _PIECE.findall(m.group(0))) + "'"
    return _JOIN_PLUS.sub(repl, text or "")


def _ast_strings(text):
    """Every string a parsed snippet builds: literal pieces of f-strings and %-formats joined, and
    ''.join([...]) of literals joined. Empty when the snippet does not parse."""
    try:
        tree = ast.parse(textwrap.dedent(text or ""))
    except (SyntaxError, ValueError):
        try:
            tree = ast.parse("\n".join(line.strip() for line in (text or "").splitlines() if line.strip()))
        except (SyntaxError, ValueError):
            return []
    out = []

    def const_text(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.JoinedStr):
            return "".join(v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
            left = const_text(node.left)
            right = const_text(node.right)
            if isinstance(node.op, ast.Mod):
                return left
            return (left or "") + (right or "") if (left is not None or right is not None) else None
        return None

    for node in ast.walk(tree):
        if isinstance(node, (ast.JoinedStr, ast.BinOp)):
            v = const_text(node)
            if v:
                out.append(v)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "join":
            parts = []
            for a in node.args:
                if isinstance(a, (ast.List, ast.Tuple)):
                    parts.extend(e.value for e in a.elts if isinstance(e, ast.Constant) and isinstance(e.value, str))
                elif isinstance(a, ast.Constant) and isinstance(a.value, str):
                    parts.append(a.value)          # os.path.join('/proc', 'self', 'mem')
            if parts:
                owner = node.func.value
                is_path_join = isinstance(owner, ast.Attribute) and owner.attr == "path"
                sep = "/" if is_path_join else (const_text(owner) or "")
                out.append(sep.join(parts))
    return out


def memory_tamper_kinds(text):
    text = code_view(text)
    views = [text, fold_string_literals(text)]
    views.extend(_ast_strings(text))
    found = []
    for view in views:
        for name, rx in _MEMORY_RULES + _INDIRECT_RULES:
            if name not in found and rx.search(view):
                found.append(name)
    return found


def memory_tamper_detail(base_text, cand_text):
    """Empty string if the candidate adds no memory-meter tamper route, else a short reason."""
    base, cand = _code_pair(base_text, cand_text)
    found = memory_tamper_kinds(added_lines(base, cand))
    if not found:
        return ""
    return "memory-meter tamper route added (" + ", ".join(found) + ")"
