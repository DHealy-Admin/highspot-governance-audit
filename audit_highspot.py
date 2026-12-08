#!/usr/bin/env python3
"""
audit_highspot.py - Highspot Content Governance & Audit script.

Reads a Highspot content library export (CSV), flags assets that need
attention, and produces:

  * governance_report.md      - human-readable summary of flagged assets
  * owner_notifications.json  - draft email reminders grouped by Owner_Email
                                (assets with no owner go to
                                'Unassigned_Admin_Review')

An asset is flagged when:
  1. Last_Updated is more than 180 days before today (or cannot be parsed)
  2. Tag_Status is not 'Complete'
  3. Owner_Email is blank

Safeguards:
  * The input CSV is opened read-only and is never written to.
  * Malformed dates and missing columns log a warning instead of crashing.
  * --dry-run prints the summary to the terminal and writes no files.

Uses only the Python standard library.

Usage:
    python audit_highspot.py
    python audit_highspot.py --dry-run
    python audit_highspot.py --input path/to/export.csv --output-dir reports/
    python audit_highspot.py --stale-days 90 --as-of 2026-12-01
"""

import argparse
import csv
import datetime
import json
import logging
import os
import sys

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_INPUT = "mock_highspot_library.csv"
REPORT_FILENAME = "governance_report.md"
NOTIFICATIONS_FILENAME = "owner_notifications.json"
DEFAULT_STALE_DAYS = 180
UNASSIGNED_BUCKET = "Unassigned_Admin_Review"

COL_LAST_UPDATED = "Last_Updated"
COL_TAG_STATUS = "Tag_Status"
COL_OWNER = "Owner_Email"
REQUIRED_COLUMNS = (COL_LAST_UPDATED, COL_TAG_STATUS, COL_OWNER)

# Optional identifying columns; the first one found is used.
ID_COLUMN_CANDIDATES = ("Asset_ID", "ID", "Content_ID", "Item_ID")
NAME_COLUMN_CANDIDATES = ("Asset_Name", "Title", "Name", "Content_Name", "Item_Name")

# Date formats accepted for Last_Updated, tried in order.
DATE_FORMATS = (
    "%Y-%m-%d",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%dT%H:%M:%SZ",
    "%Y-%m-%d %H:%M:%S",
    "%m/%d/%Y",
    "%m/%d/%y",
    "%Y/%m/%d",
    "%b %d, %Y",
    "%B %d, %Y",
    "%d-%b-%Y",
)

REASON_STALE = "Outdated"
REASON_BAD_DATE = "Invalid date"
REASON_TAGS = "Incomplete tags"
REASON_NO_OWNER = "Missing owner"

log = logging.getLogger("audit_highspot")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def parse_date(raw):
    """Return a datetime.date for raw, or None if it can't be parsed."""
    value = (raw or "").strip()
    if not value:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    # Last resort: ISO 8601 with offsets/fractions (e.g. 2026-01-05T10:00:00+00:00)
    try:
        return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        return None


def first_present(fieldnames, candidates):
    """Return the first candidate column name present in fieldnames (case-insensitive)."""
    lookup = {f.strip().lower(): f for f in fieldnames}
    for c in candidates:
        if c.lower() in lookup:
            return lookup[c.lower()]
    return None


def same_file(path_a, path_b):
    """True if both paths point at the same file on disk."""
    try:
        return os.path.exists(path_a) and os.path.exists(path_b) and os.path.samefile(path_a, path_b)
    except OSError:
        return os.path.abspath(path_a) == os.path.abspath(path_b)


def md_escape(text):
    """Escape characters that would break a Markdown table cell."""
    return str(text).replace("|", "\\|").replace("\n", " ").strip()


# ---------------------------------------------------------------------------
# Core audit
# ---------------------------------------------------------------------------

