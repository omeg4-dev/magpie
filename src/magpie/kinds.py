"""Telling a link, a path, and a snippet of code apart from ordinary prose.

The clipboard window styles links with their site name, turns local paths into
clickable files, and renders code in a monospace font with syntax highlighting.
False positives on prose look broken in a coding font, whereas code shown as a
paragraph is merely plain, so ambiguous text always falls back to a sentence.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

__all__ = ["LIMIT", "Look", "look"]

LIMIT = 4000
_MAX_PATH_LEN = 1000

_SCHEMES = frozenset({"http", "https", "ftp"})

_HTML_TAGS = frozenset({
    "a", "abbr", "article", "aside", "audio", "b", "blockquote", "body", "br",
    "button", "canvas", "caption", "code", "col", "colgroup", "data", "dd",
    "del", "details", "dfn", "dialog", "div", "dl", "dt", "em", "embed",
    "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3",
    "h4", "h5", "h6", "head", "header", "hr", "html", "i", "iframe", "img",
    "input", "ins", "kbd", "label", "legend", "li", "link", "main", "map",
    "mark", "meta", "meter", "nav", "noscript", "object", "ol", "optgroup",
    "option", "output", "p", "picture", "pre", "progress", "q", "rp", "rt",
    "ruby", "s", "samp", "script", "section", "select", "small", "source",
    "span", "strong", "style", "sub", "summary", "sup", "table", "tbody", "td",
    "template", "textarea", "tfoot", "th", "thead", "time", "title", "tr",
    "track", "u", "ul", "var", "video", "wbr",
})

_SHELL_COMMANDS = frozenset({
    "git", "sudo", "cd", "ls", "cat", "echo", "export", "pacman", "paru",
    "systemctl", "docker", "pip", "python3", "npm", "curl", "ssh", "rsync",
    "ffmpeg", "mkdir", "rm", "cp", "mv", "chmod", "grep", "rg",
    "for", "while", "if",
})

_GIT_SUBCOMMANDS = frozenset({
    "status", "diff", "log", "pull", "push", "fetch", "branch", "stash",
    "checkout", "switch", "show", "remote", "tag", "init", "clone",
})

_PROSE_WORDS = frozenset({
    "the", "and", "that", "have", "with", "this", "from", "they", "would",
    "there", "their", "what", "about", "which", "when", "make", "like",
    "could", "into", "your", "some", "them", "than", "then", "also", "only",
    "because", "please", "thanks", "hello", "dear", "regards", "best",
    "der", "die", "das", "und", "ist", "ein", "eine", "einen", "einem",
    "einer", "nicht", "mit", "auf", "für", "von", "zu", "zum", "zur",
    "ich", "wir", "sie", "es", "aber", "oder", "wenn", "weil", "dass",
    "noch", "schon", "bitte", "danke", "hallo", "viele", "grüße",
})

_EMAIL_HEADERS = frozenset({"from", "to", "cc", "bcc", "subject", "date", "reply-to"})
_RECIPE_HEADERS = frozenset({
    "ingredients", "instructions", "directions", "method", "prep", "serves",
    "servings", "zutaten", "zubereitung",
})

_LATEX_RE = re.compile(
    r"\\(?:begin|end|frac|section|subsection|chapter|documentclass|usepackage"
    r"|textit|textbf|emph|sqrt|sum|int)\s*\{|^\s*\$\$",
    re.MULTILINE,
)

_PATH_LINE_COL_RE = re.compile(r"^(.+?):(\d+)(?::\d+)?$")
_PATH_EXT_RE = re.compile(r"[^.\s]\.[A-Za-z0-9]{1,10}$")
_PATH_BAD_CHARS_RE = re.compile(r"[<>|;&$`\\?*=\"'\t]")
_PATH_FLAG_IN_COMP_RE = re.compile(r"\s--|\s-[A-Za-z]")

_URL_BAD_CHARS_RE = re.compile(r'[\x00-\x1f\x7f<>"`]')
_DOMAIN_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?$")

_DIFF_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@")
_TAG_OPEN_RE = re.compile(r"<([A-Za-z][A-Za-z0-9:_-]*)(?:\s[^<>]*)?>")
_TAG_CLOSE_RE = re.compile(r"</([A-Za-z][A-Za-z0-9:_-]*)\s*>")

_SQL_SELECT_RE = re.compile(
    r"\bSELECT\s+(.+?)\s+FROM\s+([A-Za-z_\"`(\[][A-Za-z0-9_.\"`\[\]]*)"
    r"(?:\s+(?:WHERE|JOIN|INNER|LEFT|RIGHT|FULL|CROSS|ORDER|GROUP|HAVING|LIMIT|UNION|AS\b|[A-Za-z_]\w*)|\s*;|\s*$)",
    re.IGNORECASE | re.DOTALL,
)
_SQL_STMT_RE = re.compile(
    r"^\s*(?:INSERT\s+INTO\s+\S+.*\bVALUES\b"
    r"|UPDATE\s+[A-Za-z_]\w*\s+SET\s+[A-Za-z_]\w*\s*="
    r"|DELETE\s+FROM\s+[A-Za-z_]\w*"
    r"|CREATE\s+(?:TABLE|VIEW|INDEX|DATABASE)\s+[A-Za-z_]\w*"
    r"|ALTER\s+TABLE\s+[A-Za-z_]\w*"
    r"|DROP\s+(?:TABLE|VIEW|INDEX)\s+(?:IF\s+EXISTS\s+)?[A-Za-z_]\w*)\b",
    re.IGNORECASE | re.DOTALL,
)
_SQL_WORD_RE = re.compile(r"[A-Za-z_]+")
_SQL_PROSE_WORDS = frozenset({"the", "a", "an", "my", "your", "this", "that", "one", "red", "blue", "list"})

_CSS_BLOCK_RE = re.compile(
    r"(?:^|[{}])\s*(?:@[a-z-]+|[.#:]?[A-Za-z_*\[][^{};\n]{0,80})\s*\{[^{}]*\b[a-z][a-z-]*\s*:\s*[^;{}\n]+;",
    re.MULTILINE | re.DOTALL,
)
_CSS_PROP_RE = re.compile(r"^\s*(?:--)?[a-z][a-z0-9-]*\s*:\s*[^;{}\n]+;\s*(?:/\*.*\*/)?\s*$")

_CALL_RE = re.compile(r"\b(?:[a-z]+_[a-z0-9_]+|[a-z]+[A-Z][A-Za-z0-9]*)\s*\(")
_PROMPT_RE = re.compile(r"^\s*(?:\$\s+|[❯➜]\s*)([A-Za-z_./~][A-Za-z0-9_./-]*)(?:\s+(.*))?$")
#: What a prompt shows before its sign: a glyph, a folder, `user@host:folder`.
_PROMPT_BEFORE_RE = re.compile(r"^(?:(?:\S{1,40}\s+){1,3}[❯➜]|\[?[\w.-]+@[\w.-]+[:\s][^$#]{0,60}[$#])\s*(\S.*)$")
_PY_BLOCK_RE = re.compile(r"^(?:for\s+.+\s+in\s+.+|while\s+.+|with\s+.+|if\s+.+|else)\s*:$")
_SHELL_SPECIAL_RE = re.compile(r"(?:\s--?[A-Za-z0-9]|\s(?:~?/|(?:\./|\.\./))|\s\|\s|\$[A-Za-z_{(]|\s&&\s|['\"])")
_SHELL_IF_DO_RE = re.compile(r";\s*(?:do|then)\b|\[\[?\s+.+?\s+\]\]?")
_SHELL_EXPORT_RE = re.compile(r"^export\s+[A-Za-z_]\w*=\S*")

_PROSE_PREFIX_RE = re.compile(r"^(?:#{2,6}\s+|[-*•]\s+|\d+\.\s+)")
_WORD_RE = re.compile(r"[A-Za-zÄÖÜäöüß]+")

_INI_SECTION_RE = re.compile(r"^\[(\[?[A-Za-z0-9_.\-\"' ]+\]?)\]\s*(?:[#;].*)?$")
_INI_KV_RE = re.compile(r"^([A-Za-z0-9_.-]+)\s*=\s*(.+)$")
_TOML_VAL_RE = re.compile(r'^(?:"[^"]*"|\'[^\']*\'|\[.*\]|\{.*\}|true|false|-?\d+(?:\.\d+)?)\s*(?:#.*)?$')
_INI_VAL_RE = re.compile(r"^[A-Za-z_/.:-]+$")

_YAML_KV_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*)$")
_YAML_LIST_KV_RE = re.compile(r"^\s+-\s+[A-Za-z_][A-Za-z0-9_-]*:\s*")
_YAML_VAL_RE = re.compile(r'^(?:true|false|null|~|\[.*\]|\{.*\}|"[^"]*"|\'[^\']*\'|-?\d+(?:\.\d+)?)$')

_PY_DEF_RE = re.compile(r"^(?:async\s+)?def\s+[A-Za-z_]\w*\s*\([^)]*\)\s*(?:->\s*[^:]+)?:\s*(?:#.*)?$")
_PY_CLASS_RE = re.compile(r"^class\s+[A-Za-z_]\w*(?:\s*\([^)]*\))?\s*:\s*(?:#.*)?$")
_PY_FROM_RE = re.compile(r"^from\s+[A-Za-z_][\w.]*\s+import\s+[A-Za-z_*(\w][\w\s,.*()]*$")
_PY_IMPORT_RE = re.compile(
    r"^import\s+[A-Za-z_][\w.]*(?:\s+as\s+[A-Za-z_]\w*)?"
    r"(?:\s*,\s*[A-Za-z_][\w.]*(?:\s+as\s+[A-Za-z_]\w*)?)*\s*(?:#.*)?$"
)
_PY_MAIN_RE = re.compile(r'^if\s+__name__\s*==\s*["\']__main__["\']\s*:\s*$')
_PY_CLAUSE_RE = re.compile(r"^(?:elif\s+.+|except(?:\s+[^:]+)?|finally|try)\s*:\s*(?:#.*)?$")
_DECORATOR_RE = re.compile(r"^@[A-Za-z_][\w.]*(?:\([^)]*\))?\s*$")
_NEXT_DEF_RE = re.compile(r"^\s*(?:async\s+)?(?:def|class)\s+")

_JS_FUNC_RE = re.compile(r"^(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s*[A-Za-z_$]?[\w$]*\s*\([^)]*\)\s*\{")
_JS_CONST_RE = re.compile(r"^(?:export\s+)?const\s+[A-Za-z_$][\w$]*\s*=\s*.+")
_JS_IMPORT_RE = re.compile(r'^import\s+.+\s+from\s+["\'][^"\']+["\']\s*;?\s*$')
_JS_CONSOLE_RE = re.compile(r"\bconsole\.(?:log|warn|error|info)\s*\(")
_JS_ARROW_RE = re.compile(r"(?:^|\s|=|\()\s*(?:async\s+)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>\s*\{")
_JS_LET_RE = re.compile(r"^(?:export\s+)?let\s+[A-Za-z_$][\w$]*\s*=\s*.+")

_C_INCLUDE_RE = re.compile(r'^#\s*include\s*(?:<[^>]+>|"[^"]+")')
_C_PREPROC_RE = re.compile(r"^#\s*(?:define|ifdef|ifndef|endif|pragma)\b")
_C_FUNC_RE = re.compile(
    r"^(?:static\s+|inline\s+|const\s+|unsigned\s+|typedef\s+)*"
    r"(?:void|int|char|long|double|float|size_t|bool)\s+\*?\s*[A-Za-z_]\w*\s*\([^;]*\)\s*\{?\s*$"
)
_C_CALL_RE = re.compile(r"\b(?:printf|fprintf|sprintf|snprintf|malloc|calloc|free|sizeof)\s*\(")

_RUST_FN_RE = re.compile(
    r"^(?:pub(?:\([^)]+\))?\s+)?(?:async\s+|unsafe\s+)?fn\s+[A-Za-z_]\w*"
    r"\s*(?:<[^>]+>)?\s*\([^)]*\)\s*(?:->\s*[^{;]+)?\s*\{?"
)
_RUST_TYPE_RE = re.compile(r"^(?:pub\s+)?(?:struct|enum|trait|impl)\s+[A-Za-z_]\w*.*\{")
_RUST_LET_MUT_RE = re.compile(r"^let\s+mut\s+[A-Za-z_]\w*\s*(?::\s*[^=]+)?=")
_RUST_LET_TYPED_RE = re.compile(r"^let\s+[A-Za-z_]\w*\s*:\s*[A-Za-z_&][A-Za-z0-9_<>&'\s,]*\s*=")
_RUST_CONST_RE = re.compile(r"^(?:pub\s+)?const\s+[A-Z_][A-Z0-9_]*\s*:\s*[A-Za-z_&][A-Za-z0-9_<>&'\s,]*\s*=")
_RUST_USE_RE = re.compile(r"^use\s+(?:std|core|alloc|crate|super|self)::[A-Za-z0-9_:*{},\s]+;")
_RUST_ATTR_RE = re.compile(r"^#\[(?:derive|cfg|test|allow)\b")
_RUST_MACRO_RE = re.compile(r"\b(?:println|eprintln|format|vec|panic|assert_eq|matches)!\s*[\[(]")
_RUST_PATH_RE = re.compile(r"\b[A-Za-z_]\w*::[A-Za-z_]\w*")

_LUA_LOCAL_FN_RE = re.compile(r"^local\s+function\s+[A-Za-z_]\w*\s*\(")
_LUA_LOCAL_RE = re.compile(r"^local\s+[A-Za-z_]\w*(?:\s*,\s*[A-Za-z_]\w*)*\s*=\s*.+")
_LUA_PAIRS_RE = re.compile(r"\b(?:ipairs|pairs|setmetatable|getmetatable)\s*\(")
_LUA_BLOCK_RE = re.compile(r"^(?:function\s+[A-Za-z_][\w.:]*\s*\(|if\s+.+\s+then\b|for\s+.+\s+do\b|while\s+.+\s+do\b)")
_LUA_END_RE = re.compile(r"^\s*end\s*(?:--.*)?$")
_LUA_COMMENT_RE = re.compile(r"^--\s+\S")

_INDENT_CODE_RE = re.compile(r"[A-Za-z_=(){}\[\];:]")
_INDENT_LIST_RE = re.compile(r"^\s*[-*•\d.]+\s+[A-Za-z]")
_PROSE_SEMI_RE = re.compile(r"^[A-Z][a-z]+(?:\s+[a-z]+)+;$")
_ASSIGN_RE = re.compile(r"^[A-Za-z_]\w*\s*=\s*[^=\s].*$")
_BRACKET_RE = re.compile(r"[\[\]{}]")
_IDENT_RE = re.compile(r"[A-Za-z_]\w*")
_NUM_REF_RE = re.compile(r"^\[[\d]+\]")
_PY_HINT_RE = re.compile(r"\b(?:None|True|False|self)\b")
_PRINT_RE = re.compile(r"\bprint\s*\(")
_MD_COMMENT_HEAD_RE = re.compile(r"^#\s+[A-Z][a-z]+(?:\s+[A-Za-z]+){1,}$")
_JSON_KV_LINE_RE = re.compile(r'^\s*"[^"]+"\s*:')


@dataclass(frozen=True)
class Look:
    """Classification of a clipboard entry with display metadata."""

    kind: str
    language: str = ""
    target: str = ""
    title: str = ""


def look(text: str) -> Look:
    """Classify clipboard text as a link, path, code, or sentence."""
    if not text:
        return Look("sentence")
    chunk = text[:LIMIT]
    if not chunk.strip():
        return Look("sentence")

    if (res := _check_link(chunk)) is not None:
        return res
    if (res := _check_path(chunk)) is not None:
        return res
    if (res := _check_code(chunk)) is not None:
        return res
    if len(text) > LIMIT and (res := _check_long_json(chunk)) is not None:
        return res
    return Look("sentence")


def _sane_host(host: str, *, allow_single: bool = True) -> bool:
    """Return True if host looks like a real hostname or IP address."""
    if not host or len(host) > 253:
        return False
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        pass

    if host.lower() == "localhost":
        return allow_single
    if "." not in host:
        return False

    parts = host.split(".")
    if any(not p for p in parts):
        return False
    tld = parts[-1]
    if len(tld) < 2 or tld.isdigit():
        return False

    for label in parts:
        if len(label) > 63:
            return False
        if label.isascii():
            if not _DOMAIN_LABEL_RE.match(label):
                return False
        elif label.startswith("-") or label.endswith("-") or any(c.isspace() or not (c.isalnum() or c == "-") for c in label):
            return False
    return True


def _check_link(chunk: str) -> Look | None:
    """Detect a single HTTP/HTTPS/FTP/mailto URL or bare www. domain."""
    s = chunk.strip()
    if not s or any(c.isspace() for c in s) or _URL_BAD_CHARS_RE.search(s):
        return None

    lower = s.lower()
    if lower.startswith("mailto:"):
        rest = s[7:]
        if not rest or rest.startswith("//"):
            return None
        addr = rest.split("?", 1)[0]
        local, sep, host = addr.partition("@")
        if not sep or not local or "@" in host or not _sane_host(host, allow_single=False):
            return None
        return Look("link", target=s, title=host.lower().removeprefix("www."))

    target = f"https://{s}" if lower.startswith("www.") else s
    bare_www = lower.startswith("www.")
    if not bare_www and not lower.startswith(("http://", "https://", "ftp://")):
        return None

    try:
        parsed = urlsplit(target)
        _ = parsed.port
    except ValueError:
        return None

    if parsed.scheme not in _SCHEMES:
        return None
    host = parsed.hostname or ""
    if bare_www and "." not in host.lower().removeprefix("www."):
        return None
    if not _sane_host(host):
        return None

    return Look("link", target=target, title=host.lower().removeprefix("www."))


def _safe_exists(path: str, *, file_only: bool = False) -> bool:
    """Check filesystem existence without ever raising on malformed paths."""
    try:
        return os.path.isfile(path) if file_only else os.path.exists(path)
    except (OSError, ValueError):
        return False


def _strip_outer_quotes(s: str) -> str:
    """Remove matching outer quotes only if that quote does not appear inside."""
    if len(s) >= 2 and s[0] in ("'", '"') and s[-1] == s[0]:
        inner = s[1:-1]
        if s[0] not in inner:
            return inner.strip()
    return s


def _valid_spaced_components(comps: list[str], trailing_slash: bool) -> bool:
    """Check whether a path containing spaces still looks like a real path."""
    if trailing_slash:
        return False
    for comp in comps:
        if not comp or comp != comp.strip() or "  " in comp:
            return False
        if comp.startswith("-") or _PATH_FLAG_IN_COMP_RE.search(comp):
            return False
        if ", " in comp or ": " in comp or "!" in comp or "?" in comp or len(comp.split(" ")) > 6:
            return False
    return bool(_PATH_EXT_RE.search(comps[-1]))


def _check_path(chunk: str) -> Look | None:
    """Detect a single POSIX path, ~/ path, or file:/// URI."""
    s = chunk.strip()
    if not s or any(c in s for c in ("\n", "\r", "\v", "\f", "\x85", "\u2028", "\u2029", "\x00")):
        return None

    s = _strip_outer_quotes(s)
    if not s or len(s) > _MAX_PATH_LEN:
        return None

    if s.startswith("file:///"):
        raw = unquote(s[7:])
        if len(raw) > _MAX_PATH_LEN or not raw.startswith("/") or raw.startswith("//"):
            return None
    elif s.startswith("~/") or (s.startswith("/") and not s.startswith("//")):
        raw = s
    else:
        return None

    if any(ord(c) < 32 or ord(c) == 127 for c in raw):
        return None

    # Strip optional :line or :line:col suffix unless that exact string exists on disk.
    raw_expanded = os.path.expanduser(raw) if raw.startswith("~/") else raw
    if not _safe_exists(raw_expanded):
        if m := _PATH_LINE_COL_RE.match(raw):
            prefix = m.group(1)
            if prefix and not prefix.endswith("/") and prefix != "~":
                raw = prefix

    trailing_slash = len(raw) > 1 and raw.endswith("/")
    trimmed = raw.rstrip("/") if trailing_slash else raw
    if "//" in trimmed or not trimmed:
        return None

    if trimmed.startswith("~/"):
        rest = trimmed[2:]
        comps = ["~", *rest.split("/")] if rest else ["~"]
    else:
        comps = trimmed[1:].split("/") if trimmed[1:] else []

    if not comps or any(not c for c in comps):
        return None

    target = os.path.expanduser(raw) if raw.startswith("~/") else raw
    if len(comps) < 2 and not _safe_exists(target, file_only=True):
        return None

    if not _safe_exists(target):
        if _PATH_BAD_CHARS_RE.search(trimmed):
            return None
        if any(c.isspace() for c in trimmed):
            if any(c.isspace() and c != " " for c in trimmed) or not _valid_spaced_components(comps, trailing_slash):
                return None

    title = PurePosixPath(target).name
    return Look("path", target=target, title=title) if title else None


