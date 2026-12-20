#!/usr/bin/env python3
"""Generate an animated, zero-dependency GitHub telemetry SVG for cheongcode."""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

USERNAME = os.environ.get("GITHUB_USERNAME", "cheongcode")
OUTPUT_PATH = Path(__file__).resolve().parent.parent / "assets" / "stats-card.svg"

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC) {
      totalCount
      nodes {
        stargazerCount
        languages(first: 8, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node {
              name
              color
            }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            contributionCount
            date
          }
        }
      }
    }
  }
}
"""


def fetch_github_data(username: str) -> dict:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        req = urllib.request.Request(
            "https://api.github.com/graphql",
            data=json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": username}}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "User-Agent": "cheongcode-stats-generator",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    else:
        proc = subprocess.run(
            ["gh", "api", "graphql", "-f", f"query={GRAPHQL_QUERY}", "-f", f"login={username}"],
            check=True,
            capture_output=True,
            text=True,
        )
        payload = json.loads(proc.stdout)

    if "errors" in payload:
        raise RuntimeError(f"GitHub GraphQL error: {payload['errors']}")
    return payload["data"]["user"]


def compute_streaks(days: list[dict]) -> tuple[int, int]:
    """Return (current_streak, longest_streak) from ordered contribution days."""
    longest = 0
    running = 0
    for day in days:
        if day["contributionCount"] > 0:
            running += 1
            if running > longest:
                longest = running
        else:
            running = 0

    current = 0
    idx = len(days) - 1
    # If today has 0 commits so far, start counting from yesterday.
    if idx >= 0 and days[idx]["contributionCount"] == 0:
        idx -= 1
    while idx >= 0 and days[idx]["contributionCount"] > 0:
        current += 1
        idx -= 1

    return current, longest


def compute_languages(repo_nodes: list[dict], top_n: int = 6) -> list[tuple[str, float, str]]:
    color_overrides = {
        "#000080": "#5A7CFF",  # Lua default navy is too dark on obsidian backgrounds
    }
    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    for repo in repo_nodes:
        for edge in repo.get("languages", {}).get("edges", []):
            name = edge["node"]["name"]
            raw_color = edge["node"].get("color") or "#8B949E"
            color = color_overrides.get(raw_color.lower(), raw_color)
            totals[name] = totals.get(name, 0) + edge["size"]
            colors[name] = color

    grand_total = sum(totals.values()) or 1
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)
    top = ranked[:top_n]
    return [(name, (size / grand_total) * 100.0, colors[name]) for name, size in top]


def render_svg(data: dict) -> str:
    repos = data["repositories"]
    contrib = data["contributionsCollection"]
    cal = contrib["contributionCalendar"]

    days = [d for w in cal["weeks"] for d in w["contributionDays"]]
    current_streak, longest_streak = compute_streaks(days)
    total_contribs = cal["totalContributions"]
    public_repos = repos["totalCount"]
    langs = compute_languages(repos["nodes"], top_n=6)

    # Weekly activity bars for the last 24 weeks
    recent_weeks = [
        sum(d["contributionCount"] for d in w["contributionDays"])
        for w in cal["weeks"][-24:]
    ]
    max_week = max(recent_weeks) if recent_weeks else 1
    max_week = max(max_week, 1)

    spark_bars = []
    bar_w = 10
    bar_gap = 4.5
    spark_x0 = 28
    spark_base_y = 200
    spark_max_h = 34
    for i, val in enumerate(recent_weeks):
        h = max(3.0, (val / max_week) * spark_max_h) if val > 0 else 2.0
        x = spark_x0 + i * (bar_w + bar_gap)
        y = spark_base_y - h
        ratio = val / max_week
        if val == 0:
            fill = "#1B222C"
        elif ratio < 0.35:
            fill = "#0E4429"
        elif ratio < 0.7:
            fill = "#26A641"
        else:
            fill = "#39D353"
        spark_bars.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w}" height="{h:.1f}" rx="2" fill="{fill}"/>'
        )

    # Stacked horizontal language bar (width = 368px)
    bar_total_w = 368.0
    stacked_rects = []
    cursor_x = 460.0
    for name, pct, color in langs:
        seg_w = max(4.0, (pct / 100.0) * bar_total_w)
        if cursor_x + seg_w > 460.0 + bar_total_w:
            seg_w = max(0.0, 460.0 + bar_total_w - cursor_x)
        if seg_w > 0:
            stacked_rects.append(
                f'<rect x="{cursor_x:.1f}" y="68" width="{seg_w:.1f}" height="8" fill="{escape(color)}"/>'
            )
            cursor_x += seg_w

    # 2-column language legend + individual progress bars
    lang_rows = []
    for idx, (name, pct, color) in enumerate(langs):
        col = idx % 2
        row = idx // 2
        x = 460 + col * 190
        y = 106 + row * 34
        fill_w = max(4.0, min(168.0, (pct / 100.0) * 168.0))
        delay = idx * 0.08
        lang_rows.append(
            f'''<g transform="translate({x}, {y})">
      <circle cx="5" cy="-4" r="4" fill="{escape(color)}"/>
      <text x="16" y="0" fill="#E6EDF3" font-size="12" class="mono">{escape(name)}</text>
      <text x="168" y="0" fill="#8B949E" font-size="11.5" text-anchor="end" class="mono">{pct:.1f}%</text>
      <rect x="0" y="7" width="168" height="4" rx="2" fill="#1B222C"/>
      <rect x="0" y="7" width="{fill_w:.1f}" height="4" rx="2" fill="{escape(color)}" class="bar-grow" style="animation-delay: {delay:.2f}s;"/>
    </g>'''
        )

    synced_date = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 860 228" width="860" height="228" role="img" aria-label="GitHub Telemetry for {escape(USERNAME)}">
  <defs>
    <linearGradient id="statsBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0B0E14"/>
      <stop offset="100%" stop-color="#111620"/>
    </linearGradient>
    <clipPath id="statsClip">
      <rect x="1" y="1" width="858" height="226" rx="12"/>
    </clipPath>
    <clipPath id="stackedClip">
      <rect x="460" y="68" width="368" height="8" rx="4"/>
    </clipPath>
  </defs>

  <style>
    .mono {{ font-family: 'JetBrains Mono', 'Fira Code', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; }}
    .sans {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif; }}

    @keyframes pulse {{
      0%, 100% {{ opacity: 1; }}
      50% {{ opacity: 0.35; }}
    }}
    @keyframes barGrow {{
      0% {{ transform: scaleX(0); opacity: 0.3; }}
      100% {{ transform: scaleX(1); opacity: 1; }}
    }}

    .live-dot {{ animation: pulse 2.4s ease-in-out infinite; }}
    .bar-grow {{ transform-box: fill-box; transform-origin: left center; animation: barGrow 1.1s cubic-bezier(0.22, 1, 0.36, 1) both; }}
  </style>

  <g clip-path="url(#statsClip)">
    <rect x="0" y="0" width="860" height="228" fill="url(#statsBg)"/>

    <!-- Header bar -->
    <rect x="0" y="0" width="860" height="34" fill="#0D1117"/>
    <line x1="0" y1="34" x2="860" y2="34" stroke="#1F2733" stroke-width="1"/>
    <circle cx="24" cy="17" r="3.5" fill="#3FB950" class="live-dot"/>
    <text x="37" y="21" fill="#8B949E" font-size="11" class="mono" letter-spacing="0.8">TELEMETRY // @{escape(USERNAME)}</text>
    <text x="836" y="21" fill="#6E7681" font-size="10.5" text-anchor="end" class="mono">AUTO-SYNCED {synced_date} UTC · ZERO THIRD-PARTY API</text>

    <!-- Center vertical divider -->
    <line x1="428" y1="48" x2="428" y2="210" stroke="#1F2733" stroke-width="1"/>

    <!-- LEFT PANEL: Metrics -->
    <text x="28" y="58" fill="#58A6FF" font-size="11" class="mono" letter-spacing="1.2">ACTIVITY // LAST 12 MONTHS</text>

    <!-- 4 Metric tiles -->
    <g transform="translate(28, 70)">
      <rect x="0" y="0" width="88" height="66" rx="8" fill="#131924" stroke="#212836" stroke-width="1"/>
      <text x="12" y="24" fill="#8B949E" font-size="9.5" class="mono">CONTRIBS</text>
      <text x="12" y="52" fill="#3FB950" font-size="22" font-weight="700" class="mono">{total_contribs}</text>

      <rect x="96" y="0" width="88" height="66" rx="8" fill="#131924" stroke="#212836" stroke-width="1"/>
      <text x="108" y="24" fill="#8B949E" font-size="9.5" class="mono">STREAK</text>
      <text x="108" y="52" fill="#F0F6FC" font-size="22" font-weight="700" class="mono">{current_streak}d</text>

      <rect x="192" y="0" width="88" height="66" rx="8" fill="#131924" stroke="#212836" stroke-width="1"/>
      <text x="204" y="24" fill="#8B949E" font-size="9.5" class="mono">BEST RUN</text>
      <text x="204" y="52" fill="#58A6FF" font-size="22" font-weight="700" class="mono">{longest_streak}d</text>

      <rect x="288" y="0" width="88" height="66" rx="8" fill="#131924" stroke="#212836" stroke-width="1"/>
      <text x="300" y="24" fill="#8B949E" font-size="9.5" class="mono">REPOS</text>
      <text x="300" y="52" fill="#E6EDF3" font-size="22" font-weight="700" class="mono">{public_repos}</text>
    </g>

    <!-- 24-week cadence sparkline -->
    <text x="28" y="158" fill="#6E7681" font-size="10" class="mono" letter-spacing="0.8">WEEKLY CADENCE (24W)</text>
    {"".join(spark_bars)}

    <!-- RIGHT PANEL: Languages -->
    <text x="460" y="58" fill="#58A6FF" font-size="11" class="mono" letter-spacing="1.2">TOP LANGUAGES // PUBLIC REPOS</text>

    <rect x="460" y="68" width="368" height="8" rx="4" fill="#1B222C"/>
    <g clip-path="url(#stackedClip)">
      {"".join(stacked_rects)}
    </g>

    {"".join(lang_rows)}
  </g>

  <rect x="1" y="1" width="858" height="226" rx="12" fill="none" stroke="#212836" stroke-width="1.2"/>
</svg>
'''


def main() -> None:
    data = fetch_github_data(USERNAME)
    svg = render_svg(data)
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(svg, encoding="utf-8")
    print(f"Wrote {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