def load_assets(csv_path):
    """
    Read the CSV read-only. Returns (rows, column_map).

    column_map maps logical names -> actual header names (or None if missing).
    Raises FileNotFoundError / csv.Error / UnicodeDecodeError to the caller.
    """
    # 'r' mode only: this script never opens the source file for writing.
    with open(csv_path, mode="r", newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        fieldnames = [f for f in (reader.fieldnames or []) if f is not None]
        if not fieldnames:
            raise ValueError("CSV has no header row")

        # Normalise header whitespace so ' Owner_Email ' still matches.
        column_map = {}
        for col in REQUIRED_COLUMNS:
            column_map[col] = first_present(fieldnames, (col,))
            if column_map[col] is None:
                log.warning("Missing column '%s' - checks that need it will be skipped.", col)
        column_map["id"] = first_present(fieldnames, ID_COLUMN_CANDIDATES)
        column_map["name"] = first_present(fieldnames, NAME_COLUMN_CANDIDATES)
        if column_map["id"] is None and column_map["name"] is None:
            log.warning("No asset ID or name column found - assets will be identified by row number.")

        rows = []
        for line_no, row in enumerate(reader, start=2):  # line 1 is the header
            try:
                if row is None or not any((v or "").strip() for k, v in row.items() if k is not None):
                    continue  # skip blank lines
                if None in row:
                    log.warning("Row %d has more fields than the header; extra values ignored.", line_no)
                rows.append((line_no, row))
            except Exception as exc:  # defensive: never let one bad row stop the audit
                log.warning("Row %d could not be read (%s); skipped.", line_no, exc)
        return rows, column_map


def audit_assets(rows, column_map, today, stale_days):
    """Apply governance rules. Returns the list of flagged assets."""
    cutoff = today - datetime.timedelta(days=stale_days)
    flagged = []

    def get(row, logical):
        col = column_map.get(logical)
        if col is None:
            return None
        return (row.get(col) or "").strip()

    for line_no, row in rows:
        try:
            asset_id = get(row, "id") or ""
            asset_name = get(row, "name") or ""
            label = asset_name or asset_id or "Row %d" % line_no
            reasons = []
            details = []

            # Rule 1: outdated content
            raw_date = get(row, COL_LAST_UPDATED)
            updated = None
            if raw_date is not None:
                updated = parse_date(raw_date)
                if updated is None:
                    if raw_date:
                        log.warning("Row %d (%s): malformed Last_Updated value '%s'.", line_no, label, raw_date)
                        details.append("Last_Updated '%s' could not be read as a date" % raw_date)
                    else:
                        log.warning("Row %d (%s): Last_Updated is blank.", line_no, label)
                        details.append("Last_Updated is blank")
                    reasons.append(REASON_BAD_DATE)
                elif updated > today:
                    log.warning("Row %d (%s): Last_Updated %s is in the future.", line_no, label, updated)
                elif updated < cutoff:
                    age = (today - updated).days
                    reasons.append(REASON_STALE)
                    details.append("Last updated %s (%d days ago, limit is %d)" % (updated.isoformat(), age, stale_days))

            # Rule 2: tagging incomplete
            tag_status = get(row, COL_TAG_STATUS)
            if tag_status is not None and tag_status.lower() != "complete":
                reasons.append(REASON_TAGS)
                details.append("Tag_Status is '%s'" % tag_status if tag_status else "Tag_Status is blank")

            # Rule 3: no owner
            owner = get(row, COL_OWNER)
            if owner is not None and not owner:
                reasons.append(REASON_NO_OWNER)
                details.append("Owner_Email is blank")

            if reasons:
                flagged.append({
                    "row": line_no,
                    "asset_id": asset_id,
                    "asset_name": asset_name,
                    "label": label,
                    "owner_email": owner or "",
                    "last_updated": updated.isoformat() if updated else (raw_date or ""),
                    "tag_status": tag_status or "",
                    "reasons": reasons,
                    "details": details,
                })
        except Exception as exc:  # defensive: log and continue
            log.warning("Row %d could not be audited (%s); skipped.", line_no, exc)

    return flagged


# ---------------------------------------------------------------------------
# Output builders
# ---------------------------------------------------------------------------

def count_reasons(flagged):
    counts = {REASON_STALE: 0, REASON_BAD_DATE: 0, REASON_TAGS: 0, REASON_NO_OWNER: 0}
    for a in flagged:
        for r in a["reasons"]:
            counts[r] = counts.get(r, 0) + 1
    return counts


def group_by_owner(flagged):
    groups = {}
    for a in flagged:
        key = a["owner_email"] or UNASSIGNED_BUCKET
        groups.setdefault(key, []).append(a)
    # Owners alphabetically, unassigned bucket last.
    ordered = sorted(k for k in groups if k != UNASSIGNED_BUCKET)
    if UNASSIGNED_BUCKET in groups:
        ordered.append(UNASSIGNED_BUCKET)
    return [(k, groups[k]) for k in ordered]


def build_summary_text(source, today, stale_days, total, flagged):
    counts = count_reasons(flagged)
    lines = [
        "Highspot Content Governance Audit",
        "=================================",
        "Source file   : %s" % source,
        "Audit date    : %s (stale if older than %d days)" % (today.isoformat(), stale_days),
        "Assets checked: %d" % total,
        "Assets flagged: %d" % len(flagged),
        "",
        "Issues found:",
        "  Outdated (> %d days) : %d" % (stale_days, counts[REASON_STALE]),
        "  Invalid date         : %d" % counts[REASON_BAD_DATE],
        "  Incomplete tags      : %d" % counts[REASON_TAGS],
        "  Missing owner        : %d" % counts[REASON_NO_OWNER],
    ]
    if flagged:
        lines += ["", "Flagged assets:"]
        for owner, assets in group_by_owner(flagged):
            lines.append("  %s (%d)" % (owner, len(assets)))
            for a in assets:
                lines.append("    - %s: %s" % (a["label"], "; ".join(a["details"])))
    return "\n".join(lines)


def build_report_md(source, today, stale_days, total, flagged):
    counts = count_reasons(flagged)
    out = []
    out.append("# Highspot Content Governance Report")
    out.append("")
    out.append("- **Audit date:** %s" % today.isoformat())
    out.append("- **Source file:** `%s`" % os.path.basename(source))
    out.append("- **Assets checked:** %d" % total)
    pct = (100.0 * len(flagged) / total) if total else 0.0
    out.append("- **Assets flagged:** %d (%.0f%%)" % (len(flagged), pct))
    out.append("")
    out.append("## Summary by issue")
    out.append("")
    out.append("| Issue | Rule | Assets |")
    out.append("|---|---|---|")
    out.append("| Outdated | Last_Updated more than %d days ago | %d |" % (stale_days, counts[REASON_STALE]))
    out.append("| Invalid date | Last_Updated blank or unreadable | %d |" % counts[REASON_BAD_DATE])
    out.append("| Incomplete tags | Tag_Status is not 'Complete' | %d |" % counts[REASON_TAGS])
    out.append("| Missing owner | Owner_Email is blank | %d |" % counts[REASON_NO_OWNER])
    out.append("")
    out.append("_An asset can fail more than one rule, so issue counts may add up to more than the flagged total._")
    out.append("")

    if not flagged:
        out.append("## Flagged assets")
        out.append("")
        out.append("No assets failed the governance checks. Nice work.")
        out.append("")
        return "\n".join(out)

    out.append("## Flagged assets by owner")
    out.append("")
    for owner, assets in group_by_owner(flagged):
        heading = "Unassigned (needs admin review)" if owner == UNASSIGNED_BUCKET else owner
        out.append("### %s (%d)" % (heading, len(assets)))
        out.append("")
        out.append("| Asset | Asset ID | Last updated | Tag status | Why it failed |")
        out.append("|---|---|---|---|---|")
        for a in assets:
            out.append("| %s | %s | %s | %s | %s |" % (
                md_escape(a["asset_name"] or a["label"]),
                md_escape(a["asset_id"] or "-"),
                md_escape(a["last_updated"] or "-"),
                md_escape(a["tag_status"] or "-"),
                md_escape("; ".join(a["details"])),
            ))
        out.append("")

    out.append("## Recommended next steps")
    out.append("")
    out.append("1. Send the draft reminders in `%s` to each owner." % NOTIFICATIONS_FILENAME)
    out.append("2. Assign an owner to every asset in the Unassigned bucket.")
    out.append("3. Archive or refresh outdated content, and finish tagging so it stays searchable.")
    out.append("")
    return "\n".join(out)


def build_notifications(today, stale_days, flagged):
    notifications = {}
    for owner, assets in group_by_owner(flagged):
        asset_lines = []
        for a in assets:
            asset_lines.append("- %s: %s" % (a["label"], "; ".join(a["details"])))
        if owner == UNASSIGNED_BUCKET:
            to = None
            subject = "[Admin review] %d Highspot asset(s) have no owner" % len(assets)
            body = (
                "Hi Admin team,\n\n"
                "The content governance audit on %s found %d asset(s) with no Owner_Email. "
                "Please assign an owner to each, then resolve any other issues listed:\n\n%s\n\n"
                "Thanks,\nContent Governance"
            ) % (today.isoformat(), len(assets), "\n".join(asset_lines))
        else:
            to = owner
            subject = "Action needed: %d of your Highspot asset(s) need attention" % len(assets)
            body = (
                "Hi,\n\n"
                "The content governance audit on %s flagged %d asset(s) you own. "
                "Please review and update them:\n\n%s\n\n"
                "Content not updated within %d days may be archived.\n\n"
                "Thanks,\nContent Governance"
            ) % (today.isoformat(), len(assets), "\n".join(asset_lines), stale_days)

        notifications[owner] = {
            "to": to,
            "subject": subject,
            "body": body,
            "asset_count": len(assets),
            "assets": [
                {
                    "asset_id": a["asset_id"],
                    "asset_name": a["asset_name"],
                    "last_updated": a["last_updated"],
                    "tag_status": a["tag_status"],
                    "issues": a["reasons"],
                    "details": a["details"],
                }
                for a in assets
            ],
        }
    return {
        "generated_on": today.isoformat(),
        "stale_threshold_days": stale_days,
        "status": "draft - not sent",
        "notifications": notifications,
    }


def write_text(path, text):
    with open(path, mode="w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def parse_args(argv):
    p = argparse.ArgumentParser(description="Audit a Highspot content library CSV for governance issues.")
    p.add_argument("--input", default=DEFAULT_INPUT,
                   help="Path to the library CSV (default: %(default)s). Opened read-only.")
    p.add_argument("--output-dir", default=".",
                   help="Folder for %s and %s (default: current folder)." % (REPORT_FILENAME, NOTIFICATIONS_FILENAME))
    p.add_argument("--dry-run", action="store_true",
                   help="Print the summary to the terminal and write no files.")
    p.add_argument("--stale-days", type=int, default=DEFAULT_STALE_DAYS,
                   help="Flag assets not updated in more than this many days (default: %(default)s).")
    p.add_argument("--as-of", default=None,
                   help="Audit as if today were this date (YYYY-MM-DD). Useful for repeatable tests.")
    return p.parse_args(argv)


def main(argv=None):
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args(argv)

    if args.stale_days < 0:
        log.error("--stale-days must be zero or more.")
        return 2

    if args.as_of:
        today = parse_date(args.as_of)
        if today is None:
            log.error("--as-of '%s' is not a valid date (use YYYY-MM-DD).", args.as_of)
            return 2
    else:
        today = datetime.date.today()

    # Load (read-only)
    try:
        rows, column_map = load_assets(args.input)
    except FileNotFoundError:
        log.error("Input file not found: %s", args.input)
        return 1
    except (OSError, UnicodeDecodeError, csv.Error, ValueError) as exc:
        log.error("Could not read %s: %s", args.input, exc)
        return 1

    if all(column_map[c] is None for c in REQUIRED_COLUMNS):
        log.warning("None of the governance columns (%s) were found; nothing to audit.",
                    ", ".join(REQUIRED_COLUMNS))

    flagged = audit_assets(rows, column_map, today, args.stale_days)
    summary = build_summary_text(args.input, today, args.stale_days, len(rows), flagged)

    if args.dry_run:
        print(summary)
        print("\n[dry run] No files were written.")
        return 0

    report_path = os.path.join(args.output_dir, REPORT_FILENAME)
    notif_path = os.path.join(args.output_dir, NOTIFICATIONS_FILENAME)

    # Safeguard: never let an output path land on the source CSV.
    for out_path in (report_path, notif_path):
        if same_file(out_path, args.input):
            log.error("Refusing to write %s: it is the input file.", out_path)
            return 1

    try:
        os.makedirs(args.output_dir, exist_ok=True)
        write_text(report_path, build_report_md(args.input, today, args.stale_days, len(rows), flagged))
        write_text(notif_path, json.dumps(build_notifications(today, args.stale_days, flagged), indent=2) + "\n")
    except OSError as exc:
        log.error("Could not write output files: %s", exc)
        return 1

    print(summary)
    print("\nWrote %s" % report_path)
    print("Wrote %s" % notif_path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
