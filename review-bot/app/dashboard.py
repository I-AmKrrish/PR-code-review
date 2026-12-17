import html
from typing import Any

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.db import get_dashboard_kpis, get_noise_breakdown, get_recent_runs

dashboard_router = APIRouter()
router = dashboard_router


def _format_latency_s(latency_ms: float) -> str:
    return f"{latency_ms / 1000.0:.2f}s"


def _format_cost(cost_usd: float) -> str:
    return f"${cost_usd:.4f}"


def _render_recent_runs_rows(runs: list[dict[str, Any]]) -> str:
    if not runs:
        return '<tr><td colspan="6" class="empty">No review runs recorded yet.</td></tr>'

    rows: list[str] = []
    for run in runs:
        repo = html.escape(str(run.get("repo", "")))
        pr_number = int(run.get("pr_number", 0))
        created_at = html.escape(str(run.get("created_at", "")))
        findings_count = int(run.get("findings_count", 0))
        cost_str = _format_cost(float(run.get("cost_usd", 0.0)))
        latency_str = _format_latency_s(float(run.get("latency_ms", 0.0)))
        status_raw = str(run.get("status", "unknown"))
        status_esc = html.escape(status_raw)
        badge_cls = "badge-ok" if status_raw == "completed" else "badge-warn"
        rows.append(
            "<tr>"
            f"<td>{created_at}</td>"
            f"<td><code>{repo}#{pr_number}</code></td>"
            f"<td>{findings_count}</td>"
            f"<td>{cost_str}</td>"
            f"<td>{latency_str}</td>"
            f'<td><span class="badge {badge_cls}">{status_esc}</span></td>'
            "</tr>"
        )
    return "\n".join(rows)


def _render_drop_reasons(by_drop_reason: dict[str, int]) -> str:
    if not by_drop_reason:
        return '<tr><td colspan="2" class="empty">No dropped findings recorded.</td></tr>'
    return "\n".join(
        f"<tr><td><code>{html.escape(str(reason))}</code></td><td>{int(count)}</td></tr>"
        for reason, count in by_drop_reason.items()
    )


def _render_source_breakdown(by_source: dict[str, dict[str, int]]) -> str:
    if not by_source:
        return '<tr><td colspan="4" class="empty">No findings generated yet.</td></tr>'
    rows: list[str] = []
    for source, stats in by_source.items():
        rows.append(
            "<tr>"
            f"<td><code>{html.escape(str(source))}</code></td>"
            f"<td>{int(stats.get('generated', 0))}</td>"
            f"<td>{int(stats.get('posted', 0))}</td>"
            f"<td>{int(stats.get('dropped', 0))}</td>"
            "</tr>"
        )
    return "\n".join(rows)


