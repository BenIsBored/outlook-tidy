"""A local HTML page listing senders you can unsubscribe from. You click; nothing is automated."""

from datetime import date
from html import escape
from pathlib import Path

PAGE = """<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Unsubscribe list</title>
<style>
  :root {{ color-scheme:light dark; --bg:#f7f7f5; --card:#fff; --ink:#1d1d1b; --muted:#6b6b66; --line:#e3e3de; --accent:#2f6fdf; --done:#9a9a94; }}
  @media (prefers-color-scheme: dark) {{
    :root {{ --bg:#161615; --card:#1f1f1d; --ink:#ececea; --muted:#a3a39e; --line:#33332f; --accent:#7aa7ff; --done:#6b6b66; }}
  }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; background:var(--bg); color:var(--ink); font:15px/1.45 system-ui, sans-serif; }}
  main {{ max-width:960px; margin:0 auto; padding:32px 16px 64px; }}
  h1 {{ font-size:24px; margin:0 0 4px; }}
  p.sub {{ color:var(--muted); margin:0 0 24px; }}
  .wrap {{ background:var(--card); border:1px solid var(--line); border-radius:10px; overflow-x:auto; }}
  table {{ width:100%; border-collapse:collapse; }}
  th, td {{ text-align:left; padding:10px 14px; border-bottom:1px solid var(--line); vertical-align:top; }}
  th {{ font-size:12px; text-transform:uppercase; letter-spacing:.04em; color:var(--muted); font-weight:600; }}
  td.n {{ text-align:right; font-variant-numeric:tabular-nums; }}
  tr:last-child td {{ border-bottom:none; }}
  .name {{ font-weight:600; }}
  .addr {{ color:var(--muted); font-size:13px; }}
  a {{ color:var(--accent); }}
  tr.done td {{ color:var(--done); }}
  tr.done .name {{ text-decoration:line-through; }}
  input {{ width:18px; height:18px; }}
</style>
</head>
<body>
<main>
<h1>Unsubscribe list</h1>
<p class="sub">{count} senders offer an unsubscribe link, most emails first. Tick each one off as you go. Generated {generated}.</p>
<div class="wrap"><table>
<thead><tr><th>Done</th><th>Sender</th><th class="n">Emails</th><th class="n">Unread</th><th>Last email</th><th>Link</th></tr></thead>
<tbody>
{rows}
</tbody></table></div>
</main>
<script>
  // Ticks are remembered in this browser only.
  const KEY = "outlook-tidy-unsub";
  let done = {{}};
  try {{ done = JSON.parse(localStorage.getItem(KEY) || "{{}}"); }} catch (e) {{}}
  document.querySelectorAll("input[data-sender]").forEach((box) => {{
    const row = box.closest("tr");
    box.checked = !!done[box.dataset.sender];
    row.classList.toggle("done", box.checked);
    box.addEventListener("change", () => {{
      done[box.dataset.sender] = box.checked;
      row.classList.toggle("done", box.checked);
      try {{ localStorage.setItem(KEY, JSON.stringify(done)); }} catch (e) {{}}
    }});
  }});
</script>
</body>
</html>
"""


def build_page(senders: list[dict], path: Path) -> int:
    """senders: rows shaped like senders.csv. Returns how many were listed."""
    listed = [s for s in senders if s.get("unsubscribe")]
    listed.sort(key=lambda s: -int(s["count"]))
    rows = []
    for s in listed:
        link = s["unsubscribe"]
        label = (
            "Email to unsubscribe"
            if link.lower().startswith("mailto:")
            else "Unsubscribe page"
        )
        rows.append(
            "<tr>"
            f'<td><input type="checkbox" data-sender="{escape(s["sender"])}" aria-label="Done"></td>'
            f'<td><div class="name">{escape(s.get("name") or s["sender"])}</div>'
            f'<div class="addr">{escape(s["sender"])}</div></td>'
            f'<td class="n">{int(s["count"])}</td>'
            f'<td class="n">{int(s["unread"])}</td>'
            f"<td>{escape(_uk_date(s['newest']))}</td>"
            f'<td><a href="{escape(link)}" target="_blank" rel="noopener noreferrer">{label}</a></td>'
            "</tr>"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        PAGE.format(
            count=len(listed),
            generated=date.today().strftime("%d/%m/%Y"),
            rows="\n".join(rows),
        ),
        encoding="utf-8",
    )
    return len(listed)


def _uk_date(iso: str) -> str:
    try:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    except ValueError:
        return iso
