#!/usr/bin/env python3
"""Rebuild the data files of an older period by undoing the changelog."""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

from export import DATA, INFO, read_csv, read_info
from update import CHANGELOG_RECORDS, ROOT, make_files, read_tables

FIRST_PERIOD = "2012-01"


def undo(tables, changes):
    """Undo changes in tables, in place. They must come newest first."""
    for c in changes:
        keys, fields = CHANGELOG_RECORDS[c["record"]]
        table, key = tables[c["record"]], tuple(c[k] for k in keys)
        values = tuple(c[f] for f in fields)
        if table.get(key) != (None if c["action"] == "delete" else values):
            raise ValueError(f"the changelog does not match the data at {c}")
        if c["action"] == "create":
            del table[key]
        elif c["action"] == "delete":
            table[key] = values
        else:
            table[key] = tuple(c[f"previous_{f}"] for f in fields)


def rebuild(data, period):
    """The tables of data as they were in period."""
    tables = read_tables(data)
    for path in sorted((data / "changelog").glob("*.csv"), reverse=True):
        if path.name[:4] >= period[:4]:
            undo(tables, (c for c in reversed(read_csv(path)) if c["period"] > period))
    return tables


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("period", help=f"YYYY-01 or YYYY-07, from {FIRST_PERIOD}")
    parser.add_argument("-o", "--output", type=Path, required=True, help="new folder for the files")
    args = parser.parse_args()
    current = json.loads((ROOT / "datapackage.json").read_text(encoding="utf-8"))["ine_source"]["period"]
    if not re.fullmatch(r"\d{4}-(01|07)", args.period) or not FIRST_PERIOD <= args.period <= current:
        parser.error(f"period must be YYYY-01 or YYYY-07, between {FIRST_PERIOD} and {current}")
    if args.output.exists():
        parser.error(f"{args.output} already exists")

    try:
        tables = rebuild(DATA, args.period)
    except ValueError as e:
        sys.exit(f"Error: {e}")
    ccaa_by_province = {code: r["ccaa_code"] for (code,), r in read_info(DATA, "province").items()}
    args.output.mkdir(parents=True)
    for level in ("ccaa", "province"):
        shutil.copy(DATA / INFO[level][0], args.output)
    for name, content in make_files(tables, ccaa_by_province).items():
        (args.output / name).write_bytes(content)


if __name__ == "__main__":
    main()
