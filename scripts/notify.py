"""Emails the Library's maintainer about a submission, through Resend.

Run by .github/workflows/notify.yml on workflow_run of check.yml:

- requested, the pull request's first check (it opened within NEW_WINDOW of
  the run): "New Library submission: <title>"
- completed: "Library check passed/failed: <title>"

(Not pull_request_target, which GitHub now refuses on public repositories.)

It reads only the event and GitHub's API, and never checks out or runs the
submitted code. Needs RESEND_API_KEY and NOTIFY_EMAIL (Actions secrets); without
them it says so and exits cleanly. DRY_RUN=1 prints the email instead of sending.
"""

from __future__ import annotations

import html
import json
import os
import sys
import urllib.request
import uuid
from typing import Any

# notify.linuxlive.com is verified in Resend (its DNS records are in Cloudflare).
SENDER = "linuxlive Library <library@notify.linuxlive.com>"
UA = "linuxlive-library-notify"

# The look of linuxlive.com's emails (src/worker/mail.js in linuxlive-site): a
# light card with the >_ logo, a heading, one orange button. Change both together.
LOGO = "https://linuxlive.com/email/logo.png"
FONT = "-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
MONO = "ui-monospace,SFMono-Regular,Menlo,Consolas,monospace"
INK, MUTED, FAINT, LINE, PAGE, ACCENT = "#121821", "#5b6472", "#8a93a1", "#e6e8ec", "#f3f4f6", "#ff7a1a"


import re

# Gmail turns a bare "linuxlive.com" into its own blue link; ours, in the text's colour, it leaves alone.
DOMAIN = re.compile(r"\b((?:docs\.)?linuxlive\.com)\b(?![\w/.-]*\w)")


def shown(s: str, color: str) -> str:
    return DOMAIN.sub(lambda m: f'<a href="https://{m.group(1)}" style="color:{color};text-decoration:none">{m.group(1)}</a>', html.escape(s))


def email_html(title: str, preheader: str, lead: str, content: str, button: tuple[str, str], footer: str) -> str:
    """One email in linuxlive.com's look. lead, title and footer are text; content is safe HTML."""
    e = html.escape
    href, text = button
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light"><title>{e(title)}</title></head>
<body style="margin:0;padding:0;background:{PAGE}">
<div style="display:none;max-height:0;overflow:hidden">{e(preheader)}{"&#847;&zwnj;&nbsp;" * 80}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAGE}"><tr><td align="center" style="padding:28px 12px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;font-family:{FONT}">
    <tr><td style="padding:0 4px 14px">
      <a href="https://linuxlive.com/library/" style="text-decoration:none"><img src="{LOGO}" width="32" height="32" alt="" style="display:inline-block;vertical-align:middle;border:0;border-radius:8px"><span style="display:inline-block;vertical-align:middle;padding-left:10px;font-family:{MONO};font-size:19px;font-weight:700;color:{INK}">linuxlive</span></a><span style="display:inline-block;vertical-align:middle;padding-left:10px;font-size:13px;color:{MUTED}">Library</span>
    </td></tr>
    <tr><td style="background:#ffffff;border:1px solid {LINE};border-radius:14px;padding:28px 28px 22px">
      <h1 style="margin:0 0 16px;font-size:22px;line-height:1.3;font-weight:700;color:{INK}">{shown(title, INK)}</h1>
      <p style="margin:0 0 18px;font-size:16px;line-height:1.55;color:{INK}">{shown(lead, INK)}</p>
      {content}
      <table role="presentation" cellpadding="0" cellspacing="0" style="margin:18px 0 4px"><tr><td style="border-radius:10px;background:{ACCENT}">
        <a href="{e(href)}" style="display:inline-block;padding:13px 22px;font-family:{FONT};font-size:16px;font-weight:700;color:{INK};text-decoration:none;border-radius:10px">{e(text)}</a>
      </td></tr></table>
    </td></tr>
    <tr><td style="padding:16px 6px 0;font-size:12px;line-height:1.5;color:{FAINT}">{shown(footer, FAINT)}</td></tr>
  </table>
