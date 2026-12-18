"""Cases for role-from-request, mass-assignment and ssrf-request-url (2026-12-18).

The positives are the shapes an audited vendor system was proved to have, in the languages the
pack supports. The negatives pin the boundaries the module docstring draws: an admin screen
that sets roles, Yii's safe-attribute `load()`, a fetch whose host is fixed, a value assigned to
a variable first.

Run: python test_standards_request_trust.py   (or pytest)
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from standards_core import CheckConfig  # noqa: E402
from standards_dispatch import check_source_file  # noqa: E402
from standards_request_trust import (  # noqa: E402
    MASS_ASSIGNMENT_RULE,
    ROLE_RULE,
    SSRF_RULE,
    check_request_trust,
)
from standards_selftest import run_module_tests  # noqa: E402

REASON = "an internal proxy whose callers are other services on the same network, see ADR-12"


def rules(name: str, *lines: str) -> list[str]:
    return [v.rule for v in check_request_trust(Path(name), list(lines))]


# ---- role-from-request -------------------------------------------------------------------------


def test_a_role_from_the_signup_form_is_flagged() -> None:
    assert ROLE_RULE in rules("app/Http/Controllers/RegisterController.php", "$user->role = $request->input('role');")
    assert ROLE_RULE in rules("accounts/signup.py", 'user.role = request.data.get("role", "user")')
    assert ROLE_RULE in rules("routes/profile.ts", "const { name, role } = req.body;")
    assert ROLE_RULE in rules("api/register.ts", "user.isAdmin = req.body.isAdmin;")


def test_an_admin_screen_setting_roles_passes() -> None:
    assert not rules("admin/UsersController.php", "$user->role = $request->input('role');")


# ---- mass-assignment ---------------------------------------------------------------------------


def test_the_whole_body_into_a_model_is_flagged() -> None:
    assert rules("UserController.php", "User::create($request->all());") == [MASS_ASSIGNMENT_RULE]
    assert rules("UserController.php", "$user->fill($_POST)->save();") == [MASS_ASSIGNMENT_RULE]
    assert rules("views.py", "User.objects.create(**request.data)") == [MASS_ASSIGNMENT_RULE]
    assert rules("views.py", "for key, value in request.data.items():") == [MASS_ASSIGNMENT_RULE]
    assert rules("users.ts", "await User.findByIdAndUpdate(id, req.body);") == [MASS_ASSIGNMENT_RULE]
    assert rules("users.ts", "Object.assign(user, req.body);") == [MASS_ASSIGNMENT_RULE]
    assert rules("users.ts", "await prisma.user.update({ where: { id }, data: req.body });") == [MASS_ASSIGNMENT_RULE]
    assert rules("ProfileController.cs", "await TryUpdateModelAsync(user);") == [MASS_ASSIGNMENT_RULE]


def test_keeping_the_request_as_a_record_passes() -> None:
    """Jack, 2026-12-18: the whole request is sometimes stored for logging and error tracking."""
    assert not rules("Middleware.php", "RequestLog::create(['path' => $path, 'body' => $request->all()]);")
    assert not rules("audit.py", "AuditEntry.objects.create(**request.data)")
    assert not rules("errors.ts", "await prisma.errorReport.create({ data: req.body });")
    assert not rules("hooks.ts", "Object.assign(webhookEvent, req.body);")
    assert not rules("Debug.php", "Entry::create(['payload' => json_encode($request->all())]);")
    assert not rules("track.ts", "await db.capture.insert({ raw: JSON.stringify(req.body) });")


def test_a_real_entity_whose_name_merely_contains_log_is_still_flagged() -> None:
    assert rules("BlogController.php", "Blog::create($request->all());") == [MASS_ASSIGNMENT_RULE]
    assert rules("catalog.ts", "await Catalog.create(req.body);") == [MASS_ASSIGNMENT_RULE]


def test_a_wrapped_call_is_reported_once() -> None:
    assert rules("users.ts", "await prisma.user.update({", "  data: req.body,", "});") == [MASS_ASSIGNMENT_RULE]


def test_named_fields_and_framework_allow_lists_pass() -> None:
    assert not rules("UserController.php", "User::create($request->validated());")
    assert not rules("UserController.php", "User::create($request->only(['name', 'email']));")
    assert not rules("SiteController.php", "$model->load(Yii::$app->request->post());")
    assert not rules("users.ts", "await prisma.user.update({ where: { id }, data: { name: req.body.name } });")
    assert not rules("ProfileController.cs", 'await TryUpdateModelAsync(user, "", u => u.Name);')


# ---- ssrf-request-url --------------------------------------------------------------------------


def test_a_fetch_of_a_request_url_is_flagged() -> None:
    assert rules("import.php", "$html = file_get_contents($_GET['url']);") == [SSRF_RULE]
    assert rules("import.php", "$response = Http::get($request->input('url'));") == [SSRF_RULE]
    assert rules("views.py", 'r = requests.get(request.args.get("url"), timeout=5)') == [SSRF_RULE]
    assert rules("import.ts", "const res = await fetch(req.query.url);") == [SSRF_RULE]
    assert rules("import.ts", "const res = await axios.get(`${req.body.feed}`);") == [SSRF_RULE]
    assert rules("ImportController.cs", 'var html = await _http.GetStringAsync(Request.Query["url"]);') == [SSRF_RULE]


def test_a_fixed_host_with_a_request_path_passes() -> None:
    assert not rules("users.ts", "const res = await fetch(`https://api.example.com/users/${req.params.id}`);")
    assert not rules("views.py", 'r = requests.get("https://api.example.com/search", params={"q": request.args["q"]})')


def test_a_line_exemption_and_test_files() -> None:
    assert not rules("proxy.ts", f"// standards: {SSRF_RULE} exempt -- {REASON}", "await fetch(req.query.url);")
    assert not rules("import.test.ts", "await fetch(req.query.url);")


def test_the_dispatcher_reaches_the_request_trust_rules() -> None:
    found = check_source_file(Path("users.js"), ["Object.assign(user, req.body);"], CheckConfig(), {}, Path("."))
    assert MASS_ASSIGNMENT_RULE in {v.rule for v in found}


if __name__ == "__main__":
    sys.exit(run_module_tests(globals(), "request-trust cases"))
