#!/usr/bin/env python3
"""invoicer: freelance invoices from the command line.

    python invoice.py new acme "Clean up sales export=150" "Weekly report script=3x40"
    python invoice.py paid INV-2026-001
    python invoice.py list

Makes a print-ready HTML invoice (and a PDF when Edge or Chrome is installed), numbers invoices
INV-<year>-001 upward, records each one in invoices/ledger.csv, and shows what is unpaid, what is
overdue and what you earned each year. Your details live in business.toml, your clients in clients.toml.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LEDGER_FIELDS = ["number", "date", "client", "subtotal", "tax", "total", "currency", "due", "paid_on"]


@dataclass
class Item:
    desc: str
    qty: float
    rate: float

    @property
    def amount(self) -> float:
        return round(self.qty * self.rate, 2)


def parse_item(text: str) -> Item:
    """'Description=150' is one item at 150; 'Description=3x40' is 3 hours (or units) at 40."""
    if "=" not in text:
        raise ValueError(f'write items as "description=amount" or "description=3x40", got: {text}')
    desc, _, price = text.rpartition("=")
    price = price.replace("$", "").replace(",", "").strip().lower()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*[x*@]\s*(\d+(?:\.\d+)?)", price)
    try:
        qty, rate = (float(m[1]), float(m[2])) if m else (1.0, float(price))
    except ValueError:
        raise ValueError(f"could not read the price in: {text}") from None
    if not desc.strip() or qty <= 0 or rate < 0:
        raise ValueError(f"check the description and price in: {text}")
    return Item(desc.strip(), qty, rate)


def load_toml(name: str, base: Path) -> dict:
    p = base / name
    if not p.exists():
        example = name.replace(".toml", ".example.toml")
        raise SystemExit(f"{name} not found. Copy {example} to {name} and fill in your details.")
    return tomllib.loads(p.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- ledger

def read_ledger(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_ledger(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_FIELDS)
        w.writeheader()
        w.writerows(rows)


def next_number(rows: list[dict], year: int) -> str:
    used = [int(r["number"].rsplit("-", 1)[1]) for r in rows if r["number"].startswith(f"INV-{year}-")]
    return f"INV-{year}-{max(used, default=0) + 1:03d}"


# ---------------------------------------------------------------- the invoice

def money(v: float, cur: str) -> str:
    sym = {"CAD": "$", "USD": "US$", "EUR": "\u20ac", "GBP": "\u00a3"}.get(cur, cur + " ")
    return f"{'-' if v < 0 else ''}{sym}{abs(v):,.2f}"


def render(number: str, date: dt.date, due: dt.date, biz: dict, client: dict, items: list[Item], note: str = "") -> str:
    e = lambda s: html.escape(str(s or ""))
    cur = biz.get("currency", "CAD")
    tax = biz.get("tax") or {}
    subtotal = round(sum(i.amount for i in items), 2)
    tax_amt = round(subtotal * float(tax.get("rate", 0)) / 100, 2) if tax.get("rate") else 0.0
    total = round(subtotal + tax_amt, 2)
    lines = lambda d, keys: "".join(f"<div>{e(d.get(k))}</div>" for k in keys if d.get(k))
    rows = "".join(f'<tr><td>{e(i.desc)}</td><td class="num">{i.qty:g}</td><td class="num">{money(i.rate, cur)}</td>'
                   f'<td class="num">{money(i.amount, cur)}</td></tr>' for i in items)
    tax_row = (f'<tr><td>{e(tax.get("name", "Tax"))} ({float(tax["rate"]):g}%)'
               f'{" &middot; " + e(tax["number"]) if tax.get("number") else ""}</td><td class="num">{money(tax_amt, cur)}</td></tr>'
               if tax_amt else "")
    pay = e(biz.get("payment", "")).replace("\n", "<br>")
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Invoice {e(number)}</title>
<style>
@page {{ size: letter; margin: 18mm; }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
body {{ font: 14px/1.5 "Segoe UI", system-ui, -apple-system, Roboto, sans-serif; color: #1b1f24; background: #f3f4f6; }}
.page {{ max-width: 800px; margin: 32px auto; background: #fff; padding: 56px 60px; box-shadow: 0 1px 3px rgba(0,0,0,.08); border-top: 6px solid {e(biz.get("accent", "#1FB985"))}; }}
header {{ display: flex; justify-content: space-between; gap: 2rem; align-items: flex-start; }}
h1 {{ font: 600 2rem Georgia, serif; letter-spacing: .02em; }}
.meta {{ text-align: right; color: #555; }}
.meta b {{ color: #1b1f24; }}
.parties {{ display: grid; grid-template-columns: 1fr 1fr; gap: 2rem; margin: 2.4rem 0 2rem; }}
.label {{ font-size: .72rem; font-weight: 700; letter-spacing: .1em; text-transform: uppercase; color: #777; margin-bottom: .35rem; }}
.name {{ font-weight: 600; }}
table {{ width: 100%; border-collapse: collapse; }}
th {{ text-align: left; font-size: .72rem; letter-spacing: .08em; text-transform: uppercase; color: #777; border-bottom: 2px solid #1b1f24; padding: .5rem .4rem; }}
td {{ padding: .7rem .4rem; border-bottom: 1px solid #e5e7eb; vertical-align: top; }}
.num {{ text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }}
.totals {{ width: 46%; margin-left: auto; margin-top: 1rem; }}
.totals td {{ border: 0; padding: .3rem .4rem; }}
.totals tr.total td {{ border-top: 2px solid #1b1f24; font-weight: 700; font-size: 1.1rem; padding-top: .6rem; }}
.pay {{ margin-top: 2.4rem; padding: 1rem 1.2rem; background: #f6f8f7; border-radius: 8px; }}
.note {{ margin-top: 1.2rem; color: #555; }}
footer {{ margin-top: 2.4rem; color: #888; font-size: .85rem; }}
@media print {{ body {{ background: #fff; }} .page {{ margin: 0; box-shadow: none; padding: 0; border-top: 0; }} }}
</style></head><body><div class="page">
<header>
  <div><h1>Invoice</h1><div class="name" style="margin-top:.4rem">{e(biz.get("name"))}</div>{lines(biz, ["email", "phone", "website"])}</div>
  <div class="meta"><div><b>{e(number)}</b></div><div>Issued {date:%B %d, %Y}</div><div>Due <b>{due:%B %d, %Y}</b></div></div>
</header>
<div class="parties">
  <div><div class="label">Bill to</div><div class="name">{e(client.get("name"))}</div>{lines(client, ["contact", "email", "address"])}</div>
  <div><div class="label">From</div><div class="name">{e(biz.get("name"))}</div>{lines(biz, ["address"])}</div>
</div>
<table><thead><tr><th>Description</th><th class="num">Qty</th><th class="num">Rate</th><th class="num">Amount</th></tr></thead>
<tbody>{rows}</tbody></table>
<table class="totals"><tbody>
<tr><td>Subtotal</td><td class="num">{money(subtotal, cur)}</td></tr>{tax_row}
<tr class="total"><td>Total due ({e(cur)})</td><td class="num">{money(total, cur)}</td></tr>
</tbody></table>
{f'<div class="pay"><div class="label">How to pay</div>{pay}</div>' if pay else ""}
{f'<p class="note">{e(note)}</p>' if note else ""}
<footer>Thank you for the work. Questions about this invoice: {e(biz.get("email"))}</footer>
</div></body></html>
"""


