"""scripts/notify.py builds each maintainer email without touching GitHub or Resend."""

import sys
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
