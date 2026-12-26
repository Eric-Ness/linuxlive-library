"""scripts/notify.py builds each maintainer email without touching GitHub or Resend."""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import notify  # noqa: E402

LIB = {"full_name": "Eric-Ness/linuxlive-library"}


def pull(ref="member/jane/fish-linux", repo=LIB, created="2026-12-11T16:34:05Z"):
    return {"number": 41, "title": "Add Fish Linux", "html_url": "https://github.com/Eric-Ness/linuxlive-library/pull/41",
            "user": {"login": "Eric-Ness"}, "created_at": created, "head": {"ref": ref, "repo": repo}, "base": {"repo": LIB},
            "body": "Fish everywhere.\n\nSubmitted from linuxlive.com by ~jane: https://linuxlive.com/build/?id=jane-abc"}


def run(**kw):
    return {"event": "pull_request", "created_at": "2026-12-11T16:34:10Z", "html_url": "https://github.com/run/1", "head_sha": "x", **kw}


class Notify(unittest.TestCase):
    def setUp(self):
        self.api, self.pull_for_run = notify.api, notify.pull_for_run
        notify.api = lambda path: [{"filename": "distros/fish-linux/linuxlive.yaml"}] if path.endswith("/files?per_page=100") else {}
        self.pr = pull()
        notify.pull_for_run = lambda repo, r: self.pr

    def tearDown(self):
        notify.api, notify.pull_for_run = self.api, self.pull_for_run

    def compose(self, action, **kw):
        return notify.compose("workflow_run", {"action": action, "workflow_run": run(**kw)}, "Eric-Ness/linuxlive-library")

    def test_new_submission_names_the_member(self):
        m = self.compose("requested")
        self.assertEqual(m["subject"], "New Library submission: Add Fish Linux")
        self.assertIn("~jane sent a distro to the Library through", m["text"])
        self.assertIn("https://linuxlive.com/email/logo.png", m["html"])
        self.assertIn("~jane (signed in with email)", m["html"])

    def test_only_the_first_check_is_new(self):
        self.assertIsNone(self.compose("requested", created_at="2026-12-11T18:00:00Z"))
        self.assertIsNone(self.compose("requested", event="push"))

    def test_check_results(self):
        passed = self.compose("completed", conclusion="success")
        failed = self.compose("completed", conclusion="failure")
        self.assertEqual(passed["subject"], "Library check passed: Add Fish Linux")
        self.assertIn("Review the files", passed["html"])
        self.assertEqual(failed["subject"], "Library check failed: Add Fish Linux")
        self.assertIn("See the check", failed["html"])
        self.assertIsNone(self.compose("completed", conclusion="cancelled"))

    def test_submitter(self):
        self.assertEqual(notify.submitter(pull("submit/bob/x")), ("bob", "https://github.com/bob"))
        self.assertEqual(notify.submitter(pull("member/jane/x")), ("~jane", None))
        # A fork's branch named like the site's is just its author's.
        self.assertEqual(notify.submitter(pull("member/jane/x", {"full_name": "evil/linuxlive-library"})), ("Eric-Ness", "https://github.com/Eric-Ness"))

    def test_no_bare_domain_for_gmail_to_restyle(self):
        html = self.compose("requested")["html"]
        import re
        # The hidden preview text is only ever shown as plain text, in the inbox list.
        body = re.sub(r'<div style="display:none[^>]*>[^<]*</div>', "", html.split("<body", 1)[1])
        shown = re.sub(r"<[^>]+>", " ", re.sub(r"<a [^>]*>[^<]*</a>", "", body))
        # The pull request's own text keeps its URL; only bare names are a problem.
        self.assertNotRegex(shown.replace("https://linuxlive.com/build/?id=jane-abc", ""), r"linuxlive\.com")

    def test_long_pull_request_text_is_cut_and_escaped(self):
        self.pr["body"] = "<script>alert(1)</script>" + "x" * 700
        page = self.compose("requested")["html"]
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("x…</div>", page)
        self.assertNotIn("x" * 600, page)

    def test_nothing_without_a_pull_request_or_for_other_events(self):
        self.pr = None
        self.assertIsNone(self.compose("requested"))
        self.assertIsNone(self.compose("completed", conclusion="success"))
        self.assertIsNone(self.compose("completed", conclusion="success", event="push"))
        self.assertIsNone(notify.compose("push", {}, "a/b"))


