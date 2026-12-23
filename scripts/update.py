#!/usr/bin/env python3
"""Refresh data/, including its changelog, and datapackage.json from INE and GeoNames. Meant for cron."""
import argparse
import csv
import datetime
import io
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import geonames
from export import INFO, STRUCTURE, read_csv, read_info

ROOT = Path(__file__).resolve().parent.parent
ZIP_URL = "https://www.ine.es/prodyser/callejero/caj_esp/caj_esp_{month}{year}.zip"
NAMES_URL = "https://www.ine.es/daco/daco42/codmun/diccionario{yy:02d}.xlsx"
TIMEOUT = 60
MIN_MUNICIPALITIES = 8000  # Spain has about 8,130; fewer means a truncated or changed source
MAX_MISSING_NAMES = 50  # a few new municipalities may lack a name; more means INE's names file is broken

STRUCTURE_COLUMNS = ["ccaa_code", "province_code", "municipality_code", "unit_code", "zipcode", "source"]
CHANGELOG_RECORDS = {  # record: (key columns, value columns)
    "municipality": INFO["municipality"][1:],
    "unit": INFO["unit"][1:],
    "zipcode_municipality": (["zipcode", "municipality_code"], []),
    "zipcode_unit": (["zipcode", "municipality_code", "unit_code"], []),
}
CHANGELOG_COLUMNS = ["period", "date", "action", "record", "zipcode", "municipality_code", "unit_code",
                     "name", "entity", "previous_name", "previous_entity"]


