"""Cases for the authentication rules: password-check-optional, password-literal, jwt-unverified,
otp-lookup-without-user (2026-12-18).

Each positive is the SHAPE a live test proved in an audited vendor login, written in one of the
languages the pack supports. The negatives carry equal weight: the change-password form that
checks the CURRENT password, a frontend reading its own token's expiry, a reset TOKEN looked up
by itself, `input.type === 'password'` -- all correct code this module must never report.

Run: python test_standards_auth.py   (or pytest)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from standards_auth import (  # noqa: E402
    JWT_RULE,
    OPTIONAL_CHECK_RULE,
    OTP_RULE,
    PASSWORD_LITERAL_RULE,
    check_auth_defects,
)
from standards_core import CheckConfig  # noqa: E402
from standards_dispatch import check_source_file  # noqa: E402
from standards_selftest import run_module_tests  # noqa: E402

REASON = "the fixture database for the offline demo kiosk, which has no network and no real users"


def rules(name: str, *lines: str) -> list[str]:
    return [v.rule for v in check_auth_defects(Path(name), list(lines))]


# ---- password-check-optional -----------------------------------------------------------------


def test_php_verify_inside_a_presence_check_is_flagged() -> None:
    assert rules(
        "LoginController.php",
        "if (isset($data['password'])) {",
        "    if (!password_verify($data['password'], $user->password_hash)) {",
        "        return $this->fail();",
        "    }",
        "}",
    ) == [OPTIONAL_CHECK_RULE]


def test_python_and_js_and_csharp_shapes_are_flagged() -> None:
    assert OPTIONAL_CHECK_RULE in rules(
        "views.py", 'if "password" in data:', '    if not check_password(data["password"], user.password):'
    )
    assert OPTIONAL_CHECK_RULE in rules(
        "auth.ts", "if (body.password) {", "  const ok = await bcrypt.compare(body.password, user.hash);"
    )
    assert OPTIONAL_CHECK_RULE in rules(
        "AuthController.cs",
        "if (!string.IsNullOrEmpty(model.Password))",
        "{",
        "    var ok = await _users.CheckPasswordAsync(user, model.Password);",
    )


def test_a_change_password_form_checking_the_current_password_passes() -> None:
    assert not rules(
        "ProfileController.php",
        "if (isset($data['password'])) {",
        "    if (!password_verify($data['current_password'], $user->password_hash)) { return; }",
        "    $user->password_hash = password_hash($data['password'], PASSWORD_DEFAULT);",
        "}",
    )


def test_a_check_on_the_stored_hash_passes() -> None:
    assert not rules("auth.ts", "if (user.passwordHash && (await bcrypt.compare(password, user.passwordHash))) {")


# ---- password-literal --------------------------------------------------------------------------


def test_a_master_password_is_flagged_in_every_language() -> None:
    assert rules("login.php", "if ($password === 'Sesame2024') { $ok = true; }") == [PASSWORD_LITERAL_RULE]
    assert rules("views.py", 'if data["password"] == "Sesame2024":') == [PASSWORD_LITERAL_RULE]
    assert rules("auth.ts", "if (req.body.password === 'Sesame2024') {") == [PASSWORD_LITERAL_RULE]
    assert rules("Auth.cs", 'if (model.Password == "Sesame2024")') == [PASSWORD_LITERAL_RULE]
    assert rules("login.php", "if (hash_equals('Sesame2024', $password)) {") == [PASSWORD_LITERAL_RULE]


def test_comparisons_that_are_not_a_password_pass() -> None:
    assert not rules("Field.tsx", "if (input.type === 'password') {")
    assert not rules("strength.ts", "if (passwordStrength === 'weak') {")
    assert not rules("form.php", "if ($password === '') { return; }")
    assert not rules("form.ts", "if (password !== confirmPassword) {")


def test_test_files_are_skipped() -> None:
    assert not rules("test_login.py", 'assert data["password"] == "Sesame2024"')


# ---- jwt-unverified ----------------------------------------------------------------------------


def test_unverified_decodes_are_flagged() -> None:
    assert rules("auth.py", 'claims = jwt.decode(token, options={"verify_signature": False})') == [JWT_RULE]
    assert rules("auth.py", "claims = jwt.decode(token, verify=False)") == [JWT_RULE]
    assert rules("Jwt.php", "$claims = json_decode(base64_decode(explode('.', $token)[1]), true);") == [JWT_RULE]
    assert rules("auth.py", 'claims = json.loads(base64.urlsafe_b64decode(token.split(".")[1]))') == [JWT_RULE]
    assert rules("auth.ts", "const claims = JSON.parse(Buffer.from(token.split('.')[1], 'base64').toString());") == [
        JWT_RULE
    ]
    assert rules("Startup.cs", "    RequireSignedTokens = false,") == [JWT_RULE]
    assert rules("auth.ts", "jwt.verify(token, key, { algorithms: ['none'] });") == [JWT_RULE]


def test_jsonwebtoken_decode_is_flagged_only_where_the_library_is_imported() -> None:
    assert rules("auth.ts", "import jwt from 'jsonwebtoken';", "const claims = jwt.decode(token);") == [JWT_RULE]
    assert not rules("session.ts", "const claims = jwt.decode(token);")


def test_verified_and_frontend_reads_pass() -> None:
    assert not rules("auth.py", 'claims = jwt.decode(token, key, algorithms=["HS256"])')
    assert not rules("session.ts", "const exp = JSON.parse(atob(token.split('.')[1])).exp;")
    assert not rules("Startup.cs", "    ValidateIssuerSigningKey = false,")


# ---- otp-lookup-without-user -------------------------------------------------------------------


def test_a_code_looked_up_alone_is_flagged() -> None:
    assert rules("LoginController.php", "$user = User::where('otp', $request->otp)->first();") == [OTP_RULE]
    assert rules("views.py", "user = User.objects.get(otp_code=code)") == [OTP_RULE]
    assert rules("auth.ts", "const user = await prisma.user.findFirst({ where: { loginCode: code } });") == [OTP_RULE]
    assert rules("Auth.cs", "var user = await _db.Users.FirstOrDefaultAsync(u => u.OtpCode == code);") == [OTP_RULE]


def test_a_code_looked_up_with_its_user_passes() -> None:
    assert not rules("LoginController.php", "$user = User::where('email', $email)->where('otp', $otp)->first();")
    assert not rules("views.py", "user = User.objects.get(email=email, otp_code=code)")
    assert not rules(
        "Auth.cs", "var u = await _db.Users.FirstOrDefaultAsync(u => u.OtpCode == code && u.Email == email);"
    )


def test_writing_a_code_and_a_reset_token_lookup_pass() -> None:
    assert not rules("LoginController.php", "$user->update(['otp' => $code]);")
    assert not rules("views.py", "reset = PasswordReset.objects.get(token=token)")


# ---- the marker and the dispatcher -------------------------------------------------------------


def test_a_line_exemption_silences_one_rule() -> None:
    assert not rules(
        "kiosk.php",
        f"// standards: {PASSWORD_LITERAL_RULE} exempt -- {REASON}",
        "if ($password === 'Sesame2024') { $ok = true; }",
    )


def test_the_dispatcher_reaches_the_auth_rules() -> None:
    found = check_source_file(Path("login.php"), ["if ($password === 'Sesame2024') {}"], CheckConfig(), {}, Path("."))
    assert PASSWORD_LITERAL_RULE in {v.rule for v in found}


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "authentication-rule cases"))
