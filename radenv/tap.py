"""Copyright (C) 2026 Network RADIUS SAS (legal@networkradius.com)

This software may not be redistributed in any form without the prior
written consent of Network RADIUS.

THIS SOFTWARE IS PROVIDED BY THE AUTHOR AND CONTRIBUTORS ``AS IS'' AND
ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
ARE DISCLAIMED.  IN NO EVENT SHALL THE AUTHOR OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS
OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION)
HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY
OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF
SUCH DAMAGE."""

"""
Test Anything Protocol (TAP) version 14 output.  Each state of a test is a
subtest, and each check of a state is one test point in the subtest.
"""

import yaml

from radenv.checks.check import Check

INDENT = "    "


def escape(name: str) -> str:
    """
    Escape a name for a TAP description: TAP 14 reads an unescaped # as the
    start of a directive.
    """
    return name.replace("\\", "\\\\").replace("#", "\\#")


def diagnostics(data: dict, indent: str) -> list[str]:
    """
    Return a TAP YAML diagnostic block, indented below a test point.
    """
    body = yaml.safe_dump(data, sort_keys=False, default_flow_style=False,
                          allow_unicode=True).rstrip("\n").splitlines()
    return ([f"{indent}  ---"] + [f"{indent}  {line}" for line in body]
            + [f"{indent}  ..."])


def check_point(number: int, check: Check, indent: str) -> list[str]:
    """
    Return the test point of one check.
    """
    if check.passed:
        return [f"{indent}ok {number} - {escape(check.name)}"]

    count = {"minimum": check.minimum, "received": check.count}
    if check.maximum is not None:
        count["maximum"] = check.maximum
    data: dict = {}
    if check.count < check.minimum:
        noun = "event" if check.minimum == 1 else "events"
        data["message"] = (f"expected {check.expected_count()} {noun}, "
                           f"received {check.count}")
    data["count"] = count
    if check.failures:
        data["failures"] = [{"reason": f.reason, "received": f.received}
                            if f.received else {"reason": f.reason}
                            for f in check.failures]
    return [f"{indent}not ok {number} - {escape(check.name)}"] + diagnostics(data, indent)


def state_subtest(number: int, name: str, checks: list[Check] | None,
                  reason: str | None, indent: str = "") -> list[str]:
    """
    Return the subtest of one state.  checks is None for a state that did
    not end, which has no results to report: the state is a single failed
    test point, and reason says why the state did not end.
    """
    if checks is None:
        return [f"{indent}not ok {number} - {escape(name)}"] + diagnostics(
            {"message": reason or "the state did not end"}, indent)

    inner = indent + INDENT
    lines = [f"{indent}# Subtest: {escape(name)}"]
    lines.append(f"{inner}1..{len(checks)}")
    for index, check in enumerate(checks, start=1):
        lines += check_point(index, check, inner)
    passed = all(check.passed for check in checks)
    lines.append(f"{indent}{'ok' if passed else 'not ok'} {number} - {escape(name)}")
    return lines


def document(body: list[str]) -> str:
    """
    Return a TAP document: the version line, then the body.
    """
    return "\n".join(["TAP version 14"] + body) + "\n"


def test_body(states: list[tuple[str, list[Check] | None]], reason: str | None,
              indent: str = "") -> list[str]:
    """
    Return the plan and the state subtests of one test.
    """
    lines = [f"{indent}1..{len(states)}"]
    for number, (name, checks) in enumerate(states, start=1):
        lines += state_subtest(number, name, checks, reason, indent)
    return lines


def run_document(tests: list[tuple[str, list[str], bool]]) -> str:
    """
    Return one TAP document for a run, with each test as a subtest.

    Args:
        tests: For each test, the name, the body from test_body() at the
            indent of a subtest, and whether the test passed.
    """
    lines = [f"1..{len(tests)}"]
    for number, (name, body, passed) in enumerate(tests, start=1):
        lines.append(f"# Subtest: {escape(name)}")
        lines += body
        lines.append(f"{'ok' if passed else 'not ok'} {number} - {escape(name)}")
    return document(lines)
