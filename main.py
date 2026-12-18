import datetime as dt
import html
import os
import requests
from dotenv import load_dotenv

load_dotenv()

USERNAME = os.getenv("GITHUB_USER", "bp2881")
TOKEN = os.getenv("GITHUB_TOKEN")

# Filter out boilerplate/markup so your systems + ML stack stands out
EXCLUDE = {"HTML", "CSS", "JavaScript", "Hack", "PHP", "Jupyter Notebook"}
MERGE = {"CMake": "C++", "Makefile": "C++"}
TOP_N = 8

LANG_COLORS = {
    "Python": "#3572A5",
    "C++": "#f34b7d",
    "C": "#555555",
    "Rust": "#dea584",
    "P4": "#7055b5",
    "Shell": "#89e051",
    "Java": "#b07219",
    "Go": "#00ADD8",
    "TypeScript": "#3178c6",
    "JavaScript": "#f1e05a",
    "PHP": "#4F5D95",
    "Jupyter Notebook": "#DA5B0B",
    "CUDA": "#3A4E3A",
}

THEMES = {
    "dark": {
        "bg": "#0d1117",
        "surface": "#161b22",
        "border": "#30363d",
        "divider": "#21262d",
        "text": "#e6edf3",
        "muted": "#8b949e",
        "accent": "#58a6ff",
        "bar_empty": "#21262d",
    },
    "light": {
        "bg": "#ffffff",
        "surface": "#f6f8fa",
        "border": "#d0d7de",
        "divider": "#eaeef2",
        "text": "#1f2328",
        "muted": "#656d76",
        "accent": "#0969da",
        "bar_empty": "#eaeef2",
    },
}


def get_headers():
    headers = {"Accept": "application/vnd.github+json"}
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    return headers


def fetch_all_repos(username, headers):
    repos = []
    page = 1
    while True:
        r = requests.get(
            f"https://api.github.com/users/{username}/repos",
            headers=headers,
            params={"per_page": 100, "page": page, "type": "owner"},
            timeout=20,
        )
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return [repo for repo in repos if not repo.get("fork") and not repo.get("archived")]


def fetch_language_stats(repos, headers):
    lang_bytes = {}
    for repo in repos:
        r = requests.get(repo["languages_url"], headers=headers, timeout=20)
        if r.status_code != 200:
            continue
        for lang, size in r.json().items():
            lang = MERGE.get(lang, lang)
            if lang in EXCLUDE:
                continue
            lang_bytes[lang] = lang_bytes.get(lang, 0) + size

    sorted_langs = sorted(lang_bytes.items(), key=lambda x: x[1], reverse=True)[:TOP_N]
    total = sum(v for _, v in sorted_langs) or 1
    return [(lang, round((val / total) * 100, 1)) for lang, val in sorted_langs]


def fetch_activity_stats(username, repos, headers):
    today = dt.datetime.now(dt.timezone.utc).date()
    cutoff = today - dt.timedelta(days=365)

    commit_days = set()
    monthly_counts = {}
    active_repos = set()
    total_commits = 0
    last_commit_dt = None
    last_repo = None

    # Build last 12 calendar months keys (YYYY-MM)
    months = []
    y, m = today.year, today.month
    for _ in range(12):
        months.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    months.reverse()
    for ym in months:
        monthly_counts[ym] = 0

    for repo in repos:
        repo_name = repo["name"]
        owner = repo["owner"]["login"]
        url = f"https://api.github.com/repos/{owner}/{repo_name}/commits"
        page = 1

        while True:
            r = requests.get(
                url,
                headers=headers,
                params={
                    "author": username,
                    "since": f"{cutoff.isoformat()}T00:00:00Z",
                    "per_page": 100,
                    "page": page,
                },
                timeout=20,
            )
            if r.status_code != 200:
                break
            commits = r.json()
            if not commits:
                break

            for c in commits:
                raw_date = c.get("commit", {}).get("author", {}).get("date")
                if not raw_date:
                    continue
                cdt = dt.datetime.strptime(raw_date, "%Y-%m-%dT%H:%M:%SZ").replace(
                    tzinfo=dt.timezone.utc
                )
                cdate = cdt.date()
                if cdate < cutoff:
                    continue

                total_commits += 1
                commit_days.add(cdate)
                active_repos.add(repo_name)
                ym = (cdate.year, cdate.month)
                if ym in monthly_counts:
                    monthly_counts[ym] += 1

                if last_commit_dt is None or cdt > last_commit_dt:
                    last_commit_dt = cdt
                    last_repo = repo_name

            if len(commits) < 100:
                break
            page += 1

    # Compute longest streak in last 12 months
    longest_streak = 0
    if commit_days:
        sorted_days = sorted(commit_days)
        run = longest_streak = 1
        for i in range(1, len(sorted_days)):
            if (sorted_days[i] - sorted_days[i - 1]).days == 1:
                run += 1
                longest_streak = max(longest_streak, run)
            else:
                run = 1

    month_series = [
        (dt.date(y, m, 1).strftime("%b"), monthly_counts[(y, m)]) for y, m in months
    ]

    return {
        "total_commits": total_commits,
        "active_days": len(commit_days),
        "longest_streak": longest_streak,
        "active_repos": len(active_repos),
        "last_repo": last_repo or "—",
        "last_date": last_commit_dt.strftime("%d %b %Y") if last_commit_dt else "—",
        "monthly": month_series,
    }


