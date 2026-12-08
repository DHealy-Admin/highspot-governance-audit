markdown
# Highspot Content Governance & Audit Automation

A lightweight, zero-dependency Python utility designed for Sales Enablement and Platform Administrators to automate content hygiene audits, enforce taxonomy standards, and stage owner notification payloads from Highspot library exports.

## Business Problem
In active sales enablement environments, content sprawl quickly degrades platform trust. Outdated battlecards, untagged assets, and orphaned files without assigned owners prevent sales reps from finding accurate materials during live deal cycles. Manually auditing CSV exports and drafting individual follow-up emails across hundreds of assets is slow and error-prone.

## What This Tool Does
`audit_highspot.py` ingests a Highspot content library CSV export (`mock_highspot_library.csv`) and evaluates every asset against three core governance rules:
1. **Content Freshness:** Flags assets where `Last_Updated` exceeds the **180-day** governance threshold.
2. **Taxonomy Compliance:** Flags assets where `Tag_Status` is not marked `'Complete'`.
3. **Ownership Accountability:** Flags orphaned assets where `Owner_Email` is blank.

### Generated Outputs
* **`governance_report.md`:** A clean, executive-ready Markdown summary detailing audit metrics, issue breakdowns, and asset-level failure reasons.
* **`owner_notifications.json`:** A structured JSON payload (`"status": "draft - not sent"`) that consolidates flagged assets into single-digest email drafts per owner and routes ownerless files to an `Unassigned_Admin_Review` queue (`"to": null`).

---

## Project Structure
* `audit_highspot.py` — Main Python governance audit script
* `mock_highspot_library.csv` — Sample Highspot content export (read-only)
* `governance_report.md` — Generated Markdown audit summary
* `owner_notifications.json` — Generated JSON email digest payload
* `README.md` — Setup and usage documentation
* `PROJECT_OVERVIEW.md` — AI-assisted development methodology & safeguards

---

## Quick Start

### Prerequisites
* Python 3.x (Uses Python standard libraries only: `csv`, `datetime`, `json`, `os`, `argparse` — no `pip install` required).

### 1. Run a Safe Dry Run
Preview the audit findings directly in your terminal without writing or modifying any files:
`py audit_highspot.py --dry-run`

### 2. Run the Full Audit
Generate `governance_report.md` and `owner_notifications.json`:
`py audit_highspot.py`

---

## Key Features Demonstrated
* **Single-Digest Owner Grouping:** Consolidates multiple flagged assets per owner (e.g., grouping two stale assets for `sarah.j@company.com`) into one actionable notification draft rather than spamming individual emails.
* **Orphaned Content Isolation:** Routes unowned assets (`HS-103`) into an `Unassigned_Admin_Review` bucket with `"to": null` so downstream email integrations never fail on empty recipient fields.
* **Human-in-the-Loop Safety:** Marks all generated payloads as `"status": "draft - not sent"` so an administrator reviews actions before external notifications are triggered.