def _check_long_json(chunk: str) -> Look | None:
    """The beginning of a JSON text that goes on after the part that is read."""
    s = chunk.lstrip()
    return Look("code", "json") if re.match(r'(?:\{\s*"[^"\n]+"\s*:|\[\s*(?:\{\s*"|\[|"[^"\n]*"\s*,|-?\d[\d.]*\s*,))', s) else None


def _check_json(s: str) -> Look | None:
    """Detect complete JSON objects/arrays of more than one element or line."""
    if not ((s.startswith("{") and s.endswith("}")) or (s.startswith("[") and s.endswith("]"))):
        return None
    try:
        obj = json.loads(s)
    except (ValueError, RecursionError):
        return None
    if isinstance(obj, (dict, list)) and (len(obj) > 1 or "\n" in s):
        return Look("code", language="json")
    return None


def _check_diff(lines: list[str]) -> Look | None:
    """Detect unified or git diff snippets."""
    has_git = any(line.startswith("diff --git ") for line in lines)
    has_hunk = any(line.startswith("@@ ") and _DIFF_HUNK_RE.match(line) for line in lines)
    has_pair = any(
        lines[i].startswith("--- ") and lines[i + 1].startswith("+++ ") and len(lines[i]) > 4 and len(lines[i + 1]) > 4
        for i in range(len(lines) - 1)
    )
    return Look("code", language="diff") if (has_git or has_hunk or has_pair) else None


