# invoicer

[![tests](https://github.com/Dinusanth12/invoicer/actions/workflows/tests.yml/badge.svg)](https://github.com/Dinusanth12/invoicer/actions/workflows/tests.yml)

Freelance invoices in one command. It makes a clean, print-ready invoice (and a PDF if you have Edge or Chrome), numbers it for you, keeps a ledger of what you have billed, and tells you who still owes you and what you earned each year.

![Sample invoice](docs/sample.png)

## Set up once

Python 3.11 or newer, nothing to install.

```
cp business.example.toml business.toml
cp clients.example.toml clients.toml
```

Put your name, email and payment instructions in `business.toml`, and one block per client in `clients.toml`. Both files, and every invoice you make, are listed in `.gitignore`, so your details never end up on GitHub.

## Bill someone

```
python invoice.py new acme "Clean up sales export=150" "Weekly report script=3x40"
```

Each item is `description=price` for a flat price, or `description=3x40` for 3 hours (or units) at 40. That writes `invoices/INV-2026-001.html` and `.pdf`, and records it in `invoices/ledger.csv`. Numbers restart at 001 each January.

Add `--note "Thanks for the quick turnaround"` for a line under the totals, or `--no-pdf` to skip the PDF.

## Keep track

```
python invoice.py paid INV-2026-001            # or --on 2026-12-30 for an earlier date
python invoice.py list
```

`list` shows every unpaid invoice with how many days overdue it is, the total you are owed, and what clients paid you each year, which is the number you need at tax time.

## Sales tax

Leave the `[tax]` block out until you are registered to collect GST/HST. In Canada most people do not have to register until their sales pass $30,000 over four quarters (the CRA calls this the small supplier rule). Once you register, add your rate and number and every new invoice shows the tax line.

## Tests

```
pip install pytest
python -m pytest -q
```

## License

MIT