class PullForRun(unittest.TestCase):
    """GitHub's lists are matched by the exact commit the run checked."""

    def find(self, answers: dict, **kw):
        asked = []

        def api(path):
            asked.append(path)
            return answers[path]

        with mock.patch.object(notify, "api", api):
            return notify.pull_for_run("a/b", {"head_sha": "new", **kw}), asked

    def test_listed_pull_request(self):
        pr = {"head": {"sha": "new"}}
        self.assertEqual(self.find({"/repos/a/b/pulls/7": pr}, pull_requests=[{"number": 7}])[0], pr)

    def test_fork_found_by_branch_and_commit(self):
        old, new = {"head": {"sha": "old"}}, {"head": {"sha": "new"}}
        by_branch = "/repos/a/b/pulls?state=all&head=fishfan:add-fish&per_page=20"
        fork = {"head_repository": {"owner": {"login": "fishfan"}}, "head_branch": "add-fish"}
        self.assertEqual(self.find({by_branch: [old, new]}, **fork), (new, [by_branch]))
        self.assertIsNone(self.find({by_branch: [old]}, **fork)[0])
        self.assertEqual(self.find({"/repos/a/b/pulls/7": old, by_branch: [new]}, pull_requests=[{"number": 7}], **fork)[0], new)

    def test_deleted_fork(self):
        self.assertEqual(self.find({}, head_repository=None, head_branch="add-fish"), (None, []))


class Requests(unittest.TestCase):
    """What goes to GitHub and Resend; nothing is really sent."""

    def setUp(self):
        self.sent = []

        def urlopen(req, timeout):
            self.sent.append(req)
            return io.BytesIO(b'{"id": "mail-1"}')

        patch = mock.patch.object(notify.urllib.request, "urlopen", urlopen)
        patch.start()
        self.addCleanup(patch.stop)

    def test_github(self):
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "made-up"}):
            self.assertEqual(notify.api("/repos/a/b"), {"id": "mail-1"})
        self.assertEqual(self.sent[0].full_url, "https://api.github.com/repos/a/b")
        self.assertEqual(self.sent[0].get_header("Authorization"), "Bearer made-up")

    def test_resend(self):
        mail = {"subject": "Hello", "html": "<p>Hello</p>", "text": "Hello"}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            notify.send(mail, "me@example.org", "made-up")
            notify.send(mail, "me@example.org", "made-up")
        first, second = (json.loads(r.data) for r in self.sent)
        self.assertEqual((self.sent[0].full_url, self.sent[0].method), ("https://api.resend.com/emails", "POST"))
        self.assertEqual({k: first[k] for k in ("to", "subject", "text")}, {"to": ["me@example.org"], "subject": "Hello", "text": "Hello"})
        # The same id twice would make Gmail thread them and hide the repeated text.
        self.assertNotEqual(first["headers"]["X-Entity-Ref-ID"], second["headers"]["X-Entity-Ref-ID"])
        self.assertIn("sent: Hello (mail-1)", out.getvalue())


class Main(unittest.TestCase):
    MAIL = {"subject": "Hello", "html": "h", "text": "t"}

    def run_main(self, mail, **env):
        with tempfile.TemporaryDirectory() as tmp:
            event = Path(tmp, "event.json")
            event.write_text('{"action": "requested"}', encoding="utf-8")
            env = {"GITHUB_EVENT_NAME": "workflow_run", "GITHUB_EVENT_PATH": str(event), "GITHUB_REPOSITORY": "a/b", **env}
            with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(notify, "compose", return_value=mail) as compose, \
                    mock.patch.object(notify, "send") as send, contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(notify.main(), 0)
            compose.assert_called_once_with("workflow_run", {"action": "requested"}, "a/b")
            return send, out.getvalue()

    def test_sends(self):
        send, _ = self.run_main(self.MAIL, RESEND_API_KEY="made-up", NOTIFY_EMAIL="me@example.org")
        send.assert_called_once_with(self.MAIL, "me@example.org", "made-up")

    def test_sends_nothing(self):
        both = {"RESEND_API_KEY": "made-up", "NOTIFY_EMAIL": "me@example.org"}
        for mail, env, says in [(None, both, "nothing to send"), (self.MAIL, {**both, "DRY_RUN": "1"}, '"subject": "Hello"'),
                                (self.MAIL, {"NOTIFY_EMAIL": "me@example.org"}, "is not set"), (self.MAIL, {"RESEND_API_KEY": "made-up"}, "is not set")]:
            with self.subTest(says=says, env=sorted(env)):
                send, out = self.run_main(mail, **env)
                send.assert_not_called()
                self.assertIn(says, out)


if __name__ == "__main__":
    unittest.main()