def last_modified(period):
    """Last-Modified of the period's zip, or None if INE has not published it."""
    year, month = period.split("-")
    request = urllib.request.Request(ZIP_URL.format(year=year, month=month), method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.headers["Last-Modified"] or ""
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def recent_periods(today, count=4):
    year, month = today.year, 7 if today.month >= 7 else 1
    for _ in range(count):
        yield f"{year}-{month:02d}"
        year, month = (year, 1) if month == 7 else (year - 1, 7)


def download(url, path):
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response, open(path, "wb") as f:
        shutil.copyfileobj(response, f)


def download_names(year, path):
    try:
        download(NAMES_URL.format(yy=year % 100), path)
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        download(NAMES_URL.format(yy=(year - 1) % 100), path)  # not published yet in early January


LOWER = {"de", "del", "la"}
UPPER = {"II", "III", "IV", "XIII", "XXIII"}


def title_case(text):
    # Asturian "l.l" and "h." and Catalan "l·l" are one sound: the letter after the dot stays lowercase
    text = re.sub(r"(?<=l[.·])l|(?<=h\.)\w", lambda m: m[0].lower(), text.title(), flags=re.IGNORECASE)
    for delimiter in " -/,'":
        text = delimiter.join(
            w.lower() if w.lower() in LOWER else w.upper() if w.upper() in UPPER else w[:1].upper() + w[1:]
            for w in text.split(delimiter))
    return text


def read_zip(path):
    """{(zipcode, municipality, unit): (name, entity)} from INE's street-section file."""
    units = {}
    with zipfile.ZipFile(path) as z:
        members = [n for n in z.namelist() if re.search("TRAM|Tramero|P01t", n)]
        if len(members) != 1:
            raise ValueError(f"expected one TRAM file in the INE zip, found {members}")
        with z.open(members[0]) as f:
            for line in f:
                units.setdefault((line[42:47], line[:5], line[13:20]), line[110:160])
    result = {}
    for key, names in units.items():
        key = tuple(k.decode("ascii") for k in key)
        if not re.fullmatch(r"\d{5} \d{5} \d{7}", " ".join(key)):
            raise ValueError(f"unexpected codes in the INE file: {key}")
        result[key] = tuple(title_case(n.decode("cp1252").strip()) for n in (names[25:], names[:25]))
    return result


def read_names(path):
    """{municipality code: name} from INE's xlsx (columns CODAUTO, CPRO, CMUN, DC, NOMBRE)."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(path) as z:
        strings = ["".join(t.text or "" for t in si.iter(ns + "t"))
                   for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))
    # stripped: some years the header is "NOMBRE " with a trailing space
    rows = [[(strings[int(c.findtext(ns + "v"))] if c.get("t") == "s" else c.findtext(ns + "v") or "").strip() for c in row]
            for row in sheet.iter(ns + "row")]
    header = ["CODAUTO", "CPRO", "CMUN", "DC", "NOMBRE"]
    if header not in rows:
        raise ValueError("INE municipality dictionary has changed format")
    return {r[1] + r[2]: r[4] for r in rows[rows.index(header) + 1:] if len(r) == 5 and r[4]}


def make_tables(units, names):
    """The records the changelog tracks, as {record: {key: values}}."""
    return {
        "municipality": {(mun,): (names.get(mun, ""),) for _, mun, _ in units},
        "unit": {(mun, unit): values for (_, mun, unit), values in units.items()},
        "zipcode_municipality": {(zipcode, mun): () for zipcode, mun, _ in units},
        "zipcode_unit": {key: () for key in units},
    }


def read_tables(data):
    """The same as make_tables, from the current files. Only INE's data: the changelog does not track the rest."""
    municipalities, units = read_info(data, "municipality"), read_info(data, "unit")
    links = [(r["zipcode"], r["municipality_code"], r["unit_code"]) for r in read_csv(data / STRUCTURE)
             if r["source"] == "ine"]
    return make_tables({link: (units[link[1:]]["name"], units[link[1:]]["entity"]) for link in links},
                       {code: r["name"] for (code,), r in municipalities.items()})


def changelog_rows(old, new, period, today):
    """Changes from old to new, ordered so they can be applied one by one (parents created first, deleted last)."""
    upserts, deletes = [], []
    for record, (keys, fields) in CHANGELOG_RECORDS.items():
        before, after = old[record], new[record]

        def change(action, key, values, previous=()):
            return {"period": period, "date": today, "action": action, "record": record, **dict(zip(keys, key)),
                    **dict(zip(fields, values)), **{f"previous_{f}": v for f, v in zip(fields, previous)}}

        upserts += [change("create", k, after[k]) for k in sorted(after.keys() - before.keys())]
        upserts += [change("update", k, after[k], before[k])
                    for k in sorted(after.keys() & before.keys()) if after[k] != before[k]]
        deletes = [change("delete", k, before[k]) for k in sorted(before.keys() - after.keys())] + deletes
    return upserts + deletes


def to_csv(columns, rows):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return out.getvalue().encode()


def make_files(tables, ccaa_by_province, extra=()):
    """{file name: content} for data/. extra: (zipcode, municipality or "") pairs from GeoNames."""
    zipcodes = {}
    for zipcode, mun in sorted([*tables["zipcode_municipality"], *extra]):
        if mun:
            zipcodes.setdefault(mun, []).append(zipcode)
    structure = [(ccaa_by_province[mun[:2]], mun[:2], mun, unit, zipcode, "ine")
                 for zipcode, mun, unit in tables["zipcode_unit"]]
    for zipcode, mun in extra:
        province = (mun or zipcode)[:2]
        structure.append((ccaa_by_province[province], province, mun, "", zipcode, "geonames"))
    structure.sort()
    files = {
        # one municipality per line keeps git diffs readable
        "spain_municipality_zipcodes.json": (
            "{\n" + ",\n".join(f'"{m}": {json.dumps(z)}' for m, z in sorted(zipcodes.items())) + "\n}\n").encode(),
        STRUCTURE: to_csv(STRUCTURE_COLUMNS, structure),
    }
    for record in ("municipality", "unit"):
        file, keys, fields = INFO[record]
        files[file] = to_csv(keys + fields, [k + v for k, v in sorted(tables[record].items())])
    return files


def replace_files(contents):
    """Replace all the files or none: new and old copies are on disk before the first replacement."""
    new = {path: path.with_name(path.name + ".tmp") for path in contents}
    old = {path: path.with_name(path.name + ".bak") for path in contents if path.exists()}
    try:
        for path, content in contents.items():
            new[path].write_bytes(content)
        for path, backup in old.items():
            shutil.copy2(path, backup)
        try:
            for path, tmp in new.items():
                os.replace(tmp, path)
        except BaseException:
            for path in contents:
                if path in old:
                    os.replace(old[path], path)
                else:
                    path.unlink(missing_ok=True)
            raise
    finally:
        for leftover in (*new.values(), *old.values()):
            leftover.unlink(missing_ok=True)


def update(root, force=False):
    package_path = root / "datapackage.json"
    package = json.loads(package_path.read_text(encoding="utf-8"))
    source = package.get("ine_source", {})
    today = datetime.date.today()

    for candidate in recent_periods(today):
        modified = last_modified(candidate)
        if modified is not None:
            break
    else:
        raise ValueError("INE has no data for the last 4 periods")
    if candidate < source.get("period", ""):
        raise ValueError(f"INE's newest data is {candidate}, older than the current {source['period']}")
    if not force and source == {"period": candidate, "last_modified": modified}:
        print(f"Already up to date ({candidate})")
        return

    print(f"Updating to {candidate}")
    year, month = candidate.split("-")
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor() as pool:
        zip_path, names_path, geonames_path = (Path(tmp, n) for n in ("callejero.zip", "names.xlsx", "geonames.zip"))
        downloads = [pool.submit(download, ZIP_URL.format(year=year, month=month), zip_path),
                     pool.submit(download_names, int(year), names_path),
                     pool.submit(download, geonames.URL, geonames_path)]
        for d in downloads:
            d.result()
        units, names = read_zip(zip_path), read_names(names_path)
        extra = geonames.extra_zipcodes(geonames_path, units, names)

    municipalities = {mun for _, mun, _ in units}
    if len(municipalities) < MIN_MUNICIPALITIES:
        raise ValueError(f"only {len(municipalities)} municipalities in the INE file")
    missing = sorted(municipalities - names.keys())
    if len(missing) > MAX_MISSING_NAMES:
        raise ValueError(f"{len(missing)} municipalities have no name in the INE names file")
    if missing:
        print(f"Warning: no new name for municipalities {', '.join(missing)}", file=sys.stderr)
    if bad := sorted({(zipcode, mun) for zipcode, mun, _ in units if not "01" <= zipcode[:2] <= "52"}):
        print(f"Warning: impossible zip codes from INE (zip code, municipality): {bad}", file=sys.stderr)

    data = root / "data"
    current = read_tables(data) if (data / STRUCTURE).exists() else None
    if current:
        names = {mun: name for (mun,), (name,) in current["municipality"].items()} | names
    tables = make_tables(units, names)
    changes = changelog_rows(current, tables, candidate, today) if current else []
    changelog = data / "changelog" / f"{year}.csv"
    changelog.parent.mkdir(exist_ok=True)
    log = io.StringIO()
    writer = csv.DictWriter(log, CHANGELOG_COLUMNS, lineterminator="\n")
    if not changelog.exists():
        writer.writeheader()
    writer.writerows(changes)

    major, minor, patch = package["version"].split(".")
    package["version"] = f"{major}.{minor}.{int(patch) + 1}"
    package["last_updated"] = str(today)
    package["ine_source"] = {"period": candidate, "last_modified": modified}

    ccaa_by_province = {code: r["ccaa_code"] for (code,), r in read_info(data, "province").items()}
    contents = {data / name: content for name, content in make_files(tables, ccaa_by_province, extra).items()}
    contents[changelog] = (changelog.read_bytes() if changelog.exists() else b"") + log.getvalue().encode()
    # last: an interrupted run keeps the old period here and is retried
    contents[package_path] = (json.dumps(package, ensure_ascii=False, indent=4) + "\n").encode()
    replace_files(contents)
    print(f"Done: {len(municipalities)} municipalities, {len(units)} rows, {len(changes)} changes, "
          f"{len({z for z, _ in extra})} zip codes from GeoNames ({sum(not m for _, m in extra)} without municipality)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="update even if INE has nothing new")
    args = parser.parse_args()
    try:
        update(ROOT, args.force)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, ET.ParseError) as e:
        sys.exit(f"Error, nothing updated: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
