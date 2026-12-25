#!/usr/bin/env python3
"""Met à jour les images dynamiques du profil avec les données publiques de GitHub.

Modèles : scripts/*.template.svg   Sorties : assets/*.svg
Bibliothèque standard uniquement. Lancé chaque nuit par .github/workflows/activity.yml.
"""
import json
import math
import os
import pathlib
import re
import sys
import urllib.request
from collections.abc import Callable

ROOT = pathlib.Path(__file__).resolve().parent.parent
ASSETS = ROOT / "assets"
GLYPHS = json.loads((ROOT / "scripts" / "glyphs.json").read_text(encoding="utf-8"))

LOGIN = os.environ.get("GITHUB_REPOSITORY_OWNER", "edouardbautz")
PROJECT = "BDE_Network"
MIN_ACTIVE_DAYS = 30  # en dessous, les chiffres ne sont pas affichés

WHITE, GREY, BLUE, VIOLET = "#F1F2FF", "#A9AECF", "#5B8CFF", "#A66BFF"
GREEN, AMBER = "#4ADE9C", "#FFB454"
MONTHS = (
    "janvier février mars avril mai juin juillet août "
    "septembre octobre novembre décembre"
).split()

CALENDAR_QUERY = """query($login:String!){user(login:$login){contributionsCollection{
contributionCalendar{weeks{contributionDays{contributionCount}}}}}}"""
COMMITS_QUERY = """query($login:String!){user(login:$login){repositories(first:10,
privacy:PUBLIC,isFork:false,ownerAffiliations:OWNER,orderBy:{field:PUSHED_AT,direction:DESC}){
nodes{name defaultBranchRef{target{... on Commit{history(first:40){nodes{
messageHeadline committedDate author{user{login}}}}}}}}}}}"""


# --- accès à GitHub ---------------------------------------------------------

def call(path: str, body: dict | None = None) -> dict:
    request = urllib.request.Request(
        f"https://api.github.com/{path}",
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "User-Agent": LOGIN},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def query_user(query: str) -> dict:
    payload = call("graphql", {"query": query, "variables": {"login": LOGIN}})
    if payload.get("errors") or not payload.get("data", {}).get("user"):
        raise RuntimeError(f"Réponse GitHub inattendue : {payload.get('errors')}")
    return payload["data"]["user"]


def fetch_weeks() -> list[list[int]]:
    """Contributions par jour, groupées par semaine, sur l'année écoulée."""
    calendar = query_user(CALENDAR_QUERY)["contributionsCollection"]["contributionCalendar"]
    return [[d["contributionCount"] for d in w["contributionDays"]] for w in calendar["weeks"]]


def fetch_release() -> tuple[str, str]:
    release = call(f"repos/{LOGIN}/{PROJECT}/releases/latest")
    return release["tag_name"], release["published_at"]


def fetch_tests() -> str | None:
    """Résultat du dernier passage terminé des tests sur la branche principale."""
    runs = call(
        f"repos/{LOGIN}/{PROJECT}/actions/workflows/ci.yml/runs"
        "?branch=main&status=completed&per_page=20"
    )["workflow_runs"]
    return next((r["conclusion"] for r in runs if r["conclusion"] in ("success", "failure")), None)


def fetch_commits() -> list[dict]:
    """Commits publics de l'utilisateur, hors dépôt de profil, du plus récent au plus ancien."""
    commits = []
    for repo in query_user(COMMITS_QUERY)["repositories"]["nodes"]:
        if repo["name"] == LOGIN or not repo["defaultBranchRef"]:
            continue
        for node in repo["defaultBranchRef"]["target"]["history"]["nodes"]:
            if ((node["author"] or {}).get("user") or {}).get("login") == LOGIN:
                commits.append(
                    {"repo": repo["name"], "title": node["messageHeadline"], "date": node["committedDate"]}
                )
    return sorted(commits, key=lambda commit: commit["date"], reverse=True)


# --- dessin -----------------------------------------------------------------

def measure(string: str, size: float, weight: str = "M") -> float:
    glyphs = GLYPHS[weight]
    return sum(glyphs.get(char, glyphs["?"])[0] for char in string) * size / 1000


def text(string: str, x: float, y: float, size: float, fill: str, weight: str = "M", anchor: str = "start") -> str:
    """Texte converti en tracés : GitHub ne charge pas de police externe dans une image."""
    if anchor == "end":
        x -= measure(string, size, weight)
    glyphs, cursor, parts = GLYPHS[weight], 0.0, []
    for char in string:
        advance, path = glyphs.get(char, glyphs["?"])
        if path:
            parts.append(f'<path transform="translate({cursor:.0f})" d="{path}"/>')
        cursor += advance
    scale = size / 1000
    return f'<g transform="translate({x:.1f} {y}) scale({scale:.4f} -{scale:.4f})" fill="{fill}">{"".join(parts)}</g>'


def french_date(iso: str, year: bool = True) -> str:
    y, m, d = (int(part) for part in iso[:10].split("-"))
    label = f"{'1er' if d == 1 else d} {MONTHS[m - 1]}"
    return f"{label} {y}" if year else label


def render(name: str, parts: dict[str, str]) -> None:
    svg = (ROOT / "scripts" / f"{name}.template.svg").read_text(encoding="utf-8")
    for key, value in parts.items():
        svg = svg.replace("{{" + key + "}}", value)
    (ASSETS / f"{name}.svg").write_text(svg, encoding="utf-8")