</td></tr></table>
</body></html>"""


def api(path: str) -> Any:
    req = urllib.request.Request(
        f"https://api.github.com{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ.get('GITHUB_TOKEN', '')}",
            "User-Agent": UA,
        },
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        return json.load(res)


def pull_for_run(repo: str, run: dict) -> dict | None:
    """The pull request a check run belongs to: the one whose head is the very
    commit the run checked. GitHub often leaves the run's pull_requests list
    empty (always for forks), and a branch like add-<slug> is reused for every
    update, so the commit is the only unambiguous key."""
    sha = run.get("head_sha")
    for listed in run.get("pull_requests") or []:
        pr = api(f"/repos/{repo}/pulls/{listed['number']}")
        if pr["head"]["sha"] == sha:
            return pr
    owner = (run.get("head_repository") or {}).get("owner", {}).get("login")
    branch = run.get("head_branch")
    if not owner or not branch:
        return None
    for pr in api(f"/repos/{repo}/pulls?state=all&head={owner}:{branch}&per_page=20"):
        if pr["head"]["sha"] == sha:
            return pr
    return None


def distros_in(repo: str, number: int) -> list[str]:
    files = api(f"/repos/{repo}/pulls/{number}/files?per_page=100")
    slugs = {f["filename"].split("/")[1] for f in files if f["filename"].startswith("distros/") and f["filename"].count("/") >= 2}
    return sorted(slugs)


def submitter(pr: dict) -> tuple[str, str | None]:
    """Who a pull request is from: for one linuxlive.com opened (submit/<login>/<slug>
    or member/<handle>/<slug> in this repository), the person it names, else its author.
    Returns (name, GitHub profile URL or None for an email account)."""
    ref = (pr.get("head") or {}).get("ref") or ""
    same = ((pr.get("head") or {}).get("repo") or {}).get("full_name") == ((pr.get("base") or {}).get("repo") or {}).get("full_name")
    parts = ref.split("/")
    if same and len(parts) == 3 and parts[0] == "submit":
        return parts[1], f"https://github.com/{parts[1]}"
    if same and len(parts) == 3 and parts[0] == "member":
        return f"~{parts[1]}", None
    login = pr["user"]["login"]
    return login, f"https://github.com/{login}"


NEW_WINDOW = 600  # seconds: a check requested this soon after the pull request opened is its first


def _when(stamp: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def compose(event_name: str, event: dict, repo: str) -> dict | None:
    """The email for this event, or None when there is nothing to say."""
    run = event.get("workflow_run") or {}
    if event_name == "workflow_run" and event.get("action") == "requested":
        if run.get("event") != "pull_request":
            return None
        pr = pull_for_run(repo, run)
        # Only the first check of a new pull request; later pushes re-run it.
        if not pr or abs(_when(run["created_at"]) - _when(pr["created_at"])) > NEW_WINDOW:
            return None
        subject = f"New Library submission: {pr['title']}"
        who, _ = submitter(pr)
        via = " through linuxlive.com" if who.lower() != pr["user"]["login"].lower() else ""
        lead = f"{who} sent a distro to the Library{via}. Its check is building and boot-testing it now; another email follows when it finishes."
        result = None
    elif event_name == "workflow_run":
        if run.get("event") != "pull_request":
            return None
        conclusion = run.get("conclusion")
        if conclusion not in ("success", "failure", "timed_out"):
            return None  # cancelled (a newer push replaces it), skipped, and so on
        pr = pull_for_run(repo, run)
        if not pr:
            return None
        passed = conclusion == "success"
        subject = f"Library check {'passed' if passed else 'failed'}: {pr['title']}"
        lead = ("It built and passed its boot tests, so it is ready for your review."
                if passed else "Its check failed. The author may push a fix; the run shows what went wrong.")
        result = (passed, run["html_url"])
    else:
        return None

    number = pr["number"]
    slugs = distros_in(repo, number)
    body = (pr.get("body") or "").strip()
    if len(body) > 600:
        body = body[:600].rstrip() + "…"
    e = html.escape
    link = f'style="color:#c2540a"'
    rows = [
        ("Pull request", f'<a href="{e(pr["html_url"])}" {link}>#{number}: {e(pr["title"])}</a>'),
        ("Author", (lambda who, url: f'<a href="{e(url)}" {link}>{e(who)}</a>' if url else f"{e(who)} (signed in with email)")(*submitter(pr))),
        ("Distro folder", e(", ".join(f"distros/{s}/" for s in slugs) or "none")),
    ]
    if result:
        rows.append(("Check", f'<a href="{e(result[1])}" {link}>{"passed" if result[0] else "failed"}</a>'))
    details = (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="font-size:14px;border-collapse:collapse;border-top:1px solid {LINE}">'
        + "".join(f'<tr><td width="120" style="width:120px;padding:9px 10px 9px 0;color:{MUTED};vertical-align:top;border-bottom:1px solid {LINE}">{k}</td>'
                  f'<td style="padding:9px 0;color:{INK};vertical-align:top;border-bottom:1px solid {LINE}">{v}</td></tr>' for k, v in rows)
        + "</table>"
        + (f'<div style="margin:18px 0 0;padding:12px 16px;border-left:3px solid {ACCENT};background:#fafafb;font-size:14px;line-height:1.55;color:{INK}">{shown(body, INK).replace(chr(10), "<br>")}</div>' if body else "")
    )
    button = (result[1], "See the check") if result and not result[0] else (f'{pr["html_url"]}/files', "Review the files")
    html_body = email_html(subject, lead, lead, details, button, "Sent by the linuxlive Library's notify workflow to its maintainer.")
    text_body = "\n".join([lead, "", *(f"{k}: {html.unescape(_strip(v))}" for k, v in rows), "", pr["html_url"]])
    return {"subject": subject, "html": html_body, "text": text_body}


def _strip(fragment: str) -> str:
    out, inside = [], False
    for ch in fragment:
        if ch == "<":
            inside = True
        elif ch == ">":
            inside = False
        elif not inside:
            out.append(ch)
    return "".join(out)


def send(mail: dict, to: str, key: str) -> None:
    # A new X-Entity-Ref-ID each time keeps Gmail from threading these and hiding repeated text.
    payload = json.dumps({"from": SENDER, "to": [to], "subject": mail["subject"], "html": mail["html"], "text": mail["text"],
                          "headers": {"X-Entity-Ref-ID": str(uuid.uuid4())}}).encode()
    req = urllib.request.Request(
        "https://api.resend.com/emails",
        data=payload,
        method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json", "User-Agent": UA},
    )
    with urllib.request.urlopen(req, timeout=20) as res:
        print(f"sent: {mail['subject']} ({json.load(res).get('id')})")


def main() -> int:
    event_name = os.environ.get("GITHUB_EVENT_NAME", "")
    with open(os.environ["GITHUB_EVENT_PATH"], encoding="utf-8") as f:
        event = json.load(f)
    repo = os.environ.get("GITHUB_REPOSITORY", "Eric-Ness/linuxlive-library")
    mail = compose(event_name, event, repo)
    if not mail:
        print("nothing to send for this event")
        return 0
    if os.environ.get("DRY_RUN") == "1":
        print(json.dumps(mail, indent=2))
        return 0
    key, to = os.environ.get("RESEND_API_KEY"), os.environ.get("NOTIFY_EMAIL")
    if not key or not to:
        print("RESEND_API_KEY or NOTIFY_EMAIL is not set; no email sent")
        return 0
    send(mail, to, key)
    return 0


if __name__ == "__main__":
    sys.exit(main())