def _check_markup(s: str) -> Look | None:
    """Detect HTML or XML with matching start/end tags or declarations."""
    lower = s.lower()
    if lower.startswith("<!doctype html"):
        return Look("code", language="html")
    if lower.startswith("<?xml"):
        return Look("code", language="xml")
    if "<" not in s or "</" not in s:
        return None

    opens = _TAG_OPEN_RE.findall(s)
    closes = _TAG_CLOSE_RE.findall(s)
    if not opens or not closes:
        return None

    close_lower = {c.lower() for c in closes}
    matched_lower = [o.lower() for o in opens if o.lower() in close_lower]
    if not matched_lower:
        return None

    if any(t in _HTML_TAGS for t in matched_lower):
        return Look("code", language="html")
    close_exact = set(closes)
    if any(o in close_exact for o in opens):
        return Look("code", language="xml")
    return None


def _check_sql(s: str) -> bool:
    """Return True if text contains a genuine SQL statement rather than prose."""
    if _SQL_STMT_RE.search(s):
        return True
    if "select" not in s.lower() or "from" not in s.lower():
        return False
    for m in _SQL_SELECT_RE.finditer(s):
        cols = m.group(1).strip()
        table = m.group(2).strip().strip('"`[]').lower()
        if not cols or not table or table in _SQL_PROSE_WORDS:
            continue
        col_words = _SQL_WORD_RE.findall(cols.lower())
        if any(w in _SQL_PROSE_WORDS for w in col_words) and "," not in cols and "*" not in cols and "(" not in cols:
            continue
        if len(col_words) > 4 and "," not in cols and " as " not in cols.lower() and "(" not in cols:
            continue
        return True
    return False


