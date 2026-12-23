#!/usr/bin/env python3
"""Export Spanish zip codes (INE, completed with GeoNames) as nested JSON, CSV or GeoJSON with the chosen levels and info."""
import argparse
import csv
import gzip
import io
import json
import os
import sys
from pathlib import Path

import shapes
from geonames import normalize

DATA = Path(__file__).resolve().parent.parent / "data"
STRUCTURE = "spain_all_levels_structure.csv"

LEVELS = {  # level: its column in STRUCTURE
    "ccaa": "ccaa_code",
    "province": "province_code",
    "municipality": "municipality_code",
    "zipcode": "zipcode",
    "unit": "unit_code",
}
INFO = {  # level: (file, key columns, info fields)
    "ccaa": ("spain_ccaa.csv", ["ccaa_code"], ["name", "iso"]),
    "province": ("spain_provinces.csv", ["province_code"], ["name", "iso"]),
    "municipality": ("spain_municipalities.csv", ["municipality_code"], ["name"]),
    "unit": ("spain_units.csv", ["municipality_code", "unit_code"], ["name", "entity"]),
}


def read_csv(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_info(data, level):
    """{key: {field: value}} for a level."""
    file, keys, _ = INFO[level]
    return {tuple(r[k] for k in keys): r for r in read_csv(data / file)}


def matching_keys(data, level, value):
    """Keys of the records of a level whose code or name is value."""
    name = normalize(value)
    return {key for key, r in read_info(data, level).items()
            if key[-1] == value or name in map(normalize, (r["name"], *r["name"].split("/")))}


def filter_rows(rows, data, filters):
    """Keep the rows that match every level in filters ({level: values}), with any of its values."""
    for level, values in filters.items():
        columns = INFO[level][1] if level in INFO else [LEVELS[level]]
        wanted = set()
        for value in values:
            # names can have commas ("Coruña, A"), so a list is only split if it is not a name
            for v in [value] if level in INFO and matching_keys(data, level, value) else value.split(","):
                found = matching_keys(data, level, v) if level in INFO else {(v,)} & {(r[LEVELS[level]],) for r in rows}
                if not found:
                    raise ValueError(f"nothing matches the filter {level}={v}")
                wanted |= found
        rows = [r for r in rows if tuple(r[c] for c in columns) in wanted]
    if not rows:
        raise ValueError("nothing matches all the filters together")
    return rows


def build_tree(rows, tables, levels, info):
    """Nest rows as {code: (info values, children)}, following the order of levels."""
    root = {}
    for row in rows:
        node = root
        for level in levels:
            code = row[LEVELS[level]]
            if not code:  # GeoNames zip codes have no unit, and some no municipality
                break
            if code not in node:
                values = []
                if level in info:
                    record = tables[level][tuple(row[k] for k in INFO[level][1])]
                    values = [record[field] for field in info[level]]
                node[code] = (values, {})
            node = node[code][1]
    return root


def to_json(node, levels, info):
    fields = info.get(levels[0], [])
    rest = levels[1:]
    if not rest and not fields:
        return sorted(node)
    result = []
    for code, (values, children) in sorted(node.items()):
        item = {"code": code, **dict(zip(fields, values))}
        if rest:
            item["children"] = to_json(children, rest, info)
        result.append(item)
    return result


def to_rows(node, width, prefix=()):
    for code, (values, children) in sorted(node.items()):
        row = (*prefix, code, *values)
        if children:
            yield from to_rows(children, width, row)
        else:
            yield row + ("",) * (width - len(row))


def to_geojson(header, rows, level):
    """One feature per row, with the shape of its level (null if there is none) and the row as properties."""
    records = [dict(zip(header, row)) for row in rows]
    geometries = shapes.read_shapes(level, {r[level] for r in records})
    if missing := {r[level] for r in records} - geometries.keys():
        print(f"Warning: {len(missing)} of level {level} have no shape (null geometry)", file=sys.stderr)
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": r, "geometry": geometries.get(r[level])} for r in records]}


def render(rows, tables, levels, info, fmt):
    tree = build_tree(rows, tables, levels, info)
    if fmt == "json":
        return json.dumps(to_json(tree, levels, info), ensure_ascii=False) + "\n"
    header = [c for lv in levels for c in (lv, *(f"{lv}_{f}" for f in info.get(lv, [])))]
    table = to_rows(tree, len(header))
    if fmt == "geojson":
        return json.dumps(to_geojson(header, table, levels[-1]), ensure_ascii=False, separators=(",", ":")) + "\n"
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(table)
    return out.getvalue()


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="info fields per level:\n"
        + "\n".join(f"  {lv}: {', '.join(fields)}" for lv, (_, _, fields) in INFO.items())
        + "\n\nexample:\n  %(prog)s --levels ccaa,province,municipality,zipcode"
        " --info ccaa=name,iso --info municipality=name --gzip -o out.json.gz",
    )
    parser.add_argument("--levels", required=True, metavar="LEVEL,...",
                        help=f"levels to output, nested in this order: {', '.join(LEVELS)}")
    parser.add_argument("--info", action="append", default=[], metavar="LEVEL=FIELD,...",
                        help="extra info for a level (repeatable)")
    parser.add_argument("--format", choices=("json", "csv", "geojson"), default="json",
                        help="default: json; geojson has the shapes of the last level, and needs build_shapes.py run once")
    parser.add_argument("--filter", action="append", default=[], metavar="LEVEL=VALUE,...",
                        help="keep only these codes or names (repeatable; the level need not be in --levels)")
    parser.add_argument("--gzip", action="store_true", help="gzip the output")
    parser.add_argument("--only-ine", action="store_true", help="leave out the zip codes that come from GeoNames")
    parser.add_argument("--data", type=Path, default=DATA, help="folder to read, such as one made by rebuild.py")
    parser.add_argument("-o", "--output", type=Path, help="output file (default: stdout)")
    args = parser.parse_args(argv)

    args.levels = args.levels.split(",")
    for level in args.levels:
        if level not in LEVELS:
            parser.error(f"unknown level '{level}' (choose from {', '.join(LEVELS)})")
    if len(set(args.levels)) != len(args.levels):
        parser.error("--levels has duplicates")
    if "unit" in args.levels and "municipality" not in args.levels[:args.levels.index("unit")]:
        parser.error("'unit' needs 'municipality' before it: unit codes repeat between municipalities")

    if args.format == "geojson" and args.levels[-1] not in shapes.FILES:
        parser.error(f"--format geojson has no shapes for '{args.levels[-1]}': end --levels with {', '.join(shapes.FILES)}")

    filters = {}
    for item in args.filter:
        level, _, value = item.partition("=")
        if level not in LEVELS or not value:
            parser.error(f"--filter {item}: must be LEVEL=VALUE, with a level from {', '.join(LEVELS)}")
        filters.setdefault(level, []).append(value)
    args.filter = filters

    info = {}
    for item in args.info:
        level, _, fields = item.partition("=")
        if level not in args.levels:
            parser.error(f"--info {item}: '{level}' is not in --levels")
        available = INFO[level][2] if level in INFO else []
        for field in fields.split(","):
            if field not in available:
                parser.error(f"--info {item}: '{level}' has no field '{field}' "
                             f"(available: {', '.join(available) or 'none'})")
            if field not in info.setdefault(level, []):
                info[level].append(field)
    args.info = info
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.format == "geojson" and not (shapes.SHAPES / shapes.FILES[args.levels[-1]]).exists():
        sys.exit("Error: generate the shapes first, only once: python scripts/build_shapes.py (needs Node.js)")
    tables = {level: read_info(args.data, level) for level in args.info}
    rows = read_csv(args.data / STRUCTURE)
    if args.only_ine:
        rows = [r for r in rows if r["source"] == "ine"]
    try:
        rows = filter_rows(rows, args.data, args.filter)
    except ValueError as e:
        sys.exit(f"Error: {e}")
    content = render(rows, tables, args.levels, args.info, args.format).encode()
    if args.gzip:
        content = gzip.compress(content, mtime=0)
    if args.output:
        args.output.write_bytes(content)
    else:
        try:
            sys.stdout.buffer.write(content)
            sys.stdout.flush()
        except BrokenPipeError:  # the reader (such as head) closed early
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


if __name__ == "__main__":
    main()
