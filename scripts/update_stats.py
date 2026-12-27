"""Render the public repository snapshot using GitHub's REST API."""

import json
import os
from pathlib import Path
from urllib.request import Request, urlopen


def public_source_repositories(owner, token):
    url = f"https://api.github.com/users/{owner}/repos?type=owner&per_page=100"
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"

    while url:
        with urlopen(Request(url, headers=headers), timeout=30) as response:
            repositories = json.load(response)
            links = response.headers.get("Link", "").split(",")
        for repository in repositories:
            if repository["visibility"] == "public" and not repository["fork"]:
                yield repository
        url = next(
            (link.split(">", 1)[0].strip()[1:] for link in links if 'rel="next"' in link),
            None,
        )


def render_stats(repositories):
    stats = [
        (30, "Repositories", len(repositories)),
        (279, "Stars", sum(repo["stargazers_count"] for repo in repositories)),
        (523, "Forks", sum(repo["forks_count"] for repo in repositories)),
    ]
    description = ", ".join(f"{count:,} {label.lower()}" for _, label, count in stats)
    metrics = "\n".join(
        f'    <text x="{x}" y="64" fill="#ffa67d" font-size="38" font-weight="700">{count:,}</text>\n'
        f'    <text x="{x}" y="105" fill="#f3dbcd" font-size="28">{label}</text>'
        for x, label, count in stats
    )
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="760" height="132" viewBox="0 0 760 132" role="img" aria-labelledby="title desc">
  <title id="title">Public GitHub repository totals</title>
  <desc id="desc">{description} across public, non-fork repositories.</desc>
  <rect width="758" height="130" x="1" y="1" rx="14" fill="#1e1a19" stroke="#655047" stroke-width="2"/>
  <path d="M254 25v82m244-82v82" stroke="#655047" stroke-width="1.5"/>
  <g font-family="ui-monospace, SFMono-Regular, Consolas, monospace">
{metrics}
  </g>
</svg>
'''


def main():
    owner = os.environ.get("PROFILE_OWNER", "hmake98")
    repositories = list(public_source_repositories(owner, os.environ.get("GH_TOKEN")))
    output = Path(__file__).resolve().parents[1] / "assets" / "github-stats.svg"
    output.write_text(render_stats(repositories), encoding="utf-8")


if __name__ == "__main__":
    main()
