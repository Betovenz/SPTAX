# SPTAX — Shopee Tax Document Batch Tool

Desktop and web utility for batch-generating Shopee Affiliate tax receipts, withholding tax certificates (WHT), and Excel summaries from Shopee PDF invoices and tax invoices.

## Features

- **PDF Parsing:** Extracts document numbers, dates, and monetary amounts from Shopee billing statements and Affiliate Service Fee tax invoices using `pdfplumber`.
- **Automated Numbering:** Sequential document numbering across multiple document cards (`RE...` and `WHT...`) with duplicate-safe output naming.
- **Document Generation:** Outputs formatted PDF receipts, WHT certificates (`reportlab`), and two-sheet Excel workbooks (`template.xlsx`).
- **Desktop & Browser Automation:** Supports both a local Tkinter/Web UI (`app.py`, `web_app.py`) and automated extension workflows (`generator.mjs`).

## Tech Stack

- **Python:** `tkinter`, `pdfplumber`, `reportlab`, `Pillow`
- **Node.js:** `generator.mjs` (document/template automation)

## Getting Started

1. Install Python dependencies (and Node.js if using `generator.mjs`):

```bash
pip install pdfplumber reportlab pillow
```

2. Run the desktop application:

```bash
python app.py
```

Or start the web interface:

```bash
python web_app.py
```
