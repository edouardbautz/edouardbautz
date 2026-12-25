#!/usr/bin/env python3
"""Génère la bannière du profil : une barre par semaine de contributions.

Entrée : scripts/hero.template.svg   Sortie : assets/hero.svg
Bibliothèque standard uniquement. Lancé chaque nuit par .github/workflows/activity.yml.
"""
import json
import math
import os
import pathlib
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "scripts" / "hero.template.svg"
OUTPUT = ROOT / "assets" / "hero.svg"

LEFT, RIGHT, BASE = 64, 1136, 384
MIN_HEIGHT, MAX_HEIGHT, BAR = 6, 150, 9
QUERY = """query($login:String!){user(login:$login){contributionsCollection{
contributionCalendar{weeks{contributionDays{contributionCount}}}}}}"""


def fetch_weekly_totals(login: str, token: str) -> list[int]:
    """Retourne le nombre de contributions de chaque semaine de l'année écoulée."""
    body = json.dumps({"query": QUERY, "variables": {"login": login}}).encode()
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        headers={"Authorization": f"Bearer {token}", "User-Agent": login},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    if payload.get("errors") or not payload.get("data", {}).get("user"):
        raise RuntimeError(f"Réponse GitHub inattendue : {payload.get('errors')}")
    calendar = payload["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    return [
        sum(day["contributionCount"] for day in week["contributionDays"])
        for week in calendar["weeks"]
    ]


def draw_bars(totals: list[int]) -> str:
    """Trace les barres ; l'échelle en racine carrée garde les petites semaines lisibles."""
    peak = max(totals) or 1
    step = (RIGHT - LEFT - BAR) / (len(totals) - 1)
    radius = BAR / 2
    bars = []
    for index, total in enumerate(totals):
        height = max(BAR, MIN_HEIGHT + (MAX_HEIGHT - MIN_HEIGHT) * math.sqrt(total / peak))
        x, top = LEFT + index * step, BASE - height + radius
        bars.append(
            f"M{x:.1f} {BASE}V{top:.1f}a{radius} {radius} 0 0 1 {BAR} 0V{BASE}Z"
        )
    return "".join(bars)


def main() -> None:
    login = os.environ.get("GITHUB_REPOSITORY_OWNER", "edouardbautz")
    token = os.environ.get("GITHUB_TOKEN")
    svg = TEMPLATE.read_text(encoding="utf-8")
    if token:
        totals = fetch_weekly_totals(login, token)
    else:  # aperçu local : forme neutre, sans légende
        totals = [round(100 * (0.5 + 0.3 * math.sin(i / 4) + 0.2 * math.sin(i * 1.9)) ** 2) for i in range(53)]
        start, end = svg.index("<!--LEGEND-->"), svg.index("<!--/LEGEND-->")
        svg = svg[:start] + svg[end:]
    OUTPUT.write_text(svg.replace("{{BARS}}", draw_bars(totals)), encoding="utf-8")


if __name__ == "__main__":
    main()
