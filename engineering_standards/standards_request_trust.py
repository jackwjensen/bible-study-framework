#!/usr/bin/env python3
"""A request's own values trusted with something the server must decide -- the decidable shapes.

Rules here:
  role-from-request   a role or admin flag read from the request in a signup/profile handler
  mass-assignment     the whole request body written into a model, with no allow-list
  ssrf-request-url    a server-side fetch of a URL taken straight from the request

THE CASE (external audit of a vendor-built system, 2026-12-18; written in Go, which the pack does
not support -- these are the same DEFECTS in PHP, C#, Python and TypeScript/JS). The signup
endpoint stored whatever `role` the form sent, so anyone could register as an administrator;
the profile save bound the whole request body onto the user record, so a field the form never
showed -- the role, the verified flag -- was writable by adding it to the request; and an
"import from URL" endpoint fetched any address it was given from inside the server's network.

WHY THESE ARE DECIDABLE, AND WHERE THE LINE IS. Each rule fires only where the request value
reaches the sink IN THE SAME EXPRESSION: `fetch(req.query.url)`, `User::create($request->all())`.
A value assigned to a variable first and used later is not followed -- telling a validated value
from an unvalidated one means following it, and a rule that fires on the validated one is
switched off (the same boundary standards_sqlinjection draws). A miss is better than noise here.

  role-from-request reads only files whose path names signup, registration, a profile or an
  account: an ADMIN's user-management screen legitimately sets roles from a form.
  mass-assignment deliberately does not flag Yii's `load()`/`attributes =`, which go through
  the model's own safe-attribute list -- that IS the allow-list. Nor a request KEPT as a record:
  a log, audit, history, error or event target, or the body serialised into one column (Jack,
  2026-12-18 -- see RECORD_WORDS). The finding is a body APPLIED to an entity whose fields
  mean something: the audited `user.SaveDB(frm.Form)` let a user set their own e-mail, status,
  verified flag and role.

NOT CONFIG-GATED, LINE-EXEMPTABLE, TEST FILES SKIPPED.

Source of truth: engineering-standards/engineering_standards/standards_request_trust.py
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from standards_core import Violation, iter_code_lines
from standards_exemptions import line_exemption_reason
from standards_layout import is_test_file
from standards_scope import SCRIPT_SUFFIXES

ROLE_RULE = "role-from-request"
MASS_ASSIGNMENT_RULE = "mass-assignment"
SSRF_RULE = "ssrf-request-url"

TRUST_SUFFIXES = (".php", ".cs", ".py", *SCRIPT_SUFFIXES)

# ---- where a request's values come from, per language ------------------------------------------

_PHP_REQUEST = r"""(?:\$_(?:GET|POST|REQUEST)\s*\[|\$request->(?:input|get|post|query|json)\(|Yii::\$app->request->(?:get|post|getBodyParam)\()"""
_PY_REQUEST = r"""request\.(?:args|GET|POST|data|form|json|query_params|values)(?:\.get\(|\[)"""
_JS_REQUEST = r"""\breq(?:uest)?\.(?:body|query|params)(?:\.|\[)"""
_CS_REQUEST = r"""Request\.(?:Query|Form)\["""

# ---- role-from-request -------------------------------------------------------------------------

_ROLE_KEY = r"(?:role|roles|is_?admin|is_?staff|is_?superuser|user_?type|account_?type|permissions)"
ROLE_READS = (
    re.compile(rf"""(?:{_PHP_REQUEST})\s*['"]{_ROLE_KEY}['"]""", re.IGNORECASE),
    re.compile(rf"""\$request->{_ROLE_KEY}\b(?!\s*\()""", re.IGNORECASE),
    re.compile(rf"""{_PY_REQUEST}\s*["']{_ROLE_KEY}["']""", re.IGNORECASE),
    re.compile(rf"""\breq(?:uest)?\.body\.{_ROLE_KEY}\b|\breq(?:uest)?\.body\[\s*['"]{_ROLE_KEY}['"]""", re.IGNORECASE),
    re.compile(rf"""\{{[^}}]*\b{_ROLE_KEY}\b[^}}]*\}}\s*=\s*(?:await\s+)?req(?:uest)?\.body\b""", re.IGNORECASE),
    re.compile(rf"""{_CS_REQUEST}\s*"{_ROLE_KEY}"\s*\]""", re.IGNORECASE),
)
SELF_SERVICE_PATH = re.compile(r"(?i)regist|sign[-_]?up|profile|onboard|account|self[-_]?service")

# ---- mass-assignment ---------------------------------------------------------------------------

_JS_WHOLE_BODY = r"\breq(?:uest)?\.body\b(?!\s*[.\[])"
MASS_ASSIGNMENTS = (
    # PHP / Laravel: the whole request into create/fill/update/insert or a constructor.
    re.compile(
        r"""(?:::(?:create|insert|forceCreate|updateOrCreate|firstOrCreate)|->(?:fill|forceFill|update)|\bnew\s+[A-Z]\w*)\s*\("""
        r"""[^;]*?(?:\$request->(?:all|input)\(\s*\)|\$_(?:POST|REQUEST|GET)\b(?!\s*\[))"""
    ),
    # Python: the request unpacked into keyword arguments, or copied key by key with setattr.
    re.compile(
        r"""\b(?:create|update|update_or_create|get_or_create|[A-Z]\w*)\([^)]*\*\*(?:await\s+)?request\.(?:data|POST|json|form|GET)\b"""
    ),
    re.compile(r"""\bfor\s+\w+\s*,\s*\w+\s+in\s+request\.(?:data|POST|json|form)\.items\(\)"""),
    # JS/TS: the whole body into an ORM call, Object.assign, a constructor, or Prisma's `data:`.
    re.compile(
        rf"\.(?:create|update|updateOne|updateMany|findByIdAndUpdate|findOneAndUpdate|insert|insertOne|build|upsert)\s*\([^;]*?(?:\.\.\.)?{_JS_WHOLE_BODY}"
    ),
    re.compile(rf"""\bObject\.assign\(\s*\w+\s*,[^)]*?{_JS_WHOLE_BODY}"""),
    re.compile(rf"""\bnew\s+[A-Z]\w*\(\s*{_JS_WHOLE_BODY}"""),
    re.compile(rf"""\bdata\s*:\s*(?:\{{\s*\.\.\.)?{_JS_WHOLE_BODY}"""),
    # C#: TryUpdateModelAsync with no property list binds every posted field onto the entity.
    re.compile(r"""\bTryUpdateModel(?:Async)?\(\s*\w+\s*\)"""),
)

# STORING THE WHOLE REQUEST IS SOMETIMES THE POINT (Jack, 2026-12-18: "this is sometimes done
# for logging purposes and error tracking"). A request log, an audit row, an error report or a
# webhook history keeps the body as evidence; nothing reads its fields back as the record's own
# meaning, so nothing a caller adds can become their role. Two shapes are therefore not findings:
#   * a target NAMED for keeping records -- `RequestLog::create`, `AuditEntry.objects.create`,
#     `prisma.errorReport.create`, `Object.assign(logEntry, ...)`. Checked on the statement with
#     the request's own tokens removed, since `$request->all()` itself says "request".
#   * the body SERIALISED into one value -- `json_encode($request->all())`, `JSON.stringify(req.body)`:
#     one text column holding a copy, not every column taking a field.
# The distinction is made from names, which is what one statement offers; a log model named
# `Thing` is a finding its line marker answers.
#
# WORDS, NOT SUBSTRINGS: identifiers are split at camelCase and underscores, so `RequestLog` and
# `error_log` count while `Blog`, `Catalog` and `Dialog` -- real entities -- do not.
RECORD_WORDS = frozenset(
    {"log", "logs", "logger", "audit", "audits", "history", "histories", "error", "errors", "exception"}
    | {"exceptions", "request", "requests", "event", "events", "trace", "traces", "journal", "telemetry"}
    | {"webhook", "webhooks", "incident", "incidents"}
)
_IDENTIFIER_WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
REQUEST_TOKENS = re.compile(
    r"""\$request->\w+\(\s*\)|\$request\b|\$_(?:POST|REQUEST|GET)\b|\breq(?:uest)?\.body\b|\brequest\.(?:data|POST|json|form|GET)\b"""
)
RECORDED_WHOLE = re.compile(
    r"""\b(?:json_encode|serialize|JSON\.stringify|json\.dumps|JsonSerializer\.Serialize|JsonConvert\.SerializeObject)\s*\(\s*"""
    r"""(?:\$request->(?:all|input)\(\s*\)|\$_(?:POST|REQUEST|GET)\b|\breq(?:uest)?\.body\b|\brequest\.(?:data|POST|json|form)\b)"""
)

# ---- ssrf-request-url --------------------------------------------------------------------------

# An optional method string before the URL, as `requests.request("GET", url)` takes one. A
# constant of its own because it holds both quote characters, and a pattern line that is only an
# `rf` triple-quoted string is read as prose by standards_code_lines -- invisible to every rule.
_PY_METHOD = r"""(?:["']\w+["']\s*,\s*)?"""
_JS_URL = rf"""(?:`\$\{{\s*)?{_JS_REQUEST}"""
SSRF_FETCHES = (
    re.compile(rf"\b(?:file_get_contents|fopen|curl_init|get_headers|readfile|simplexml_load_file)\(\s*{_PHP_REQUEST}"),
    re.compile(rf"""\bHttp::(?:get|post|put|patch|head|send)\(\s*{_PHP_REQUEST}"""),
    re.compile(rf"""\bCURLOPT_URL\s*,\s*{_PHP_REQUEST}"""),
    re.compile(
        rf"\b(?:requests|httpx|session|client)\.(?:get|post|put|patch|delete|head|request)\(\s*{_PY_METHOD}{_PY_REQUEST}"
    ),
    re.compile(rf"""\burlopen\(\s*{_PY_REQUEST}"""),
    re.compile(
        rf"\b(?:fetch|got|needle|axios(?:\.(?:get|post|put|patch|delete|head|request))?|https?\.(?:get|request))\(\s*{_JS_URL}"
    ),
    re.compile(rf"""\.(?:GetAsync|GetStringAsync|GetStreamAsync|GetByteArrayAsync|PostAsync)\(\s*{_CS_REQUEST}"""),
    re.compile(rf"""\bnew\s+Uri\(\s*{_CS_REQUEST}"""),
)

ROLE_MESSAGE = (
    "a role or admin flag is read from the request in a signup or profile handler, so the caller "
    "chooses their own privileges -- the audited system let anyone register as an administrator. "
    "Assign the role on the server (a default for signup; only an administrator's own endpoint "
    "may change it)."
)
MASS_MESSAGE = (
    "the whole request body is written into a model with no allow-list, so any field the form "
    "never showed -- a role, a verified flag, an owner id -- becomes writable by adding it to the "
    "request; the audited profile save made users administrators that way. Name the fields: "
    "`$request->validated()`/`only([...])`, a serializer or DTO with explicit fields, or pick "
    "them off the body one by one."
)
SSRF_MESSAGE = (
    "the server fetches a URL taken straight from the request, so a caller can make it read "
    "anything the server can reach -- the cloud metadata endpoint, an internal admin port, "
    "localhost services. Accept an id and look the URL up, or allow only https URLs whose host "
    "is on an explicit list and resolves to a public address."
)


def _matches(patterns: tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def _is_mass_assignment(text: str) -> bool:
    """A whole-body write into a model -- unless the statement records the request rather than
    applying it: a log/audit/history target, or the body serialised into one column."""
    if not _matches(MASS_ASSIGNMENTS, text) or RECORDED_WHOLE.search(text):
        return False
    words = {word.casefold() for word in _IDENTIFIER_WORD.findall(REQUEST_TOKENS.sub(" ", text))}
    return not words & RECORD_WORDS


def _is_self_service(path: Path) -> bool:
    return bool(SELF_SERVICE_PATH.search("/".join(path.parts[-3:])))


def check_request_trust(path: Path, lines: list[str]) -> Iterable[Violation]:
    """All three rules, in one walk. A sink wrapped onto the next line is read with it."""
    if path.suffix not in TRUST_SUFFIXES or is_test_file(path):
        return
    code_lines = list(iter_code_lines(lines, path.suffix))
    self_service = _is_self_service(path)
    for index, (line_number, line) in enumerate(code_lines):
        joined = line if index + 1 >= len(code_lines) else f"{line} {code_lines[index + 1][1].strip()}"
        found: list[tuple[str, str]] = []
        if self_service and _matches(ROLE_READS, line):
            found.append((ROLE_RULE, ROLE_MESSAGE))
        if _is_mass_assignment(line) or (
            _is_mass_assignment(joined) and not _is_mass_assignment(code_lines[index + 1][1])
        ):
            found.append((MASS_ASSIGNMENT_RULE, MASS_MESSAGE))
        if _matches(SSRF_FETCHES, line) or (
            _matches(SSRF_FETCHES, joined) and not _matches(SSRF_FETCHES, code_lines[index + 1][1])
        ):
            found.append((SSRF_RULE, SSRF_MESSAGE))
        for rule, message in found:
            if line_exemption_reason(lines, line_number - 1, rule):
                continue
            yield Violation(
                path=path,
                line=line_number,
                rule=rule,
                message=f"{message} If this line is genuinely safe, say why beside it: "
                f"`standards: {rule} exempt -- <reason>`.",
            )