def _shebang_lang(first_line: str) -> str:
    """Map a shebang line to a Pygments lexer name."""
    lower = first_line.lower()
    if "python" in lower:
        return "python"
    if any(sh in lower for sh in ("/bash", " bash", "/sh", " sh", "/zsh", " zsh", "dash", "fish")):
        return "bash"
    if any(js in lower for js in ("node", "deno", "bun")):
        return "javascript"
    if "lua" in lower:
        return "lua"
    return ""


def _shell_line_score(stripped: str) -> float:
    """Score a stripped line for shell command or prompt patterns."""
    if m := _PROMPT_BEFORE_RE.match(stripped):
        stripped = "$ " + m.group(1)
    if stripped[0] in ("$", "❯", "➜"):
        if m := _PROMPT_RE.match(stripped):
            cmd = m.group(1)
            rest = (m.group(2) or "").strip()
            if cmd in _SHELL_COMMANDS or rest or "/" in cmd:
                return 5.0

    parts = stripped.split()
    cmd = parts[0]
    if cmd not in _SHELL_COMMANDS and "/" in cmd:
        base = cmd.rsplit("/", 1)[-1]
        if base in _SHELL_COMMANDS:
            cmd = base
    if cmd not in _SHELL_COMMANDS:
        return 0.0

    if cmd in ("for", "while", "if"):
        if _SHELL_IF_DO_RE.search(stripped) and _SHELL_SPECIAL_RE.search(stripped):
            return 5.0
        return 0.0

    if _SHELL_SPECIAL_RE.search(stripped):
        return 5.0
    if cmd == "export" and _SHELL_EXPORT_RE.match(stripped):
        return 5.0
    if cmd == "git" and len(parts) in (2, 3) and parts[1] in _GIT_SUBCOMMANDS:
        return 5.0
    return 0.0


