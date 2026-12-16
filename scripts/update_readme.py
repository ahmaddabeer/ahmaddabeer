#!/usr/bin/env python3
"""Refresh the dynamic sections of the profile README from the GitHub API.

Sections (between HTML comment markers in README.md):
  CONTRIB  -> pull requests / issues you opened in repos you do NOT own
  ACTIVITY -> your latest public activity across all repos

Only the standard library is used, so the workflow needs no pip install.
"""
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone

USER = os.environ.get("GH_USER", "ahmaddabeer")
TOKEN = os.environ.get("GITHUB_TOKEN", "")
README = os.environ.get("README_PATH", "README.md")
API = "https://api.github.com"
MAX_PRS = 8
MAX_EVENTS = 8


def api(path, params=None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"{USER}-profile-updater",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def ago(iso):
    then = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    secs = int((datetime.now(timezone.utc) - then).total_seconds())
    for size, unit in ((86400 * 365, "y"), (86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "m")):
        if secs >= size:
            return f"{secs // size}{unit} ago"
    return "just now"


def clean(text, limit=70):
    text = re.sub(r"\s+", " ", text or "").replace("|", "/").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def repo_link(full):
    return f"[{full}](https://github.com/{full})"


def search_count(q):
    return api("/search/issues", {"q": q, "per_page": 1}).get("total_count", 0)


# --------------------------------------------------------------------------- #
# External contributions
# --------------------------------------------------------------------------- #
def build_contrib():
    base = f"author:{USER} -user:{USER}"
    prs = api("/search/issues", {"q": f"{base} type:pr", "sort": "updated", "order": "desc", "per_page": 30})
    items = prs.get("items", [])

    merged = search_count(f"{base} type:pr is:merged")
    opened = search_count(f"{base} type:pr is:open")
    issues = search_count(f"{base} type:issue")

    repos = []
    for it in items:
        name = it["repository_url"].replace(f"{API}/repos/", "")
        if name not in repos:
            repos.append(name)

    if not items and not issues:
        return (
            "> 🌱 No external contributions yet. This section fills itself automatically "
            "as soon as I open a PR or issue in someone else's repository."
        )

    lines = [
        f"**{merged}** merged PRs &nbsp;·&nbsp; **{opened}** open PRs &nbsp;·&nbsp; "
        f"**{issues}** issues reported &nbsp;·&nbsp; **{len(repos)}** repositories",
        "",
        "| Repository | Contribution | Status | Updated |",
        "|---|---|:-:|:-:|",
    ]
    for it in items[:MAX_PRS]:
        name = it["repository_url"].replace(f"{API}/repos/", "")
        if it["pull_request"].get("merged_at"):
            status = "🟣 Merged"
        elif it["state"] == "open":
            status = "🟢 Open"
        else:
            status = "⚪ Closed"
        lines.append(
            f"| {repo_link(name)} | [{clean(it['title'])}]({it['html_url']}) (#{it['number']}) "
            f"| {status} | {ago(it['updated_at'])} |"
        )
    if repos:
        lines += ["", "**Contributed to:** " + " · ".join(repo_link(r) for r in repos[:10])]
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Recent activity
# --------------------------------------------------------------------------- #
def describe(ev):
    t, repo, p = ev["type"], ev["repo"]["name"], ev.get("payload", {})
    r = repo_link(repo)
    if t == "PushEvent":
        n = p.get("size") or len(p.get("commits", [])) or 1
        return f"⬆️ Pushed {n} commit{'s' if n != 1 else ''} to {r}"
    if t == "PullRequestEvent":
        pr = p.get("pull_request", {})
        action = "merged" if pr.get("merged") else p.get("action", "updated")
        return f"🔀 {action.capitalize()} PR [#{pr.get('number')}]({pr.get('html_url', '')}) in {r}"
    if t == "PullRequestReviewEvent":
        pr = p.get("pull_request", {})
        return f"👀 Reviewed PR [#{pr.get('number')}]({pr.get('html_url', '')}) in {r}"
    if t == "IssuesEvent":
        i = p.get("issue", {})
        return f"🐛 {p.get('action', 'updated').capitalize()} issue [#{i.get('number')}]({i.get('html_url', '')}) in {r}"
    if t == "IssueCommentEvent":
        i = p.get("issue", {})
        return f"💬 Commented on [#{i.get('number')}]({i.get('html_url', '')}) in {r}"
    if t == "CreateEvent" and p.get("ref_type") == "repository":
        return f"📦 Created repository {r}"
    if t == "ReleaseEvent":
        rel = p.get("release", {})
        return f"🚀 Released [{rel.get('tag_name', 'new version')}]({rel.get('html_url', '')}) of {r}"
    if t == "ForkEvent":
        return f"🍴 Forked {r}"
    return None


def build_activity():
    events = api(f"/users/{USER}/events/public", {"per_page": 100})
    rows, seen = [], set()
    for ev in events:
        text = describe(ev)
        if not text or text in seen:
            continue
        seen.add(text)
        rows.append(f"- {text} &nbsp;<sub>{ago(ev['created_at'])}</sub>")
        if len(rows) >= MAX_EVENTS:
            break
    return "\n".join(rows) or "_No public activity in the last 90 days._"


# --------------------------------------------------------------------------- #
def replace_block(text, name, body):
    pattern = re.compile(
        rf"(<!--{name}:START-->)(.*?)(<!--{name}:END-->)", re.DOTALL
    )
    if not pattern.search(text):
        sys.exit(f"Marker <!--{name}:START--> / <!--{name}:END--> not found in {README}")
    return pattern.sub(lambda m: f"{m.group(1)}\n{body}\n{m.group(3)}", text)


def main():
    with open(README, encoding="utf-8") as fh:
        text = fh.read()
    text = replace_block(text, "CONTRIB", build_contrib())
    text = replace_block(text, "ACTIVITY", build_activity())
    with open(README, "w", encoding="utf-8") as fh:
        fh.write(text)
    print("README updated.")


if __name__ == "__main__":
    main()