def render_languages_svg(lang_stats, theme_name):
    t = THEMES[theme_name]
    w, h = 840, 176
    bar_x, bar_y, bar_w, bar_h = 24, 58, 792, 12

    segments = []
    cur_x = bar_x
    for i, (lang, pct) in enumerate(lang_stats):
        seg_w = (pct / 100.0) * bar_w if i < len(lang_stats) - 1 else (bar_x + bar_w - cur_x)
        color = LANG_COLORS.get(lang, t["accent"])
        segments.append(
            f'<rect x="{cur_x:.2f}" y="{bar_y}" width="{max(seg_w, 0):.2f}" '
            f'height="{bar_h}" fill="{color}"/>'
        )
        cur_x += seg_w

    legend_items = []
    col_w = 198
    for idx, (lang, pct) in enumerate(lang_stats):
        col = idx % 4
        row = idx // 4
        lx = 24 + col * col_w
        ly = 104 + row * 32
        color = LANG_COLORS.get(lang, t["accent"])
        safe_lang = html.escape(lang)
        legend_items.append(
            f'<circle cx="{lx + 5}" cy="{ly - 4}" r="5" fill="{color}"/>'
            f'<text x="{lx + 18}" y="{ly}" fill="{t["text"]}" font-size="13" font-weight="600">{safe_lang}</text>'
            f'<text x="{lx + col_w - 18}" y="{ly}" fill="{t["muted"]}" font-size="12.5" text-anchor="end">{pct:.1f}%</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <style>
    text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
  </style>
  <defs>
    <clipPath id="bar-clip">
      <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6"/>
    </clipPath>
  </defs>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="12" fill="{t["bg"]}" stroke="{t["border"]}"/>
  <text x="24" y="34" fill="{t["text"]}" font-size="15" font-weight="600">Top Languages</text>
  <text x="{w - 24}" y="34" fill="{t["muted"]}" font-size="12" text-anchor="end">Public repositories (excluding markup &amp; notebooks)</text>
  <rect x="{bar_x}" y="{bar_y}" width="{bar_w}" height="{bar_h}" rx="6" fill="{t["bar_empty"]}"/>
  <g clip-path="url(#bar-clip)">
    {"".join(segments)}
  </g>
  {"".join(legend_items)}
</svg>'''


def render_activity_svg(stats, theme_name):
    t = THEMES[theme_name]
    w, h = 840, 220

    last_push = html.escape(f"Last push: {stats['last_repo']} · {stats['last_date']}")

    kpis = [
        (24, 92, str(stats["total_commits"]), "Commits (12m)"),
        (210, 92, str(stats["active_days"]), "Active Days"),
        (24, 164, f"{stats['longest_streak']}d", "Longest Streak"),
        (210, 164, str(stats["active_repos"]), "Active Repos"),
    ]
    kpi_svg = "".join(
        f'<text x="{x}" y="{y}" fill="{t["text"]}" font-size="26" font-weight="700">{val}</text>'
        f'<text x="{x}" y="{y + 20}" fill="{t["muted"]}" font-size="12">{lbl}</text>'
        for x, y, val, lbl in kpis
    )

    # 12-month bar chart on right side
    chart_x, baseline_y, max_bar_h = 442, 178, 86
    slot_w, bar_w = 31, 18
    max_val = max((c for _, c in stats["monthly"]), default=1) or 1

    bars = []
    for i, (month_lbl, count) in enumerate(stats["monthly"]):
        bx = chart_x + i * slot_w
        bh = max(4, int((count / max_val) * max_bar_h)) if count > 0 else 3
        by = baseline_y - bh
        fill = t["accent"] if count > 0 else t["bar_empty"]
        opacity = "0.9" if count > 0 else "1.0"
        bars.append(
            f'<rect x="{bx}" y="{by}" width="{bar_w}" height="{bh}" rx="4" fill="{fill}" opacity="{opacity}"/>'
            f'<text x="{bx + bar_w / 2:.1f}" y="{baseline_y + 18}" fill="{t["muted"]}" font-size="10.5" text-anchor="middle">{month_lbl[0]}</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
  <style>
    text {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }}
  </style>
  <rect x="0.5" y="0.5" width="{w - 1}" height="{h - 1}" rx="12" fill="{t["bg"]}" stroke="{t["border"]}"/>
  <text x="24" y="34" fill="{t["text"]}" font-size="15" font-weight="600">GitHub Activity</text>
  <text x="{w - 24}" y="34" fill="{t["muted"]}" font-size="12" text-anchor="end">{last_push}</text>
  <line x1="24" y1="48" x2="{w - 24}" y2="48" stroke="{t["divider"]}" stroke-width="1"/>
  {kpi_svg}
  <line x1="414" y1="64" x2="414" y2="196" stroke="{t["divider"]}" stroke-width="1"/>
  <text x="{chart_x}" y="76" fill="{t["muted"]}" font-size="12" font-weight="600">Monthly Commits (12m)</text>
  {"".join(bars)}
</svg>'''


def main():
    os.makedirs("src", exist_ok=True)
    headers = get_headers()
    repos = fetch_all_repos(USERNAME, headers)
    lang_stats = fetch_language_stats(repos, headers)
    activity_stats = fetch_activity_stats(USERNAME, repos, headers)

    for theme in ("dark", "light"):
        with open(f"src/github_stats_{theme}.svg", "w", encoding="utf-8") as f:
            f.write(render_languages_svg(lang_stats, theme))
        with open(f"src/github_activity_{theme}.svg", "w", encoding="utf-8") as f:
            f.write(render_activity_svg(activity_stats, theme))


if __name__ == "__main__":
    main()