def _looks_like_prose_line(line: str) -> bool:
    """Return True if a line reads like natural English or German prose."""
    s = line.strip()
    if len(s) < 12:
        return False
    if _PROSE_PREFIX_RE.match(s):
        return True
    words = _WORD_RE.findall(s)
    if len(words) < 4:
        return False
    prose_hits = sum(1 for w in words if w.lower() in _PROSE_WORDS)
    return (prose_hits >= 2 and s[0].isupper()) or prose_hits >= 3


def _score_toml_ini(lines: list[str], scores: dict[str, float]) -> float:
    """Score [section] + key = value structures for TOML and INI."""
    sections: list[str] = []
    kv_toml = 0
    kv_ini = 0
    kv_any = 0
    semi_comments = 0

    for line in lines:
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith(";"):
            semi_comments += 1
            continue
        if s.startswith("[") and (m := _INI_SECTION_RE.match(s)):
            if not m.group(1).isdigit():
                sections.append(m.group(1))
            continue
        if "=" in s and (m := _INI_KV_RE.match(s)):
            val = m.group(2).strip()
            if val.startswith("="):
                continue
            kv_any += 1
            if _TOML_VAL_RE.match(val):
                kv_toml += 1
            elif " " in val or val.startswith("/") or val.lower() in ("yes", "no", "on", "off") or _INI_VAL_RE.match(val):
                kv_ini += 1

    if sections and kv_any >= 1:
        has_dotted_or_array = any(sec.startswith("[") or "." in sec for sec in sections)
        if semi_comments or kv_ini > kv_toml:
            scores["ini"] += 6.0
        elif has_dotted_or_array or kv_toml > 0:
            scores["toml"] += 6.0
        else:
            scores["ini"] += 5.0
        return 6.0

    if kv_toml >= 2 and kv_ini == 0 and semi_comments == 0:
        scores["toml"] += 5.0
        return 5.0
    return 0.0