def find_browser() -> str | None:
    candidates = [os.environ.get("INVOICER_BROWSER", ""),
                  r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                  r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
                  r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"]
    for c in candidates:
        if c and Path(c).exists():
            return c
    for name in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge", "msedge", "chrome"):
        if shutil.which(name):
            return shutil.which(name)
    return None


def to_pdf(html_path: Path) -> Path | None:
    browser = find_browser()
    if not browser:
        return None
    pdf = html_path.with_suffix(".pdf")
    subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html_path.resolve().as_uri()],
                   capture_output=True, timeout=90)
    return pdf if pdf.exists() and pdf.stat().st_size > 1000 else None


# ---------------------------------------------------------------- commands

def cmd_new(a, base: Path, today: dt.date) -> int:
    biz, clients = load_toml("business.toml", base), load_toml("clients.toml", base)
    client = clients.get(a.client)
    if not client:
        raise SystemExit(f"No client called {a.client!r} in clients.toml. Known: {', '.join(clients) or 'none yet'}")
    items = [parse_item(t) for t in a.items]
    ledger_path = base / "invoices" / "ledger.csv"
    rows = read_ledger(ledger_path)
    number = next_number(rows, today.year)
    due = today + dt.timedelta(days=int(client.get("terms_days", biz.get("terms_days", 14))))
    page = render(number, today, due, biz, client, items, a.note or "")
    out = base / "invoices" / f"{number}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    cur = biz.get("currency", "CAD")
    rate = float((biz.get("tax") or {}).get("rate", 0) or 0)
    subtotal = round(sum(i.amount for i in items), 2)
    tax = round(subtotal * rate / 100, 2)
    rows.append({"number": number, "date": today.isoformat(), "client": a.client, "subtotal": f"{subtotal:.2f}",
                 "tax": f"{tax:.2f}", "total": f"{subtotal + tax:.2f}", "currency": cur, "due": due.isoformat(), "paid_on": ""})
    write_ledger(ledger_path, rows)
    print(f"{number} for {client.get('name')}: {money(subtotal + tax, cur)}, due {due:%b %d, %Y}")
    print(f"  {out}")
    if not a.no_pdf:
        pdf = to_pdf(out)
        print(f"  {pdf}" if pdf else "  (no PDF: open the HTML and print it to PDF)")
    return 0