def draw_bars(totals: list[int]) -> str:
    """Une barre par semaine ; la racine carrée garde les petites semaines lisibles."""
    left, right, base, low, high, bar = 64, 1136, 384, 6, 150, 9
    peak, step, radius = max(totals) or 1, (right - left - bar) / (len(totals) - 1), bar / 2
    bars = []
    for index, total in enumerate(totals):
        height = max(bar, low + (high - low) * math.sqrt(total / peak))
        bars.append(
            f"M{left + index * step:.1f} {base}V{base - height + radius:.1f}"
            f"a{radius} {radius} 0 0 1 {bar} 0V{base}Z"
        )
    return "".join(bars)


def longest_streak(days: list[int]) -> int:
    best = current = 0
    for day in days:
        current = current + 1 if day else 0
        best = max(best, current)
    return best


def draw_stats(days: list[int]) -> str:
    active = sum(1 for day in days if day)
    if active < MIN_ACTIVE_DAYS:
        return ""
    columns = [
        (f"{sum(days):,}".replace(",", " "), "contributions"),
        (str(active), "jours actifs"),
        (str(longest_streak(days)), "jours d'affilée"),
    ]
    out, right = [], 1136.0
    for value, label in reversed(columns):
        width = max(measure(value, 42, "B"), measure(label, 21))
        out.append(text(value, right - width, 112, 42, WHITE, "B"))
        out.append(text(label, right - width, 146, 21, GREY))
        right -= width + 40
    return "".join(out)


def draw_project(tag: str, published: str, tests: str | None) -> dict[str, str]:
    left, width = 48 + measure(PROJECT, 50, "B") + 22, measure(tag, 24, "B") + 32
    badge = (
        f'<rect x="{left:.0f}" y="58" width="{width:.0f}" height="42" rx="21" fill="#231A48" stroke="{VIOLET}" stroke-width="1.5"/>'
        + text(tag, left + 16, 87, 24, WHITE, "B")
    )
    status = text(f"Publiée le {french_date(published)}", 670, 366, 22, GREY)
    if tests:
        color, label = (GREEN, "Tests réussis") if tests == "success" else (AMBER, "Tests en échec")
        start = 1152 - measure(label, 22)
        status += f'<circle cx="{start - 16:.0f}" cy="358" r="6" fill="{color}"/>' + text(label, start, 366, 22, WHITE)
    return {"RELEASE": badge, "STATUS": status}


KINDS = {"feat": ("Ajout", VIOLET), "fix": ("Correctif", BLUE), "perf": ("Performance", GREEN)}


def pick_commits(commits: list[dict], count: int = 3) -> list[dict]:
    """Garde les commits parlants : ni maintenance, ni documentation, ni fusion."""
    chosen = []
    for commit in commits:
        title = re.sub(r"\s*\(#\d+\)$", "", commit["title"])
        match = re.match(r"(\w+)(?:\([^)]*\))?!?:\s*(.+)", title)
        if title.startswith("Merge ") or (match and match[1] not in KINDS):
            continue
        label, color = KINDS[match[1]] if match else ("Commit", GREY)
        title = match[2] if match else title
        chosen.append({**commit, "title": title[:1].upper() + title[1:], "label": label, "color": color})
        if len(chosen) == count:
            break
    return chosen


def draw_commits(commits: list[dict]) -> str:
    if not commits:
        raise RuntimeError("Aucun commit public à afficher")
    rows = []
    for index, commit in enumerate(commits):
        y = 62 + index * 62
        if index:
            rows.append(f'<path d="M48 {y - 39}H1152" stroke="#262A4D" stroke-width="1.5"/>')
        rows.append(f'<circle cx="55" cy="{y - 8}" r="6" fill="{commit["color"]}"/>')
        rows.append(text(commit["label"], 76, y, 23, commit["color"]))
        origin = f"{commit['repo']}, {french_date(commit['date'], year=False)}"
        rows.append(text(origin, 1152, y, 21, GREY, anchor="end"))
        room, title = 1152 - measure(origin, 21) - 32 - 236, commit["title"]
        if measure(title, 24) > room:
            while measure(title + "…", 24) > room:
                title = title[:-1]
            title = title.rstrip() + "…"
        rows.append(text(title, 236, y, 24, WHITE))
    return "".join(rows)


# --- images -----------------------------------------------------------------

def update_hero() -> None:
    weeks = fetch_weeks()
    days = [day for week in weeks for day in week]
    render("hero", {"BARS": draw_bars([sum(week) for week in weeks]), "STATS": draw_stats(days)})


def update_project() -> None:
    render("bde-network", draw_project(*fetch_release(), fetch_tests()))


def update_commits() -> None:
    render("activity", {"ROWS": draw_commits(pick_commits(fetch_commits()))})


def main() -> int:
    """Une image en échec garde sa version précédente et n'empêche pas les autres."""
    failures = 0
    tasks: list[Callable[[], None]] = [update_hero, update_project, update_commits]
    for task in tasks:
        try:
            task()
            print(f"{task.__name__} : ok")
        except Exception as error:  # noqa: BLE001
            failures += 1
            print(f"::error::{task.__name__} : {type(error).__name__} {error}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