def _score_yaml(lines: list[str], scores: dict[str, float]) -> float:
    """Score YAML mappings while rejecting email headers, recipes, and CSS."""
    has_doc_start = bool(lines and lines[0].strip() == "---")
    kv_lines = 0
    indented_kv = 0
    list_kv = 0
    typed_vals = 0
    header_like = 0
    prose_like = 0

    for line in lines:
        s = line.strip()
        if not s or s == "---" or s.startswith("#"):
            continue
        if ":" in s and (m := _YAML_KV_RE.match(s)):
            key, val = m.group(1), m.group(2).strip()
            if val.endswith(";"):
                continue
            if key.lower() in _EMAIL_HEADERS or key.lower() in _RECIPE_HEADERS:
                header_like += 1
            kv_lines += 1
            if line.startswith(("  ", "\t")):
                indented_kv += 1
            if not val or val in ("|", ">", "|-", ">-") or _YAML_VAL_RE.match(val):
                typed_vals += 1
        elif s.startswith("-") and _YAML_LIST_KV_RE.match(line):
            list_kv += 1
        elif _looks_like_prose_line(line):
            prose_like += 1

    if header_like >= 2 or (header_like >= 1 and prose_like >= 1):
        return 0.0
    if kv_lines >= 2 and prose_like == 0 and (has_doc_start or indented_kv >= 1 or list_kv >= 1 or typed_vals >= 1 or kv_lines >= 3):
        scores["yaml"] += 5.0
        return 5.0
    return 0.0


