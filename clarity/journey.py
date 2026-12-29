"""The Snowflake page: one question's journey, and what each person gets back. Returns HTML; styles are in style.py."""
from html import escape

REGIONS = ("West", "East", "Central", "South")

SQL = """SELECT c.region, COUNT(DISTINCT c.customer_id) AS customers, ROUND(SUM(o.total_amount), 2) AS revenue, MIN(c.email) AS sample_email
FROM orders o JOIN customers c ON c.customer_id = o.customer_id
WHERE o.status = 'completed'
GROUP BY c.region ORDER BY c.region"""

STEPS = (("chat_bubble", "You ask", "“How are sales by region?”"),
         ("verified_user", "Clarity checks it", "Read-only, approved data only"),
         ("ac_unit", "Snowflake decides", "Who is asking, and what may they see?"),
         ("insights", "You get your answer", "Only what you're allowed to see"))


def _icon(name):
    return f'<span class="jy-icon" aria-hidden="true">{name}</span>'


def flow(done=0, active=None, notes=None):
    """The four steps. `done` steps are finished, `active` is running, `notes` replaces a step's text with a real result."""
    notes = notes or {}
    cells = []
    for i, (icon, title, text) in enumerate(STEPS):
        state = "done" if i < done else "active" if i == active else ""
        cells.append(f'<div class="jy-step {state}">{_icon("check" if i < done else icon)}'
                     f'<b>{title}</b><span>{escape(notes.get(i, text))}</span></div>')
    return f'<div class="jy-flow">{"".join(cells)}</div>'


def summarise(df, seconds):
    """One person's result, from the rows their role was allowed to read."""
    known = df[df["region"].notna()]
    return {"revenue": float(df["revenue"].sum()), "customers": int(df["customers"].sum()), "seconds": seconds,
            "regions": {r: float(v) for r, v in zip(known["region"], known["revenue"])},
            "email": str(df["sample_email"].dropna().min()), "query_id": df.attrs.get("query_id")}


def person(icon, name, role, r):
    rows = ""
    for region in REGIONS:
        if region in r["regions"]:
            rows += f'<div class="jy-region">{_icon("check_circle")}<span>{region}</span><b>${r["regions"][region] / 1e6:.2f}M</b></div>'
        else:
            rows += f'<div class="jy-region off">{_icon("lock")}<span>{region}</span><b>Hidden</b></div>'
    masked = r["email"].startswith("*")
    receipt = f'Snowflake receipt {escape(r["query_id"])}' if r["query_id"] else "Built-in warehouse"
    return (f'<div class="jy-person"><div class="jy-who">{_icon(icon)}<div><b>{escape(name)}</b><span>{escape(role)}</span></div></div>'
            f'<div class="jy-total">${r["revenue"] / 1e6:.2f}M</div><div class="jy-sub">from {r["customers"]:,} customers</div>{rows}'
            f'<div class="jy-email {"off" if masked else ""}">{_icon("visibility_off" if masked else "visibility")}'
            f'<div><span>Customer email</span><b>{escape(r["email"])}</b></div></div>'
            f'<div class="jy-receipt">{receipt} · {r["seconds"]:.1f} s</div></div>')