def render_dashboard_html(
    kpis: dict[str, Any],
    recent_runs: list[dict[str, Any]],
    noise: dict[str, Any],
) -> str:
    """Render the single-page HTML dashboard from SQLite metrics."""
    total_reviews = int(kpis.get("total_reviews", 0))
    total_posted = int(kpis.get("total_findings_posted", 0))
    avg_cost = _format_cost(float(kpis.get("avg_cost_usd", 0.0)))
    avg_latency = _format_latency_s(float(kpis.get("avg_latency_ms", 0.0)))

    total_generated = int(noise.get("total_generated", 0))
    noise_posted = int(noise.get("total_posted", 0))
    total_dropped = int(noise.get("total_dropped", 0))

    runs_rows = _render_recent_runs_rows(recent_runs)
    drop_rows = _render_drop_reasons(noise.get("by_drop_reason", {}))
    source_rows = _render_source_breakdown(noise.get("by_source", {}))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>AI Code Review Bot — Dashboard</title>
  <style>
    :root {{
      --bg: #0f172a;
      --card: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --ok: #22c55e;
      --warn: #f59e0b;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 2rem;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }}
    .container {{ max-width: 1100px; margin: 0 auto; }}
    h1 {{ margin: 0 0 0.25rem; font-size: 1.6rem; }}
    .subtitle {{ color: var(--muted); margin-bottom: 1.5rem; font-size: 0.95rem; }}
    .kpis {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 1rem;
      margin-bottom: 2rem;
    }}
    .card {{
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 1.1rem 1.25rem;
    }}
    .kpi-label {{ color: var(--muted); font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.04em; }}
    .kpi-value {{ font-size: 1.75rem; font-weight: 700; margin-top: 0.25rem; color: var(--accent); }}
    h2 {{ font-size: 1.15rem; margin: 1.75rem 0 0.75rem; }}
    table {{
      width: 100%;
      border-collapse: collapse;
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 10px;
      overflow: hidden;
    }}
    th, td {{
      padding: 0.7rem 0.9rem;
      text-align: left;
      border-bottom: 1px solid var(--border);
      font-size: 0.9rem;
    }}
    th {{ color: var(--muted); font-weight: 600; background: rgba(15, 23, 42, 0.4); }}
    tr:last-child td {{ border-bottom: none; }}
    .empty {{ color: var(--muted); text-align: center; padding: 1.25rem; }}
    .grid-2 {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 1rem;
    }}
    .badge {{
      display: inline-block;
      padding: 0.15rem 0.55rem;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 600;
    }}
    .badge-ok {{ background: rgba(34, 197, 94, 0.18); color: var(--ok); }}
    .badge-warn {{ background: rgba(245, 158, 11, 0.18); color: var(--warn); }}
    code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.85em; }}
  </style>
</head>
<body>
  <div class="container">
    <h1>AI Code Review Bot</h1>
    <div class="subtitle">Operational metrics, recent PR runs, and noise-filter breakdown</div>

    <section class="kpis">
      <div class="card">
        <div class="kpi-label">Total PRs Reviewed</div>
        <div class="kpi-value">{total_reviews}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Total Findings Posted</div>
        <div class="kpi-value">{total_posted}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Avg Cost / Review</div>
        <div class="kpi-value">{avg_cost}</div>
      </div>
      <div class="card">
        <div class="kpi-label">Avg Latency</div>
        <div class="kpi-value">{avg_latency}</div>
      </div>
    </section>

    <h2>Recent Runs</h2>
    <table>
      <thead>
        <tr>
          <th>Timestamp</th>
          <th>Repo / PR</th>
          <th>Findings</th>
          <th>Cost</th>
          <th>Latency</th>
          <th>Status</th>
        </tr>
      </thead>
      <tbody>
        {runs_rows}
      </tbody>
    </table>

    <h2>Noise &amp; Filter Breakdown</h2>
    <div class="card" style="margin-bottom: 1rem;">
      <strong>Generated:</strong> {total_generated} &nbsp;|&nbsp;
      <strong>Posted:</strong> {noise_posted} &nbsp;|&nbsp;
      <strong>Dropped:</strong> {total_dropped}
    </div>
    <div class="grid-2">
      <div>
        <table>
          <thead>
            <tr>
              <th>Drop Reason</th>
              <th>Count</th>
            </tr>
          </thead>
          <tbody>
            {drop_rows}
          </tbody>
        </table>
      </div>
      <div>
        <table>
          <thead>
            <tr>
              <th>Source</th>
              <th>Generated</th>
              <th>Posted</th>
              <th>Dropped</th>
            </tr>
          </thead>
          <tbody>
            {source_rows}
          </tbody>
        </table>
      </div>
    </div>
  </div>
</body>
</html>
"""


@dashboard_router.get("/dashboard", response_class=HTMLResponse)
async def dashboard() -> HTMLResponse:
    """Serve the lightweight metrics dashboard."""
    kpis = get_dashboard_kpis()
    recent_runs = get_recent_runs(limit=20)
    noise = get_noise_breakdown()
    return HTMLResponse(content=render_dashboard_html(kpis, recent_runs, noise))