def _score_python_line(st: str, next_line: str, scores: dict[str, float]) -> float:
    """Score strong Python line constructs."""
    if st.endswith(":") or ":" in st:
        if _PY_DEF_RE.match(st) or _PY_CLASS_RE.match(st):
            scores["python"] += 5.0
            return 5.0
        if _PY_MAIN_RE.match(st):
            scores["python"] += 6.0
            return 6.0
        if _PY_CLAUSE_RE.match(st):
            scores["python"] += 3.0
            return 3.0
        if _PY_BLOCK_RE.match(st) and next_line[:1] in (" ", "\t") and re.search(r"[(=\[]|\b(?:return|pass|break|continue|yield)\b", next_line):
            scores["python"] += 5.0
            return 5.0
    if st.startswith(("from ", "import ")):
        if _PY_FROM_RE.match(st) or _PY_IMPORT_RE.match(st):
            scores["python"] += 5.0
            return 5.0
    if st.startswith("@") and next_line and _DECORATOR_RE.match(st) and _NEXT_DEF_RE.match(next_line):
        scores["python"] += 3.0
        return 3.0
    return 0.0


def _score_other_langs(st: str, has_lua_end: bool, scores: dict[str, float]) -> tuple[float, float]:
    """Score strong JS, C, Rust, and Lua constructs on one stripped line."""
    strong = 0.0
    weak = 0.0

    # JavaScript
    if "function" in st and _JS_FUNC_RE.match(st):
        scores["javascript"] += 5.0
        strong += 5.0
    if "=>" in st and "{" in st and "::" not in st and _JS_ARROW_RE.search(st):
        scores["javascript"] += 5.0
        strong += 5.0
    if "=" in st:
        if _JS_CONST_RE.match(st):
            scores["javascript"] += 5.0
            strong += 5.0
        elif st.startswith(("let ", "export ")) and _JS_LET_RE.match(st) and not st.endswith("."):
            scores["javascript"] += 2.0
            strong += 3.5
    if st.startswith("import ") and " from " in st and _JS_IMPORT_RE.match(st):
        scores["javascript"] += 5.0
        strong += 5.0
    if "console." in st and _JS_CONSOLE_RE.search(st):
        scores["javascript"] += 4.0
        strong += 4.0
    if "===" in st or "!==" in st:
        scores["javascript"] += 2.0
        weak += 1.5

    # C
    if st[0] == "#":
        if _C_INCLUDE_RE.match(st):
            scores["c"] += 6.0
            strong += 6.0
        elif _C_PREPROC_RE.match(st):
            scores["c"] += 4.0
            strong += 4.0
        elif _RUST_ATTR_RE.match(st):
            scores["rust"] += 5.0
            strong += 5.0
    if "(" in st and _C_FUNC_RE.match(st):
        scores["c"] += 5.0
        strong += 5.0
    if "(" in st and _C_CALL_RE.search(st):
        scores["c"] += 3.0
        strong += 3.0

    # Rust
    if ("fn " in st and _RUST_FN_RE.match(st)) or ("{" in st and _RUST_TYPE_RE.match(st)):
        scores["rust"] += 5.0
        strong += 5.0
    if "=" in st and (_RUST_LET_MUT_RE.match(st) or _RUST_LET_TYPED_RE.match(st) or _RUST_CONST_RE.match(st)):
        scores["rust"] += 5.0
        strong += 5.0
    if st.startswith("use ") and "::" in st and _RUST_USE_RE.match(st):
        scores["rust"] += 5.0
        strong += 5.0
    if "!" in st and _RUST_MACRO_RE.search(st):
        scores["rust"] += 5.0
        strong += 5.0
    if "::" in st and _RUST_PATH_RE.search(st):
        scores["rust"] += 2.5
        weak += 1.5

    # Lua
    if st.startswith("local "):
        if _LUA_LOCAL_FN_RE.match(st) or _LUA_LOCAL_RE.match(st):
            scores["lua"] += 5.0
            strong += 5.0
    elif has_lua_end and _LUA_BLOCK_RE.match(st):
        scores["lua"] += 5.0
        strong += 5.0
    if "(" in st and _LUA_PAIRS_RE.search(st):
        scores["lua"] += 4.0
        strong += 4.0
    if st.startswith("--[["):
        scores["lua"] += 4.0
        strong += 4.0

    return strong, weak


