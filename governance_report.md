# Highspot Content Governance Report

- **Audit date:** 2026-12-08
- **Source file:** `mock_highspot_library.csv`
- **Assets checked:** 5
- **Assets flagged:** 4 (80%)

## Summary by issue

| Issue | Rule | Assets |
|---|---|---|
| Outdated | Last_Updated more than 180 days ago | 3 |
| Invalid date | Last_Updated blank or unreadable | 0 |
| Incomplete tags | Tag_Status is not 'Complete' | 2 |
| Missing owner | Owner_Email is blank | 1 |

_An asset can fail more than one rule, so issue counts may add up to more than the flagged total._

## Flagged assets by owner

### alex.r@company.com (1)

| Asset | Asset ID | Last updated | Tag status | Why it failed |
|---|---|---|---|---|
| Healthcare Security Compliance Deck | HS-104 | 2026-11-01 | Incomplete | Tag_Status is 'Incomplete' |

### sarah.j@company.com (2)

| Asset | Asset ID | Last updated | Tag status | Why it failed |
|---|---|---|---|---|
| Enterprise Pricing Guide 2025 | HS-101 | 2025-01-15 | Complete | Last updated 2025-01-15 (692 days ago, limit is 180) |
| Discovery Call Script v1 | HS-105 | 2025-11-30 | Complete | Last updated 2025-11-30 (373 days ago, limit is 180) |

### Unassigned (needs admin review) (1)

| Asset | Asset ID | Last updated | Tag status | Why it failed |
|---|---|---|---|---|
| Legacy Product One-Pager | HS-103 | 2024-08-22 | Missing_Tags | Last updated 2024-08-22 (838 days ago, limit is 180); Tag_Status is 'Missing_Tags'; Owner_Email is blank |

## Recommended next steps

1. Send the draft reminders in `owner_notifications.json` to each owner.
2. Assign an owner to every asset in the Unassigned bucket.
3. Archive or refresh outdated content, and finish tagging so it stays searchable.
