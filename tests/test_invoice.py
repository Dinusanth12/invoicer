import datetime as dt
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import invoice  # noqa: E402

ROOT = invoice.ROOT


def setup(tmp_path, tax=False):
    shutil.copy(ROOT / "clients.example.toml", tmp_path / "clients.toml")
    text = (ROOT / "business.example.toml").read_text(encoding="utf-8")
    if tax:
        text += '\n[tax]\nname = "HST"\nrate = 13\nnumber = "123456789 RT0001"\n'
    (tmp_path / "business.toml").write_text(text, encoding="utf-8")
    return tmp_path


def test_items_read_flat_prices_and_hours():
    assert invoice.parse_item("Clean up export=150").amount == 150
    i = invoice.parse_item("Report script=3x40")
    assert (i.qty, i.rate, i.amount) == (3, 40, 120)
    assert invoice.parse_item("Fix a=b formula=$1,200.50").desc == "Fix a=b formula"
    for bad in ("no price", "Thing=abc", "=40", "Thing=0x40"):
        with pytest.raises(ValueError):
            invoice.parse_item(bad)


def test_new_invoice_numbers_records_and_renders(tmp_path):
    base = setup(tmp_path)
    day = dt.date(2026, 12, 19)
    assert invoice.main(["new", "acme", "Clean up export=150", "Report <script>=3x40", "--no-pdf"], base, day) == 0
    assert invoice.main(["new", "acme", "Monthly upkeep=200", "--no-pdf"], base, day) == 0
    rows = invoice.read_ledger(base / "invoices" / "ledger.csv")
    assert [r["number"] for r in rows] == ["INV-2026-001", "INV-2026-002"]
    assert rows[0]["total"] == "270.00" and rows[0]["due"] == "2027-01-02"
    page = (base / "invoices" / "INV-2026-001.html").read_text(encoding="utf-8")
    assert "Acme Bookkeeping" in page and "$270.00" in page and "Report &lt;script&gt;" in page
    assert "HST" not in page, "no tax line unless business.toml has one"


def test_numbering_restarts_each_year(tmp_path):
    base = setup(tmp_path)
    invoice.main(["new", "acme", "A=10", "--no-pdf"], base, dt.date(2026, 12, 31))
    invoice.main(["new", "acme", "B=10", "--no-pdf"], base, dt.date(2027, 1, 2))
    assert [r["number"] for r in invoice.read_ledger(base / "invoices" / "ledger.csv")] == ["INV-2026-001", "INV-2027-001"]


def test_tax_is_added_when_configured(tmp_path):
    base = setup(tmp_path, tax=True)
    invoice.main(["new", "acme", "Work=100", "--no-pdf"], base, dt.date(2026, 12, 19))
    row = invoice.read_ledger(base / "invoices" / "ledger.csv")[0]
    assert (row["subtotal"], row["tax"], row["total"]) == ("100.00", "13.00", "113.00")
    assert "HST (13%)" in (base / "invoices" / "INV-2026-001.html").read_text(encoding="utf-8")


def test_paid_and_list(tmp_path, capsys):
    base = setup(tmp_path)
    invoice.main(["new", "acme", "A=100", "--no-pdf"], base, dt.date(2026, 11, 1))
    invoice.main(["new", "acme", "B=50", "--no-pdf"], base, dt.date(2026, 12, 1))
    invoice.main(["paid", "inv-2026-001", "--on", "2026-11-20"], base, dt.date(2026, 12, 19))
    s = invoice.summary(invoice.read_ledger(base / "invoices" / "ledger.csv"), dt.date(2026, 12, 19))
    assert s["owed"] == 50.0 and s["unpaid"][0]["overdue_days"] == 4 and s["earned_by_year"] == {"2026": 100.0}
    invoice.main(["list"], base, dt.date(2026, 12, 19))
    out = capsys.readouterr().out
    assert "INV-2026-002" in out and "4 days overdue" in out


def test_unknown_client_and_missing_config(tmp_path):
    with pytest.raises(SystemExit, match="business.toml not found"):
        invoice.main(["new", "acme", "A=1", "--no-pdf"], tmp_path, dt.date(2026, 12, 19))
    base = setup(tmp_path)
    with pytest.raises(SystemExit, match="No client called 'nobody'"):
        invoice.main(["new", "nobody", "A=1", "--no-pdf"], base, dt.date(2026, 12, 19))