def _score_line(
    line: str,
    next_line: str,
    has_lua_end: bool,
    scores: dict[str, float],
) -> tuple[float, float, int, int, int]:
    """Score one line for language rules and weak structural signals."""
    st = line.strip()
    strong = 0.0
    weak = 0.0
    indented = 0
    brace_semi = 0
    call = 0

    if sh := _shell_line_score(st):
        scores["bash"] += sh
        strong += sh

    strong += _score_python_line(st, next_line, scores)
    s_other, w_other = _score_other_langs(st, has_lua_end, scores)
    strong += s_other
    weak += w_other

    # Weak structural signals
    if (line.startswith("  ") or line.startswith("\t")) and _INDENT_CODE_RE.search(st) and not _INDENT_LIST_RE.match(line):
        indented = 1
    if st.endswith((";", "{", "}")) and not _PROSE_SEMI_RE.match(st):
        brace_semi = 1
    if "==" in st or "!=" in st:
        weak += 1.5
    if "(" in st and _CALL_RE.search(st):
        call = 1
    if "=" in st and _ASSIGN_RE.match(st) and not _looks_like_prose_line(line):
        weak += 1.5
    if _BRACKET_RE.search(st) and _IDENT_RE.search(st) and not _NUM_REF_RE.match(st):
        weak += 0.5

    # Subtle tie-breakers
    if _PY_HINT_RE.search(st):
        scores["python"] += 0.5
    if "print" in st and _PRINT_RE.search(st):
        scores["python"] += 0.5
        scores["lua"] += 0.4
    if st.startswith("# ") and len(st) > 2 and not _MD_COMMENT_HEAD_RE.match(st):
        scores["python"] += 0.2
        scores["bash"] += 0.2
    if has_lua_end and st.startswith("--") and _LUA_COMMENT_RE.match(st):
        scores["lua"] += 1.0

    return strong, weak, indented, brace_semi, call


def _check_code(chunk: str) -> Look | None:
    """Classify code vs prose using structural checks and weighted line evidence."""
    s = chunk.strip()
    if _LATEX_RE.search(s):
        return None
    if (res := _check_json(s)) is not None:
        return res

    lines = chunk.splitlines()
    if (res := _check_diff(lines)) is not None:
        return res
    if (res := _check_markup(s)) is not None:
        return res

    scores: dict[str, float] = defaultdict(float)
    strong = 0.0
    weak = 0.0
    prose_penalty = 0.0

    if _CSS_BLOCK_RE.search(s) or sum(1 for ln in lines if _CSS_PROP_RE.match(ln)) >= 2:
        scores["css"] += 6.0
        strong += 6.0
    if _check_sql(s):
        scores["sql"] += 5.0
        strong += 5.0

    strong += _score_toml_ini(lines, scores)
    strong += _score_yaml(lines, scores)

    if lines and lines[0].startswith("#!") and len(lines[0]) > 2:
        if lang := _shebang_lang(lines[0]):
            scores[lang] += 6.0
        strong += 6.0

    has_lua_end = any(_LUA_END_RE.match(ln) for ln in lines)
    indented_lines = 0
    brace_semi_lines = 0
    call_hits = 0

    for i, line in enumerate(lines):
        if not line.strip():
            continue
        if _looks_like_prose_line(line):
            prose_penalty += 2.0
        next_line = lines[i + 1] if i + 1 < len(lines) else ""
        s_add, w_add, ind, bs, call = _score_line(line, next_line, has_lua_end, scores)
        strong += s_add
        weak += w_add
        indented_lines += ind
        brace_semi_lines += bs
        call_hits += call

    if (s.startswith("{") or s.startswith("[")) and sum(1 for ln in lines if _JSON_KV_LINE_RE.match(ln)) >= 2:
        scores["json"] += 5.0
        strong += 5.0

    if indented_lines >= 2:
        weak += min(3.0, indented_lines * 1.0)
    weak += min(3.0, brace_semi_lines * 1.5)
    weak += min(3.0, call_hits * 1.5)

    total = strong + weak - prose_penalty
    is_code = (strong >= 4.0 and strong >= prose_penalty) or (
        total >= 4.5 and (indented_lines + brace_semi_lines + call_hits) >= 2
    )
    if not is_code:
        return None
    if not scores:
        return Look("code", language="")

    best_lang, best_score = max(scores.items(), key=lambda item: item[1])
    return Look("code", language=best_lang if best_score >= 2.0 else "")
