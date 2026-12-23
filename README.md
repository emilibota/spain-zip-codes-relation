# Spain zip codes

[Leer en español](README.es.md)

Every Spanish zip code linked to its municipality, province, autonomous community (CCAA) and population units, ready to use as JSON or CSV. A Python script exports the exact levels and fields you need.

Source: Spain's National Statistics Institute (INE), from the [electoral roll street directory](https://www.ine.es/prodyser/callejero/) and the [list of municipalities](https://www.ine.es/daco/daco42/codmun/). INE publishes new data twice a year, and this repository updates itself.

## Data

The files in [data/](data/) are uncompressed, so you can use them straight from GitHub:

    https://raw.githubusercontent.com/emilibota/spain-zip-codes-relation/master/data/spain_municipality_zipcodes.json

| File | Contents |
|---|---|
| `spain_municipality_zipcodes.json` | Zip codes of each municipality: `{"29076": ["29610", "29612"], ...}` |
| `spain_all_levels_structure.csv` | `ccaa_code`, `province_code`, `municipality_code`, `unit_code`, `zipcode` |
| `spain_ccaa.csv` | `ccaa_code`, `name`, `iso` |
| `spain_provinces.csv` | `province_code`, `ccaa_code`, `name`, `iso` |
| `spain_municipalities.csv` | `municipality_code`, `name` |
| `spain_units.csv` | `municipality_code`, `unit_code`, `name` (nucleus), `entity` (singular entity) |
| `changelog/YYYY.csv` | Every change since January 2012, one file per year ([format](#changelog)) |

Good to know:

- Codes are text: keep the leading zeros. Excel and pandas drop them by default.
- A zip code can belong to several municipalities, sometimes in different provinces.
- `unit_code` is only unique within its municipality, so join on `municipality_code` and `unit_code`.
- `*Diseminado*` as a unit name means scattered housing outside any nucleus.
- Codes are published as INE provides them, including its mistakes: `56662` (municipality `45006`) is not a possible zip code.
- ISO 3166-2 has no province code for Ceuta and Melilla; their autonomous city code is used instead.

## Export

Requires Python 3.11 or later, with no dependencies.

    python scripts/export.py --levels LEVEL,... [--info LEVEL=FIELD,...] [--format json|csv] [--gzip] [--data DIR] [-o FILE]

`--levels` sets the levels, nested in the order given:

| Level | Contents | Fields for `--info` |
|---|---|---|
| `ccaa` | Autonomous community | `name`, `iso` |
| `province` | Province | `name`, `iso` |
| `municipality` | Municipality | `name` |
| `zipcode` | Zip code | |
| `unit` | Population unit (needs `municipality` before it) | `name`, `entity` |

- `--info` can be repeated, once per level. Without it, the last level is a plain list of codes.
- `--format` is `json` (default) or `csv`, with one row per combination.
- `--gzip` compresses the output. Without `-o`, it goes to standard output.

For example:

    python scripts/export.py --levels ccaa,province,municipality,zipcode \
        --info ccaa=name,iso --info municipality=name -o output.json

```json
[{"code": "01", "name": "Andalucía", "iso": "ES-AN", "children": [
  {"code": "29", "children": [
    {"code": "29069", "name": "Marbella", "children": ["29601", "29602"]}]}]}]
```

    # Zip codes of each municipality, as compressed CSV
    python scripts/export.py --levels municipality,zipcode --info municipality=name --format csv --gzip -o zipcodes.csv.gz

    # Municipalities of each zip code
    python scripts/export.py --levels zipcode,municipality --info municipality=name

    # Population units in each zip code
    python scripts/export.py --levels municipality,zipcode,unit --info unit=name

## Update

The [update-data.yml](.github/workflows/update-data.yml) workflow checks INE every Monday and commits the new data, if any. You can also start it from the Actions tab, or run the script yourself:

    python scripts/update.py [--force]

It finds the latest period published by INE. If it is new, or INE has reissued it, the script rewrites `data/` (except `spain_ccaa.csv` and `spain_provinces.csv`, which are fixed), adds the changes to `data/changelog/` and updates `datapackage.json`. Otherwise it changes nothing. It never commits.

`--force` updates even if there is nothing new. On failure it exits with a non-zero code and leaves the files as they were. If the machine is cut off in the middle of an update, run `git checkout -- data datapackage.json` and try again.

## Changelog

[data/changelog/](data/changelog/) has one CSV per year, from 2012 (which starts with the changes of July), with one row per change. New periods are added at the end of their year's file.

- **To keep your own records up to date,** apply the new rows in order: records are created before anything that depends on them, and deleted after it.
- **To rebuild an older period,** use `rebuild.py` (next section). To do it with your own tools, start from the current files in `data/` and undo the rows from the newest to the oldest: a `create` by deleting the record, a `delete` by adding it back with its values, and an `update` by restoring the `previous_` values.

| Column | Contents |
|---|---|
| `period`, `date` | INE period, and date the row was added here (2012 to 2026-07 were added together) |
| `action` | `create`, `update` or `delete` |
| `record` | What kind of record changed (next table) |
| `zipcode`, `municipality_code`, `unit_code` | Key of the record |
| `name`, `entity` | New values (for `delete`, the last known ones) |
| `previous_name`, `previous_entity` | Previous values, only for `update` |

| `record` | Key | Values |
|---|---|---|
| `municipality` | `municipality_code` | `name` |
| `unit` | `municipality_code`, `unit_code` | `name`, `entity` |
| `zipcode_municipality` | `zipcode`, `municipality_code` | |
| `zipcode_unit` | `zipcode`, `municipality_code`, `unit_code` | |

Columns that do not apply to a record are empty. INE can reissue a period, so the same `period` may appear with several dates.

Not every change happened on the ground. INE renamed many units to their official names, and two large jumps probably come from changes in its source file: July 2021 removes about 3,500 units, and July 2023 about 700 zip code–municipality pairs.

## Rebuild an older period

    python scripts/rebuild.py 2015-07 -o data-2015-07

This writes the same files as `data/`, as they were in that period, to a new folder. Any period from `2012-01` works (month `01` or `07`). To export from it, add `--data`:

    python scripts/export.py --data data-2015-07 --levels municipality,zipcode

## Matching other INE datasets

`unit_code` has 7 digits, while other INE datasets, such as [population by population unit](https://www.ine.es/nomen2/index.do), use 6. The extra one is a check digit. The structure is `CCSSDNN`: `CC` collective entity, `SS` singular entity, `D` check digit and `NN` nucleus (99 is scattered housing). Remove the fifth digit to get the 6-digit code.

## Tests

    python -m unittest discover -s scripts

## License and credits

Free to use, also commercially:

- **Code:** [MIT](LICENSE).
- **Data:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), under [INE's terms](https://www.ine.es/dyngs/AYU/index.htm?cid=125). If you reuse it, credit INE: "Elaboración propia con datos extraídos del sitio web del INE: www.ine.es". INE does not take part in or endorse this project. The date of INE's source file is under `ine_source` in [datapackage.json](datapackage.json).

By Emili Bota, based on the original dataset by Iñigo Flores and its contributors.

If this saves you some time, please [buy me a coffee](https://buymeacoffee.com/emilibota)! ☕
