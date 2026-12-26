"""Tests for scripts/check_listing.py's folder check.

    python -m unittest discover -s tests
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_listing  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64
LISTING = {
    "name": "Test Distro",
    "author": "someone",
    "tagline": "A distro for the tests.",
    "about": "It exists so the listing check has something to look at.",
    "credits": "Nobody.",
    "license": "MIT",
}
SPLASH_SCRIPT = 'strip = Image("strip.png");\nsprite = Sprite(strip);\n'


class CheckFolderTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.folder = root / "distros" / "test-distro"
        (self.folder / "assets").mkdir(parents=True)
        self._root = check_listing.ROOT
        check_listing.ROOT = root
        self.addCleanup(setattr, check_listing, "ROOT", self._root)
        self.spec = {
            "name": "Test Distro",
            "base": "ubuntu-24.04",
            "desktop": "gnome",
            "branding": {"wallpaper": "assets/wallpaper.png", "logo": "assets/logo.png"},
        }
        self.write("assets/wallpaper.png", PNG)
        self.write("assets/logo.png", PNG)
        self.write("listing.yaml", yaml.safe_dump(LISTING))

    def write(self, rel: str, data: bytes | str) -> None:
        path = self.folder / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode("utf-8") if isinstance(data, str) else data)

    def problems(self) -> list[str]:
        self.write("linuxlive.yaml", yaml.safe_dump(self.spec))
        return check_listing.check_folder("test-distro", None)

    def add_splash(self, images: int = 1) -> None:
        names = [f"assets/splash/frame-{i:02}.png" for i in range(images)]
        self.write("assets/splash/splash.script", SPLASH_SCRIPT)
        for name in names:
            self.write(name, PNG)
        self.spec["branding"]["splash"] = {"script": "assets/splash/splash.script", "images": names}

    def test_plain_folder_passes(self):
        self.assertEqual(self.problems(), [])

    def test_splash_passes(self):
        self.add_splash()
        self.assertEqual(self.problems(), [])

    def test_splash_with_24_images_passes(self):
        self.add_splash(images=24)
        self.assertEqual(self.problems(), [])

    def test_splash_near_8_mb_passes(self):
        # The pipeline's limit is 8 MB for the script and images together.
        self.add_splash(images=4)
        for i in range(4):
            self.write(f"assets/splash/frame-{i:02}.png", PNG + b"\0" * (2 * 1024 * 1024 - 1024))
        self.assertEqual(self.problems(), [])

    def test_splash_script_must_be_named_file(self):
        self.add_splash()
        (self.folder / "assets/splash/splash.script").unlink()
        self.assertEqual(self.problems(), [
            "distros/test-distro: linuxlive.yaml: branding.splash.script 'assets/splash/splash.script' is not a file in this folder",
        ])

    def test_splash_image_must_be_named_file(self):
        self.add_splash()
        self.spec["branding"]["splash"]["images"].append("assets/splash/missing.png")
        self.assertEqual(self.problems(), [
            "distros/test-distro: linuxlive.yaml: branding.splash.images[1] 'assets/splash/missing.png' is not a file in this folder",
        ])

    def test_splash_outside_folder_refused(self):
        self.add_splash()
        self.spec["branding"]["splash"]["script"] = "../other/splash.script"
        self.assertEqual(self.problems(), [
            "distros/test-distro: linuxlive.yaml: branding.splash.script '../other/splash.script' is not a file in this folder",
        ])

    def test_splash_script_must_be_text(self):
        self.add_splash()
        self.write("assets/splash/splash.script", b"\x7fELF\0\0\0")
        self.assertEqual(self.problems(), [
            "distros/test-distro: assets/splash/splash.script: a splash script must be a text file of at most 64 KB",
        ])

    def test_splash_script_size_limit(self):
        self.add_splash()
        self.write("assets/splash/splash.script", "#" * (64 * 1024 + 1))
        self.assertEqual(len(self.problems()), 1)

    def test_splash_image_must_be_png(self):
        self.add_splash()
        self.write("assets/splash/frame-00.png", b"GIF89a")
        self.assertEqual(self.problems(), ["distros/test-distro: assets/splash/frame-00.png is not really a PNG file"])

    def test_script_outside_assets_refused(self):
        self.write("splash.script", SPLASH_SCRIPT)
        self.assertEqual(len(self.problems()), 1)
        self.assertIn("splash.script: only linuxlive.yaml", self.problems()[0])

    def test_dock_passes(self):
        apps = [f"app-{i}" for i in range(10)] + ["org.gnome.Calculator", "org.gimp.GIMP"]
        self.spec["apps"] = apps[:10]
        self.spec["flathub"] = apps[10:]
        self.spec["settings"] = {"dock": apps}
        self.assertEqual(self.problems(), [])

    def test_splash_and_dock_together_pass(self):
        self.add_splash(images=3)
        self.spec["apps"] = ["firefox", "gimp"]
        self.spec["settings"] = {"dock": ["firefox", "gimp"]}
        self.assertEqual(self.problems(), [])

    def list_site(self, site_repo: object) -> list[str]:
        self.write("listing.yaml", yaml.safe_dump({**LISTING, "site_repo": site_repo}))
        return self.problems()

    def test_site_repo_of_the_author_passes(self):
        self.assertEqual(self.list_site("someone/test-distro-site"), [])
        self.assertEqual(self.list_site("Someone/test-distro-site"), [])

    def test_site_repo_of_someone_else_refused(self):
        problems = self.list_site("another-person/test-distro-site")
        self.assertEqual(len(problems), 1)
        self.assertIn("site_repo must be a repository of the listing's author (someone), not of another-person", problems[0])

    def test_site_repo_not_owner_slash_name_refused(self):
        for value in ["test-distro-site", "someone/", "someone/..", "-someone/site", "someone/site/extra", 42]:
            with self.subTest(value=value):
                problems = self.list_site(value)
                self.assertEqual(len(problems), 1)
                self.assertIn("site_repo must be a GitHub repository as owner/name", problems[0])

    def list_with(self, **fields) -> list[str]:
        """The problems of the test listing with some fields changed; None leaves one out."""
        listing = {k: v for k, v in {**LISTING, **fields}.items() if v is not None}
        self.write("listing.yaml", yaml.safe_dump(listing))
        return self.problems()

    def test_website(self):
        for good in ["https://example.org", "https://my-distro.example.org:8443/page?x=1"]:
            with self.subTest(website=good):
                self.assertEqual(self.list_with(website=good), [])
        for bad in ["http://example.org", "https://localhost/", "https://a.localhost", "https://127.0.0.1/", "https://user@example.org/",
                    "https://example", "https://example.org/<b>", "javascript:alert(1)"]:
            with self.subTest(website=bad):
                self.assertEqual(self.list_with(website=bad), ["distros/test-distro: listing.yaml: website must be an https:// address on a domain name, like https://example.org/my-distro"])
        self.assertIn("must be a web address", self.list_with(website=42)[0])
        self.assertIn("website is 220 characters, at most 200", self.list_with(website="https://example.org/" + "a" * 200)[0])

    def test_listing_fields(self):
        self.assertEqual(self.list_with(tagline=None), ["distros/test-distro: listing.yaml: tagline is missing or empty"])
        self.assertEqual(self.list_with(tagline="  "), ["distros/test-distro: listing.yaml: tagline is missing or empty"])
        self.assertEqual(self.list_with(tagline="x" * 100), [])
        self.assertEqual(self.list_with(tagline="x" * 101), ["distros/test-distro: listing.yaml: tagline is 101 characters, at most 100"])
        self.assertEqual(self.list_with(official="yes"), ["distros/test-distro: listing.yaml: unknown field 'official'"])
        self.assertIn("license must be one of CC-BY-4.0,", self.list_with(license="GPL-3.0")[0])

    def test_listing_not_a_mapping_or_not_yaml(self):
        self.write("listing.yaml", "- just\n- a list\n")
        self.assertEqual(self.problems(), ["distros/test-distro: listing.yaml must be a mapping of fields"])
        self.write("listing.yaml", "name: [unclosed")
        self.assertIn("listing.yaml is not valid YAML", self.problems()[0])

    def test_missing_or_broken_spec(self):
        self.assertEqual(check_listing.check_folder("test-distro", None), ["distros/test-distro: linuxlive.yaml is missing"])
        self.write("linuxlive.yaml", "name: [unclosed")
        self.assertIn("linuxlive.yaml is not valid YAML", check_listing.check_folder("test-distro", None)[0])
        (self.folder / "listing.yaml").unlink()
        self.assertIn("distros/test-distro: listing.yaml is missing", check_listing.check_folder("test-distro", None))

    def test_author_must_be_the_pull_request_s(self):
        self.write("linuxlive.yaml", yaml.safe_dump(self.spec))
        self.assertEqual(check_listing.check_folder("test-distro", "SomeOne"), [])
        self.assertEqual(check_listing.check_folder("test-distro", "mallory"),
                         ["distros/test-distro: listing.yaml: author is 'someone', but the pull request is by 'mallory'"])

    def test_folder_names(self):
        for slug, why in [("Bad_Name", "3 to 40 lowercase letters"), ("ab", "3 to 40 lowercase letters"), ("-abc", "3 to 40"), ("testos", "that name is taken")]:
            with self.subTest(slug=slug):
                (check_listing.ROOT / "distros" / slug).mkdir()
                self.assertTrue(any(why in p for p in check_listing.check_folder(slug, None)))

    def test_art_outside_the_folder_refused(self):
        outside = self.folder.parent / "wallpaper.png"
        outside.write_bytes(PNG)
        self.spec["branding"]["wallpaper"] = "../wallpaper.png"
        self.assertEqual(self.problems(), ["distros/test-distro: linuxlive.yaml: branding.wallpaper '../wallpaper.png' is not a file in this folder"])

    def test_scripts_and_files_must_be_there(self):
        self.spec["scripts"] = {"build": ["scripts/build.sh"], "first-boot": ["scripts/gone.sh"]}
        self.spec["files"] = [{"src": "files/motd", "dest": "/etc/motd"}, {"src": "../../etc/passwd", "dest": "/x"}]
        self.write("scripts/build.sh", "#!/bin/sh\n")
        self.write("files/motd", "hello")
        self.assertEqual(self.problems(), [
            "distros/test-distro: linuxlive.yaml: files[1].src '../../etc/passwd' is not a file in this folder",
            "distros/test-distro: linuxlive.yaml: scripts.first-boot[0] 'scripts/gone.sh' is not a file in this folder",
        ])

    def test_scripts_must_be_small_text(self):
        for data in (b"\x7fELF\0", b"#" * (256 * 1024 + 1)):
            self.write("scripts/build.sh", data)
            self.assertEqual(self.problems(), ["distros/test-distro: scripts/build.sh: scripts must be text files of at most 256 KB"])

    def test_folder_size_limit(self):
        self.write("files/big.bin", b"\0" * 4096)
        with mock.patch.object(check_listing, "MAX_BYTES", 4096):
            problems = self.problems()
        self.assertEqual(len(problems), 1)
        self.assertRegex(problems[0], r"the folder holds \d+ bytes, more than 4096")

    def test_symbolic_link_refused(self):
        try:
            os.symlink(self.folder / "listing.yaml", self.folder / "files-link")
        except OSError:
            self.skipTest("this computer does not allow symbolic links")
        self.assertEqual(self.problems(), ["distros/test-distro: files-link is a symbolic link"])


class MainTest(unittest.TestCase):
    """The whole script as the workflows call it, on a git repository of its own."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out, self.summary = self.root / "github-output", self.root / "summary.md"
        patches = [mock.patch.object(check_listing, "ROOT", self.root),
                   mock.patch.dict(os.environ, {"GITHUB_OUTPUT": str(self.out), "GITHUB_STEP_SUMMARY": str(self.summary)})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.git("init", "-q", "-b", "main")
        (self.root / "README.md").write_text("the Library")
        self.add("old-distro")
        self.base = self.commit()

    def git(self, *args: str) -> str:
        who = ["-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
        return subprocess.run(["git", "-C", str(self.root), *who, *args], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self) -> str:
        self.git("add", "README.md", "distros")
        self.git("commit", "-q", "-m", "change")
        return self.git("rev-parse", "HEAD")

    def add(self, slug: str, author: str = "someone", **spec) -> None:
        folder = self.root / "distros" / slug
        (folder / "assets").mkdir(parents=True, exist_ok=True)
        (folder / "assets/logo.png").write_bytes(PNG)
        (folder / "listing.yaml").write_text(yaml.safe_dump({**LISTING, "author": author}), encoding="utf-8")
        (folder / "linuxlive.yaml").write_text(yaml.safe_dump({"name": slug, "branding": {"logo": "assets/logo.png"}, **spec}), encoding="utf-8")

    def remove(self, slug: str) -> None:
        self.git("rm", "-rq", f"distros/{slug}")

    def run_main(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["check_listing.py", *args]), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check_listing.main()
        return code, out.getvalue(), err.getvalue()

    def outputs(self) -> dict:
        return {k: json.loads(v) for k, v in (line.split("=", 1) for line in self.out.read_text(encoding="utf-8").splitlines())}

    def test_pull_request_adding_a_distro(self):
        self.add("new-distro")
        code, out, _ = self.run_main(self.base, self.commit(), "--pr-author", "someone")
        self.assertEqual((code, out), (0, "LISTING OK (build: new-distro; remove: none)\n"))
        self.assertEqual(self.outputs(), {"build": ["new-distro"], "remove": [], "code": []})
        self.assertFalse(self.summary.exists())

    def test_pull_request_ignores_what_main_did_since(self):
        self.git("checkout", "-q", "-b", "pr")
        self.add("new-distro")
        head = self.commit()
        self.git("checkout", "-q", "main")
        self.add("other-distro", author="other")
        base = self.commit()
        # As the workflow has it: the pull request merged into main is checked out.
        self.git("merge", "-q", "-m", "merge", "pr")
        self.assertEqual(self.run_main(base, head, "--pr-author", "someone")[0], 0)
        self.assertEqual(self.outputs()["build"], ["new-distro"])

    def test_pull_request_must_stay_in_one_folder(self):
        self.add("new-distro")
        self.add("second-distro")
        (self.root / "README.md").write_text("changed")
        code, _, err = self.run_main(self.base, self.commit(), "--pr-author", "someone")
        self.assertEqual(code, 1)
        self.assertIn("README.md: a pull request may only change files in one distros/<slug>/ folder", err)
        self.assertIn("one distro per pull request; this one changes new-distro, second-distro", err)
        self.assertFalse(self.out.exists(), "a refused change must name nothing to build")

    def test_pull_request_for_someone_else_s_distro_refused(self):
        self.add("old-distro", version="0.2")
        code, _, err = self.run_main(self.base, self.commit(), "--pr-author", "mallory")
        self.assertEqual(code, 1)
        self.assertIn("the pull request is by 'mallory'", err)

    def test_file_names_outside_ascii(self):
        self.add("new-distro")
        (self.root / "distros/new-distro/assets/café.png").write_bytes(PNG)
        code, _, err = self.run_main(self.base, self.commit(), "--pr-author", "someone")
        self.assertEqual((code, err), (0, ""))

    def test_site_submission_counts_as_the_person_it_names(self):
        self.add("new-distro", author="~jane")
        head = self.commit()
        site = ["--pr-author", "Eric-Ness", "--same-repo", "--head-ref"]
        code, out, _ = self.run_main(self.base, head, *site, "member/jane/new-distro")
        self.assertEqual(code, 0)
        self.assertIn("Submitted from linuxlive.com for ~jane", out)
        code, _, err = self.run_main(self.base, head, *site, "member/jane/other-distro")
        self.assertEqual(code, 1)
        self.assertIn("may only change distros/other-distro/", err)

    def test_push_builds_and_removes(self):
        self.add("new-distro")
        self.add("second-distro")
        self.remove("old-distro")
        (self.root / "README.md").write_text("changed")
        self.assertEqual(self.run_main(self.base, self.commit(), "--many")[0], 0)
        self.assertEqual(self.outputs(), {"build": ["new-distro", "second-distro"], "remove": ["old-distro"], "code": []})

    def test_removing_a_badly_named_folder_deletes_nothing(self):
        # remove=[...] deletes library/<slug>/ from the download host.
        self.add("Bad_Name")
        before = self.commit()
        self.remove("Bad_Name")
        self.assertEqual(self.run_main(before, self.commit(), "--many")[0], 0)
        self.assertEqual(self.outputs()["remove"], [])

    def test_own_code_is_listed_for_the_reviewer(self):
        commit = "a" * 40
        self.add("new-distro", scripts={"build": ["scripts/build.sh"]}, repos=[{"url": "https://github.com/a/b", "commit": commit, "run": "make install"}])
        script = self.root / "distros/new-distro/scripts/build.sh"
        script.parent.mkdir()
        script.write_text("#!/bin/sh\n")
        code, out, _ = self.run_main("--slug", "new-distro")
        self.assertEqual(code, 0)
        self.assertEqual(self.outputs(), {"build": ["new-distro"], "remove": [], "code": ["new-distro"]})
        for text in (out, self.summary.read_text(encoding="utf-8")):
            self.assertIn("script (build): distros/new-distro/scripts/build.sh", text)
            self.assertIn(f"repo: https://github.com/a/b/tree/{commit} runs: make install", text)

    def test_one_folder_by_hand(self):
        self.assertEqual(self.run_main("--slug", "old-distro")[0], 0)
        self.assertEqual(self.outputs()["build"], ["old-distro"])
        code, _, err = self.run_main("--slug", "gone-distro")
        self.assertEqual(code, 1)
        self.assertIn("distros/gone-distro: no such folder", err)

    def test_every_folder(self):
        self.add("new-distro")
        self.assertEqual(self.run_main("--all")[0], 0)
        self.assertEqual(self.outputs()["build"], ["new-distro", "old-distro"])

    def test_needs_commits_or_a_slug(self):
        with self.assertRaises(SystemExit) as stop:
            self.run_main("only-base")
        self.assertEqual(stop.exception.code, 2)


class OwnCodeTest(unittest.TestCase):
    def test_unreadable_specs_have_none(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(check_listing, "ROOT", Path(tmp)):
            self.assertEqual(check_listing.own_code("gone"), [])
            folder = Path(tmp, "distros", "list-spec")
            folder.mkdir(parents=True)
            (folder / "linuxlive.yaml").write_text("- a list")
            self.assertEqual(check_listing.own_code("list-spec"), [])


class SiteSubmissionTest(unittest.TestCase):
    """Pull requests linuxlive.com opens for people: branches submit/<login>/<slug> here."""

    def test_site_branch_counts_as_the_submitter(self):
        self.assertEqual(check_listing.submitted_for("Eric-Ness", "submit/fishfan/fish-linux", True), ("fishfan", "fish-linux"))

    def test_site_account_is_case_blind(self):
        self.assertEqual(check_listing.submitted_for("eric-ness", "submit/a-b/x-os", True), ("a-b", "x-os"))

    def test_fork_branch_never_counts(self):
        self.assertIsNone(check_listing.submitted_for("Eric-Ness", "submit/fishfan/fish-linux", False))

    def test_someone_else_with_a_site_branch_counts_as_themselves(self):
        self.assertIsNone(check_listing.submitted_for("mallory", "submit/fishfan/fish-linux", True))

    def test_other_branches_are_the_author_s_own(self):
        for ref in ("add-fish-linux", "submit/fishfan", "submit/fishfan/Fish", "submit/-x/fish-linux", "xsubmit/fishfan/fish-linux"):
            with self.subTest(ref=ref):
                self.assertIsNone(check_listing.submitted_for("Eric-Ness", ref, True))

    def test_member_branch_counts_as_the_email_account(self):
        self.assertEqual(check_listing.submitted_for("Eric-Ness", "member/jane/fish-linux", True), ("~jane", "fish-linux"))

    def test_member_branch_from_a_fork_or_someone_else_never_counts(self):
        self.assertIsNone(check_listing.submitted_for("Eric-Ness", "member/jane/fish-linux", False))
        self.assertIsNone(check_listing.submitted_for("mallory", "member/jane/fish-linux", True))

    def test_bad_member_branches_are_the_author_s_own(self):
        for ref in ("member/Jane/fish-linux", "member/ja/fish-linux", "member/-jane/fish-linux", "member/jane", "member/~jane/fish-linux", "member/" + "a" * 31 + "/x-os"):
            with self.subTest(ref=ref):
                self.assertIsNone(check_listing.submitted_for("Eric-Ness", ref, True))

    def test_submitters_come_from_the_environment(self):
        old = check_listing.os.environ.get("LIBRARY_SITE_SUBMITTERS")
        check_listing.os.environ["LIBRARY_SITE_SUBMITTERS"] = "linuxlive-com[bot], Other"
        try:
            self.assertEqual(check_listing.submitted_for("other", "submit/fishfan/fish-linux", True), ("fishfan", "fish-linux"))
            self.assertIsNone(check_listing.submitted_for("Eric-Ness", "submit/fishfan/fish-linux", True))
        finally:
            if old is None:
                del check_listing.os.environ["LIBRARY_SITE_SUBMITTERS"]
            else:
                check_listing.os.environ["LIBRARY_SITE_SUBMITTERS"] = old


class LibraryFoldersTest(unittest.TestCase):
    def test_every_listed_distro_passes(self):
        for folder in sorted((check_listing.ROOT / "distros").iterdir()):
            if folder.is_dir():
                with self.subTest(slug=folder.name):
                    self.assertEqual(check_listing.check_folder(folder.name, None), [])


if __name__ == "__main__":
    unittest.main()
