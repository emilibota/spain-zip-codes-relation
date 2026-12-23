# Spain zip codes

[Leer en español](README.es.md)

Every Spanish zip code linked to its municipality, province, autonomous community (CCAA) and population units, ready to use as JSON or CSV. A Python script exports the exact levels, fields and areas you need, also as GeoJSON with their shapes.

Source: Spain's National Statistics Institute (INE), from the [electoral roll street directory](https://www.ine.es/prodyser/callejero/) and the [list of municipalities](https://www.ine.es/daco/daco42/codmun/), completed with zip codes from [GeoNames](https://www.geonames.org). INE publishes new data twice a year, and this repository updates itself.

## Data

The files in [data/](data/) are uncompressed, so you can use them straight from GitHub:

    https://raw.githubusercontent.com/emilibota/spain-zip-codes-relation/master/data/spain_municipality_zipcodes.json

| File | Contents |
|---|---|
| `spain_municipality_zipcodes.json` | Zip codes of each municipality: `{"29076": ["29610", "29612"], ...}` |
| `spain_all_levels_structure.csv` | `ccaa_code`, `province_code`, `municipality_code`, `unit_code`, `zipcode`, `source` (`ine` or `geonames`) |
| `spain_ccaa.csv` | `ccaa_code`, `name`, `iso` |
| `spain_provinces.csv` | `province_code`, `ccaa_code`, `name`, `iso` |
| `spain_municipalities.csv` | `municipality_code`, `name` |
| `spain_units.csv` | `municipality_code`, `unit_code`, `name` (nucleus), `entity` (singular entity) |
| `changelog/YYYY.csv` | Every change since January 2012, one file per year ([format](#changelog)) |

Good to know:

- Codes are text: keep the leading zeros. Excel and pandas drop them by default.
- A zip code can belong to several municipalities, sometimes in different provinces.
- INE only has the zip codes of addresses in the electoral roll. About 420 more come from GeoNames, marked `geonames` in `source`. They have no `unit_code`, and their municipality is worked out from codes, names and coordinates, so it can be wrong. Some may be codes no longer in use.
- Where the municipality of a GeoNames zip code could not be worked out (about 60), `municipality_code` is empty in `spain_all_levels_structure.csv`, and the zip code is not in `spain_municipality_zipcodes.json`.
- `unit_code` is only unique within its municipality, so join on `municipality_code` and `unit_code`.
- `*Diseminado*` as a unit name means scattered housing outside any nucleus.
- Codes are published as INE provides them, including its mistakes: `56662` (municipality `45006`) is not a possible zip code.
- ISO 3166-2 has no province code for Ceuta and Melilla; their autonomous city code is used instead.

## Export

Requires Python 3.11 or later, with no dependencies.

    python scripts/export.py --levels LEVEL,... [--info LEVEL=FIELD,...] [--format json|csv|geojson] [--filter LEVEL=VALUE,...] [--only-ine] [--gzip] [--data DIR] [-o FILE]

`--levels` sets the levels, nested in the order given:

| Level | Contents | Fields for `--info` |
|---|---|---|
| `ccaa` | Autonomous community | `name`, `iso` |
| `province` | Province | `name`, `iso` |
| `municipality` | Municipality | `name` |
| `zipcode` | Zip code | |
| `unit` | Population unit (needs `municipality` before it) | `name`, `entity` |

- `--info` can be repeated, once per level. Without it, the last level is a plain list of codes.
- `--format` is `json` (default), `csv`, with one row per combination, or `geojson` (see [Shapes](#shapes)).
- `--filter` keeps only some codes or names, ignoring case and accents. Several values for a level, separated by commas or by repeating the option, add up; filters on different levels must all match. The level does not need to be in `--levels`.
- `--only-ine` leaves out the zip codes that come from GeoNames. They are included by default, except below a `unit` or `municipality` they do not have.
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

    # Zip codes of two provinces
    python scripts/export.py --levels zipcode --filter province=28,Barcelona

    # Map of the zip codes of a municipality (see Shapes)
    python scripts/export.py --levels zipcode --filter municipality="Boadilla del Monte" --format geojson -o boadilla.geojson

    # Population units in each zip code
    python scripts/export.py --levels municipality,zipcode,unit --info unit=name

## Shapes

The shapes are not in this repository. To export GeoJSON, generate them once (under a minute; it needs [Node.js](https://nodejs.org)):

    python scripts/build_shapes.py

They are saved in `data/shapes/`, which git ignores. Run it again to refresh them, for example once a year.

`--format geojson` then writes a single file with the shapes of the last level in `--levels`: `ccaa`, `province`, `municipality` or `zipcode` (units have none). Each feature is one combination of the levels, with their codes and `--info` as properties. With `municipality,zipcode`, a zip code shared by two municipalities appears twice, both times with its whole shape; use `zipcode` alone to get each one once.

- Boundaries of municipalities, provinces and CCAA are from Spain's mapping agency (IGN), simplified for maps of a city or larger.
- Zip code shapes are **estimates** made from official addresses by the project [Códigos postales de España](https://dieghernan.github.io/codigospostales/). Correos, which owns the official ones, does not publish them for free. About 375 zip codes have no shape: they are included with a null geometry.
- The shapes are always the current ones, even if you export an older period.

## Update

The [update-data.yml](.github/workflows/update-data.yml) workflow checks INE every Monday and commits the new data, if any. You can also start it from the Actions tab, or run the script yourself:

    python scripts/update.py [--force]

It finds the latest period published by INE. If it is new, or INE has reissued it, the script rewrites `data/` (except `spain_ccaa.csv` and `spain_provinces.csv`, which are fixed), adds the changes to `data/changelog/` and updates `datapackage.json`. Otherwise it changes nothing. It never commits.

`--force` updates even if there is nothing new. On failure it exits with a non-zero code and leaves the files as they were. If the machine is cut off in the middle of an update, run `git checkout -- data datapackage.json` and try again.

## Changelog

[data/changelog/](data/changelog/) has one CSV per year, from 2012 (which starts with the changes of July), with one row per change in INE's data. The zip codes from GeoNames are not tracked. New periods are added at the end of their year's file.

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

This writes the same files as `data/`, as they were in that period, to a new folder, with INE's data only. Any period from `2012-01` works (month `01` or `07`). To export from it, add `--data`:

    python scripts/export.py --data data-2015-07 --levels municipality,zipcode

## Matching other INE datasets

`unit_code` has 7 digits, while other INE datasets, such as [population by population unit](https://www.ine.es/nomen2/index.do), use 6. The extra one is a check digit. The structure is `CCSSDNN`: `CC` collective entity, `SS` singular entity, `D` check digit and `NN` nucleus (99 is scattered housing). Remove the fifth digit to get the 6-digit code.

## Tests

    python -m unittest discover -s scripts

## License and credits

Free to use, also commercially:

- **Code:** [MIT](LICENSE).
- **Data:** [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), under [INE's terms](https://www.ine.es/dyngs/AYU/index.htm?cid=125). If you reuse it, credit INE: "Elaboración propia con datos extraídos del sitio web del INE: www.ine.es". The zip codes marked `geonames` are from [GeoNames](https://www.geonames.org), also CC BY 4.0: credit it too if you use them. If you share the shapes, credit their sources too: they are derived from IGN data ("Obra derivada de Líneas Límite Municipales CC-BY 4.0 ign.es") and from [Códigos postales de España](https://doi.org/10.5281/zenodo.23698418) by Diego Hernangómez, both CC BY 4.0. INE does not take part in or endorse this project. The date of INE's source file is under `ine_source` in [datapackage.json](datapackage.json).

By Emili Bota, based on the original dataset by Iñigo Flores and its contributors.

If this saves you some time, please [buy me a coffee](https://buymeacoffee.com/emilibota)! ☕
