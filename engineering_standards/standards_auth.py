#!/usr/bin/env python3
"""Authentication that can be skipped, guessed or forged -- the decidable shapes.

Rules here:
  password-check-optional   the password is verified only when the request carries it
  password-literal          a password compared against a string written in the source
  jwt-unverified            a JSON Web Token read without checking its signature
  otp-lookup-without-user   a one-time code looked up by the code alone

THE CASE (external audit of a vendor-built system, 2026-12-18). Each rule here is a defect a
live test proved in that system's login and token handling: the login handler verified the
password inside a block guarded by "is a password field present?", so a request without the
field logged in as anyone; a fixed master password was accepted for every account; the token
middleware base64-decoded the payload segment and trusted its claims, so an edited token
was an admin token; and the e-mail login code was looked up by the code alone, so guessing any
live six-digit code signed in as whoever it belonged to. The vendor wrote it in Go, which the
pack does not support (Jack, 2026-12-18: "just the types of errors or security issues") -- so
these are the same DEFECTS in the languages the pack does: PHP, C#, Python, TypeScript/JS.

WHY THE SCANNER. None of these is a symbol an analyzer can ban: `password_verify`, `jwt.decode`
and `where('otp', ...)` are all legitimate calls. The defect is the shape around them, which is
what this scanner reads. Every pattern is written to stay quiet -- a rule that fires on good code
is exempted wholesale -- and each says below what it deliberately does not flag.

NOT CONFIG-GATED, LINE-EXEMPTABLE, and TEST FILES ARE SKIPPED: a test compares a password to a
literal, decodes a token to look at it, and looks a code up to assert on it, on purpose.

SKIPPED FROM THE AUDIT'S LIST: "a record fetched by an id from the request with no owner
filter". Whether a query is scoped to its owner is decided by a global query filter, a policy,
a middleware or a join several lines away -- not decidable from the statement, so it stays with
claude/rules/access-control.md and /code-review.

Source of truth: engineering-standards/engineering_standards/standards_auth.py
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from standards_core import Violation, iter_code_lines
from standards_exemptions import line_exemption_reason
from standards_layout import is_test_file
from standards_scope import SCRIPT_SUFFIXES

OPTIONAL_CHECK_RULE = "password-check-optional"
PASSWORD_LITERAL_RULE = "password-literal"  # noqa: S105  (a RULE NAME, not a credential)
JWT_RULE = "jwt-unverified"
OTP_RULE = "otp-lookup-without-user"

AUTH_SUFFIXES = (".php", ".cs", ".razor", ".py", *SCRIPT_SUFFIXES)

# How many code lines after a guard its block is read for the verify call. A login handler's
# verify sits within a few lines of the field check; further than this is another statement.
GUARDED_BLOCK_LINES = 6

# ---- password-check-optional -------------------------------------------------------------------
#
# A condition that asks whether the request CARRIES a password field, with the verification of
# THAT field inside the block. Omit the field and the verify never runs. The field name must be
# the same in both places: `if (isset($data['password'])) { verify($data['current_password']) }`
# is a change-password form demanding the current password, and is correct.

_FIELD = r"(?P<field>\w*(?i:pass)\w*)"
PRESENCE_GUARDS = (
    # PHP: isset / !empty on an array key, Laravel has()/filled(), a bare property test.
    re.compile(rf"""\bif\s*\(\s*(?:isset|!\s*empty)\s*\(\s*\$[^)]*\[\s*['"]{_FIELD}['"]\s*\]"""),
    re.compile(rf"""\bif\s*\(\s*\$[\w\->]+->(?:has|filled)\s*\(\s*['"]{_FIELD}['"]"""),
    # Python: "password" in data / data.get("password") / data["password"] / form.password
    re.compile(rf"""\bif\s+["']{_FIELD}["']\s+in\s+\w"""),
    re.compile(rf"""\bif\s+[\w.]+\.get\(\s*["']{_FIELD}["']\s*\)\s*:"""),
    # JS/TS: if (body.password) / if (body.password && ...) / if ('password' in body)
    re.compile(rf"""\bif\s*\(\s*[\w.?]+\.{_FIELD}\s*(?:\)|&&)"""),
    re.compile(rf"""\bif\s*\(\s*["']{_FIELD}["']\s+in\s+\w"""),
    # C#: !string.IsNullOrEmpty(model.Password) / model.Password != null
    re.compile(rf"""\bif\s*\(\s*!\s*string\.IsNullOr(?:Empty|WhiteSpace)\(\s*[\w.]+\.{_FIELD}\s*\)"""),
    re.compile(rf"""\bif\s*\(\s*[\w.]+\.{_FIELD}\s*!=\s*null"""),
)
VERIFY_CALL = re.compile(
    r"\b(?:password_verify|check_password|checkpw|verify_password|validatePassword|compareSync|"
    r"bcrypt\.compare|argon2\.verify|Hash::check|VerifyHashedPassword|CheckPassword\w*|"
    r"PasswordSignIn\w*|ValidatePassword)\s*\(",
    re.IGNORECASE,
)

# ---- password-literal ------------------------------------------------------------------------
#
# `$password === 'Sesame2024'` is a master password: it works for every account, it is in git
# forever, and nobody rotates it. The variable's own name must BE a password (`password`,
# `pwd`, `adminPassword`) -- not `passwordStrength === 'weak'`, not `input.type === 'password'`.

_LITERAL = r"""(?P<q>["'])(?P<literal>[^"'\n]{4,})(?P=q)"""
_OPERAND = r"""(?P<operand>[$\w.\->\[\]'"]+?)"""
LITERAL_COMPARISONS = (
    re.compile(rf"{_OPERAND}\s*(?:===|!==|==|!=)\s*{_LITERAL}"),
    re.compile(rf"{_LITERAL}\s*(?:===|!==|==|!=)\s*{_OPERAND}(?=[\s);&|]|$)"),
    re.compile(rf"{_OPERAND}\.Equals\(\s*{_LITERAL}"),
    re.compile(rf"\b(?:hash_equals|strcmp)\(\s*{_LITERAL}\s*,\s*{_OPERAND}\s*\)"),
    re.compile(rf"\b(?:hash_equals|strcmp)\(\s*{_OPERAND}\s*,\s*{_LITERAL}"),
)
_LAST_NAME = re.compile(r"([A-Za-z_]\w*)\W*$")
PASSWORD_NAME = re.compile(r"^(?:\w*_)?(?:password|passwd|pwd|pass|passcode)$|password$", re.IGNORECASE)

# ---- jwt-unverified ----------------------------------------------------------------------------
#
# Reading a token's claims is trusting them unless the signature was checked first. Each pattern
# is a spelling that reads WITHOUT checking. Deliberately not flagged: `atob(token.split('.')[1])`
# in a browser (a frontend reading its own token's expiry decides nothing), C#'s `ReadJwtToken`
# (routinely used after the middleware validated), and `ValidateIssuerSigningKey = false`, which
# despite its name leaves signature validation on.
JWT_UNVERIFIED = (
    # The labels name each shape in words, never in its own syntax: a label spelling the shape
    # is a line of this module the detector reads back as a finding.
    (re.compile(r"\bjwt\.decode\([^)]*verify\s*=\s*False"), "PyJWT's decode with verification turned off"),
    (re.compile(r"""["']verify_signature["']\s*:\s*False"""), "PyJWT's decode with signature checking turned off"),
    (re.compile(r"""\balgorithms?\s*[=:]\s*\[?\s*["']none["']""", re.IGNORECASE), "the unsigned 'none' algorithm"),
    (re.compile(r"\bRequireSignedTokens\s*=\s*false\b"), "a validator told to accept unsigned tokens"),
    (re.compile(r"\bSignatureValidator\s*="), "a hand-written signature validator"),
    (
        re.compile(r"""\bbase64_decode\(\s*(?:strtr\(\s*)?explode\(\s*['"]\.['"]\s*,[^)]*\)\s*\[\s*1\s*\]"""),
        "the payload segment base64-decoded by hand",
    ),
    (
        re.compile(r"""\b(?:urlsafe_)?b64decode\([^)]*\.split\(\s*["']\.["']\s*\)\s*\[\s*1\s*\]"""),
        "the payload segment base64-decoded by hand",
    ),
    (
        re.compile(r"""\bBuffer\.from\(\s*[\w.]+\.split\(\s*['"]\.['"]\s*\)\s*\[\s*1\s*\]"""),
        "the payload segment base64-decoded by hand",
    ),
)
# `jsonwebtoken`'s decode() never verifies; only flagged in a file that imports that library.
JSONWEBTOKEN_DECODE = re.compile(r"\bjwt\.decode\s*\(")
JSONWEBTOKEN_IMPORT = re.compile(r"""['"]jsonwebtoken['"]""")

# ---- otp-lookup-without-user ------------------------------------------------------------------
#
# A six-digit code has a million values. Looked up by itself, ANY live code matches ANY account,
# so an attacker guesses codes rather than one user's code -- and with many codes outstanding the
# odds per guess multiply. The lookup must name the user too. Long random reset TOKENS are not
# flagged: their whole point is that the token alone is the secret.
_OTP_KEY = (
    r"(?:otp|otp_?code|one_?time_?code|login_?code|verification_?code|sms_?code|pin_?code|"
    r"reset_?code|email_?code|auth_?code|mfa_?code|two_?factor_?code)"
)
OTP_LOOKUPS = (
    re.compile(rf"""\bwhere\w*\(\s*['"]{_OTP_KEY}['"]""", re.IGNORECASE),
    # A PHP array condition only inside a lookup: `update(['otp' => $code])` WRITES a code.
    re.compile(rf"""\b(?:find\w*|where|first\w*|exists|count)\(\s*\[\s*['"]{_OTP_KEY}['"]\s*=>""", re.IGNORECASE),
    re.compile(rf"""\b(?:filter|filter_by|get|find\w*|first\w*)\([^)]*\b{_OTP_KEY}\s*=(?!=)""", re.IGNORECASE),
    re.compile(rf"""\b(?:find\w*|where|first\w*)\(\s*\{{[^}}]*\b{_OTP_KEY}\s*:""", re.IGNORECASE),
    re.compile(rf"""=>\s*\w+\.{_OTP_KEY}\s*==""", re.IGNORECASE),
)
USER_KEY = re.compile(
    r"""(?i)(?:['"](?:email|e_?mail|user_?id|username|phone|mobile|account_?id)['"]"""
    r"""|\b(?:email|user_?id|username|phone|mobile|account_?id)\s*[:=]"""
    r"""|\.(?:email|user_?id|username|phone(?:_?number)?|mobile)\s*==)"""
)
OTP_STATEMENT_LINES = 2


def _window(code_lines: list[tuple[int, str]], index: int, after: int) -> str:
    return " ".join(line.strip() for _, line in code_lines[index : index + 1 + after])


def _optional_check(code_lines: list[tuple[int, str]], index: int) -> str | None:
    line = code_lines[index][1]
    for guard in PRESENCE_GUARDS:
        match = guard.search(line)
        if match is None:
            continue
        field = match.group("field")
        # `if (user.passwordHash && compare(password, user.passwordHash))` tests the STORED hash:
        # an account without one simply cannot log in this way, which is correct.
        if "hash" in field.casefold():
            continue
        block = code_lines[index : index + 1 + GUARDED_BLOCK_LINES]
        if any(VERIFY_CALL.search(text) and re.search(rf"\b{re.escape(field)}\b", text) for _, text in block):
            return (
                f"the password is verified only inside a check that `{field}` is present, so a "
                f"request that leaves the field out skips the verification -- the audited login "
                f"accepted any account that way. Reject a missing or empty password FIRST, then "
                f"verify unconditionally."
            )
    return None


def _password_literal(line: str) -> str | None:
    for pattern in LITERAL_COMPARISONS:
        for match in pattern.finditer(line):
            name = _LAST_NAME.search(match.group("operand"))
            if name and PASSWORD_NAME.search(name.group(1)):
                return (
                    f"`{name.group(1)}` is compared with a string written in the source -- a master "
                    f"password that opens every account, lives in git forever and is never rotated. "
                    f"Remove it; verify against the stored hash only. A support login is an "
                    f"impersonation feature with its own audit trail, never a shared password."
                )
    return None


def _jwt(line: str, imports_jsonwebtoken: bool) -> str | None:
    for pattern, what in JWT_UNVERIFIED:
        if pattern.search(line):
            return what
    if imports_jsonwebtoken and JSONWEBTOKEN_DECODE.search(line):
        return "`jsonwebtoken`'s `decode()`, which never verifies"
    return None


def _otp(code_lines: list[tuple[int, str]], index: int) -> bool:
    window = _window(code_lines, index, OTP_STATEMENT_LINES)
    return any(pattern.search(code_lines[index][1]) for pattern in OTP_LOOKUPS) and not USER_KEY.search(window)


def check_auth_defects(path: Path, lines: list[str]) -> Iterable[Violation]:
    """All four rules, in one walk of the file's code lines."""
    if path.suffix not in AUTH_SUFFIXES or is_test_file(path):
        return
    code_lines = list(iter_code_lines(lines, path.suffix))
    imports_jsonwebtoken = path.suffix in SCRIPT_SUFFIXES and any(
        JSONWEBTOKEN_IMPORT.search(line) for _, line in code_lines
    )
    for index, (line_number, line) in enumerate(code_lines):
        found: list[tuple[str, str]] = []
        optional = _optional_check(code_lines, index)
        if optional:
            found.append((OPTIONAL_CHECK_RULE, optional))
        literal = _password_literal(line)
        if literal:
            found.append((PASSWORD_LITERAL_RULE, literal))
        jwt = _jwt(line, imports_jsonwebtoken)
        if jwt:
            found.append((JWT_RULE, _jwt_message(jwt)))
        if _otp(code_lines, index):
            found.append((OTP_RULE, OTP_MESSAGE))
        for rule, message in found:
            if line_exemption_reason(lines, line_number - 1, rule):
                continue
            yield Violation(path=path, line=line_number, rule=rule, message=f"{message} {_exempt_hint(rule)}")


def _jwt_message(what: str) -> str:
    return (
        f"this reads a JSON Web Token through {what}, so its claims are trusted without checking "
        f"the signature: anyone can edit the payload -- a user id, a role -- and be believed. The "
        f"audited system decoded the payload segment by hand and treated an edited token as an "
        f"admin's. Verify with the library's verify call and a pinned algorithm list before "
        f"reading any claim."
    )


OTP_MESSAGE = (
    "a one-time code is looked up by the code alone, so ANY outstanding code matches ANY account: "
    "an attacker guesses codes, not one user's code, and every pending login multiplies the odds. "
    "The audited system signed in whoever a guessed six-digit code belonged to. Look the code up "
    "together with the user it was issued to (email, user id), and limit attempts per user."
)


def _exempt_hint(rule: str) -> str:
    return f"If this line is genuinely safe, say why beside it: `standards: {rule} exempt -- <reason>`."