def cmd_paid(a, base: Path, today: dt.date) -> int:
    path = base / "invoices" / "ledger.csv"
    rows = read_ledger(path)
    hit = next((r for r in rows if r["number"].upper() == a.number.upper()), None)
    if not hit:
        raise SystemExit(f"{a.number} is not in the ledger.")
    hit["paid_on"] = a.on or today.isoformat()
    write_ledger(path, rows)
    print(f"{hit['number']} marked paid on {hit['paid_on']}.")
    return 0


def summary(rows: list[dict], today: dt.date) -> dict:
    unpaid = [r for r in rows if not r["paid_on"]]
    for r in unpaid:
        r["overdue_days"] = max(0, (today - dt.date.fromisoformat(r["due"])).days)
    years: dict[str, float] = {}
    for r in rows:
        if r["paid_on"]:
            y = r["paid_on"][:4]
            years[y] = round(years.get(y, 0) + float(r["subtotal"]), 2)
    return {"unpaid": unpaid, "owed": round(sum(float(r["total"]) for r in unpaid), 2), "earned_by_year": years}


def cmd_list(a, base: Path, today: dt.date) -> int:
    rows = read_ledger(base / "invoices" / "ledger.csv")
    if not rows:
        print("No invoices yet.")
        return 0
    s = summary(rows, today)
    cur = rows[-1]["currency"]
    print(f"{len(rows)} invoices. Unpaid: {len(s['unpaid'])}, {money(s['owed'], cur)} owed to you.")
    for r in s["unpaid"]:
        late = f"{r['overdue_days']} days overdue" if r["overdue_days"] else f"due {r['due']}"
        print(f"  {r['number']}  {r['client']:<16} {money(float(r['total']), r['currency']):>12}  {late}")
    for y, v in sorted(s["earned_by_year"].items()):
        print(f"Paid to you in {y}, before tax collected: {money(v, cur)}")
    return 0


def main(argv=None, base: Path = ROOT, today: dt.date | None = None) -> int:
    today = today or dt.date.today()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="make an invoice")
    n.add_argument("client", help="the client's key in clients.toml")
    n.add_argument("items", nargs="+", help='"description=amount" or "description=3x40"')
    n.add_argument("--note", help="a line printed under the totals")
    n.add_argument("--no-pdf", action="store_true")
    p = sub.add_parser("paid", help="mark an invoice paid")
    p.add_argument("number")
    p.add_argument("--on", help="the date it was paid, YYYY-MM-DD (default today)")
    sub.add_parser("list", help="unpaid invoices and yearly income")
    a = ap.parse_args(argv)
    try:
        return {"new": cmd_new, "paid": cmd_paid, "list": cmd_list}[a.cmd](a, base, today)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
