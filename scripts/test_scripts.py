import contextlib
import datetime
import gzip
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import export
import geonames
import rebuild
import shapes
import update


UNITS = {
    ("29602", "29069", "0001701"): ("N", "E"),
    ("29601", "29069", "0001701"): ("N", "E"),
    ("29601", "29069", "0001702"): ("N2", "E"),
    ("29601", "29076", "0001701"): ("N", "E"),
    ("01001", "01059", "0001701"): ("N", "E"),
}
NAMES = {"29069": "Marbella", "29076": "Ojén", "01059": "Vitoria-Gasteiz"}


def geonames_zip(path, places):
    """places: (zipcode, name, municipality code, latitude)"""
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("ES.txt", "\n".join("\t".join(["ES", c, n, "", "", "", "", "", m, lat, "0", "4"]) for c, n, m, lat in places))


def write_data(data, tables, extra=()):
    data.mkdir()
    for file in ("spain_ccaa.csv", "spain_provinces.csv"):
        shutil.copy(export.DATA / file, data)
    ccaa = {code: r["ccaa_code"] for (code,), r in export.read_info(data, "province").items()}
    for name, content in update.make_files(tables, ccaa, extra).items():
        (data / name).write_bytes(content)


class Export(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name, "data")
        write_data(self.data, update.make_tables(UNITS, NAMES))

    def render(self, levels, info, fmt):
        tables = {level: export.read_info(self.data, level) for level in info}
        return export.render(export.read_csv(self.data / export.STRUCTURE), tables, levels.split(","), info, fmt)

    def json(self, levels, **info):
        return json.loads(self.render(levels, info, "json"))

    def test_municipality_zipcodes_file(self):
        self.assertEqual(json.loads((self.data / "spain_municipality_zipcodes.json").read_text()),
                         {"01059": ["01001"], "29069": ["29601", "29602"], "29076": ["29601"]})

    def test_files_read_back_the_same(self):
        self.assertEqual(update.read_tables(self.data), update.make_tables(UNITS, NAMES))

    def test_unit_info_is_per_municipality(self):
        self.assertEqual(self.json("municipality,unit", unit=["name", "entity"])[1]["children"],
                         [{"code": "0001701", "name": "N", "entity": "E"}, {"code": "0001702", "name": "N2", "entity": "E"}])

    def test_leaf_without_info_is_plain_list(self):
        self.assertEqual(self.json("province,zipcode"), [
            {"code": "01", "children": ["01001"]}, {"code": "29", "children": ["29601", "29602"]}])

    def test_info_at_every_level(self):
        self.assertEqual(self.json("ccaa,municipality", ccaa=["name", "iso"], municipality=["name"])[0], {
            "code": "01", "name": "Andalucía", "iso": "ES-AN",
            "children": [{"code": "29069", "name": "Marbella"}, {"code": "29076", "name": "Ojén"}]})

    def test_shared_postcode_appears_under_each_municipality(self):
        self.assertEqual(self.json("zipcode,municipality")[1], {"code": "29601", "children": ["29069", "29076"]})

    def test_csv(self):
        self.assertEqual(self.render("municipality,zipcode", {"municipality": ["name"]}, "csv"),
                         "municipality,municipality_name,zipcode\n01059,Vitoria-Gasteiz,01001\n"
                         "29069,Marbella,29601\n29069,Marbella,29602\n29076,Ojén,29601\n")

    def test_geonames_rows(self):
        shutil.rmtree(self.data)
        tables = update.make_tables(UNITS, NAMES)
        write_data(self.data, tables, [("29699", "29069"), ("29999", "")])
        self.assertEqual(update.read_tables(self.data), tables)  # not part of INE's data
        self.assertEqual(json.loads((self.data / "spain_municipality_zipcodes.json").read_text())["29069"],
                         ["29601", "29602", "29699"])
        self.assertEqual(self.json("province,zipcode")[1]["children"], ["29601", "29602", "29699", "29999"])
        self.assertEqual(self.json("municipality,zipcode")[1], {"code": "29069", "children": ["29601", "29602", "29699"]})
        self.assertEqual(self.json("zipcode,municipality")[-1], {"code": "29999", "children": []})
        self.assertEqual(self.render("zipcode,municipality", {"municipality": ["name"]}, "csv").splitlines()[-2:],
                         ["29699,29069,Marbella", "29999,,"])
        for flags, expected in (([], ["01001", "29601", "29602", "29699", "29999"]),
                                (["--only-ine"], ["01001", "29601", "29602"])):
            output = self.data / "out.json"
            export.main(["--levels", "zipcode", "--data", str(self.data), "-o", str(output), *flags])
            self.assertEqual(json.loads(output.read_text()), expected)

    def filtered(self, **filters):
        rows = export.filter_rows(export.read_csv(self.data / export.STRUCTURE), self.data, filters)
        return sorted({r["zipcode"] + " " + r["municipality_code"] for r in rows})

    def test_filters(self):
        ojen, marbella, vitoria = ["29601 29076"], ["29601 29069", "29602 29069"], ["01001 01059"]
        for filters, expected in (
            ({"province": ["01"]}, vitoria), ({"province": ["Araba"]}, vitoria), ({"ccaa": ["pais vasco"]}, vitoria),
            ({"municipality": ["OJEN"]}, ojen), ({"municipality": ["29076,Vitoria-Gasteiz"]}, vitoria + ojen),
            ({"municipality": ["29076", "01059"]}, vitoria + ojen), ({"unit": ["N2"]}, ["29601 29069"]),
            ({"zipcode": ["29601"], "municipality": ["29069"]}, ["29601 29069"]),
            ({"ccaa": ["Andalucía"], "municipality": ["Marbella"]}, marbella),
        ):
            with self.subTest(filters):
                self.assertEqual(self.filtered(**filters), expected)
        for filters in ({"province": ["Nowhere"]}, {"zipcode": ["99999"]}, {"province": ["01"], "municipality": ["29069"]}):
            with self.subTest(filters), self.assertRaisesRegex(ValueError, "nothing matches"):
                self.filtered(**filters)

    def test_filter_name_with_comma(self):
        self.assertEqual(export.matching_keys(export.DATA, "province", "Coruña, A"), {("15",)})
        with self.assertRaisesRegex(ValueError, "all the filters together"):
            self.filtered(province=["Coruña, A"])

    def test_geojson(self):
        geometry = {"type": "Point", "coordinates": [0, 0]}
        with mock.patch.object(shapes, "read_shapes", return_value={"29069": geometry}), \
             contextlib.redirect_stderr(io.StringIO()) as err:
            result = json.loads(self.render("province,municipality", {"municipality": ["name"]}, "geojson"))
        self.assertEqual(result["type"], "FeatureCollection")
        self.assertEqual(result["features"][1], {"type": "Feature", "geometry": geometry, "properties": {
            "province": "29", "municipality": "29069", "municipality_name": "Marbella"}})
        self.assertIsNone(result["features"][0]["geometry"])
        self.assertIn("2 of level municipality have no shape", err.getvalue())

    def test_geojson_without_shapes(self):
        with mock.patch.object(shapes, "SHAPES", self.data / "none"), self.assertRaises(SystemExit) as e:
            export.main(["--levels", "zipcode", "--data", str(self.data), "--format", "geojson"])
        self.assertIn("build_shapes.py", e.exception.code)

    def test_bad_arguments(self):
        for argv in ("--levels nope", "--levels ccaa,ccaa", "--levels unit", "--levels unit,municipality",
                     "--levels ccaa --info province=name", "--levels ccaa --info ccaa=nope", "--levels ccaa --info ccaa",
                     "--levels zipcode --info zipcode=name", "--levels zipcode --filter nope=1", "--levels zipcode --filter zipcode",
                     "--levels municipality,unit --format geojson"):
            with self.subTest(argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as e:
                export.parse_args(argv.split())
            self.assertEqual(e.exception.code, 2)


class Shapes(unittest.TestCase):
    def test_read_shapes(self):
        # two unit squares side by side, sharing arc 0; the first has a hole
        topology = {
            "transform": {"scale": [0.1, 0.1], "translate": [1, 2]},
            "arcs": [[[10, 0], [0, 10]], [[10, 10], [-10, 0], [0, -10], [10, 0]], [[10, 10], [10, 0], [0, -10], [-10, 0]],
                     [[2, 2], [2, 0], [0, 2], [-2, -2]]],
            "objects": {"zipcode": {"geometries": [
                {"type": "Polygon", "arcs": [[0, 1], [3]], "properties": {"zipcode": "00001"}},
                {"type": "MultiPolygon", "arcs": [[[2, 0]]], "properties": {"zipcode": "00002"}},
                {"type": "Polygon", "arcs": [[0, 1]], "properties": {"zipcode": "00003"}}]}},
        }
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, shapes.FILES["zipcode"]).write_bytes(gzip.compress(json.dumps(topology).encode()))
            result = shapes.read_shapes("zipcode", {"00001", "00002", "00009"}, Path(tmp))
        self.assertEqual(result, {
            "00001": {"type": "Polygon", "coordinates": [
                [[2, 2], [2, 3], [1, 3], [1, 2], [2, 2]], [[1.2, 2.2], [1.4, 2.4], [1.4, 2.2], [1.2, 2.2]]]},
            "00002": {"type": "MultiPolygon", "coordinates": [[[[2, 3], [2, 2], [3, 2], [3, 3], [2, 3]]]]}})


class GeoNames(unittest.TestCase):
    def match(self, *places, **limits):
        units = {**UNITS, ("29700", "29076", "0002201"): ("Mairena (La)", "Ojen"), ("28001", "28022", "0001701"): ("N", "E")}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(geonames, "MIN_ZIPCODES", limits.get("least", 1)):
            path = Path(tmp, "ES.zip")
            geonames_zip(path, places)
            return geonames.extra_zipcodes(path, units, {**NAMES, "28022": "Boadilla del Monte", "15030": "Coruña, A"})

    def test_match_order(self):
        for place, expected in {
            ("29801", "Marbella", "29076", "1"): "29076",      # municipality code
            ("29802", "MARBELLA", "", "1"): "29069",           # name
            ("15801", "A Coruña", "", "1"): "15030",           # name with its article moved
            ("29803", "Nowhere (Ojen)", "", "1"): "29076",     # name in brackets
            ("29804", "La Mairena", "", "1"): "29076",         # unit
            ("29805", "Nowhere", "", "36.5"): "29069",         # same point as a known place
            ("29806", "Nowhere", "99999", "1"): "",
            ("08801", "Marbella", "", "36.5"): "",             # another province
            ("28668", "Monteprincipe", "", "1"): "28022",      # correction
        }.items():
            with self.subTest(place):
                self.assertEqual(self.match(("29601", "Marbella", "29069", "36.5"), place), [(place[0], expected)])

    def test_known_zipcodes_are_not_extra_and_unmatched_places_do_not_hide_matches(self):
        self.assertEqual(self.match(("29601", "Marbella", "", "1"), ("29801", "Nowhere", "", "2"),
                                    ("29801", "Ojén", "", "2")), [("29801", "29076")])

    def test_truncated_file_is_rejected(self):
        with self.assertRaises(ValueError):
            self.match(("29801", "Marbella", "", "1"), least=2)


class Update(unittest.TestCase):
    def test_title_case(self):
        for source, expected in {
            "ALEGRIA-DULANTZI": "Alegria-Dulantzi", "POBLA DE MASSALUCA (LA)": "Pobla de Massaluca (La)",
            "CALDEVIL.LA D'ACIU": "Caldevil.la D'Aciu", "H.UENTES": "H.uentes", "C.SANTIAGO": "C.Santiago",
            "FELIPE II": "Felipe II", "*DISEMINADO*": "*Diseminado*",
        }.items():
            self.assertEqual(update.title_case(source), expected)

    def test_read_zip(self):
        line = bytearray(b" " * 273 + b"\r\n")
        line[0:5], line[13:20], line[42:47] = b"29076", b"0001702", b"29610"
        line[110:114], line[135:147] = "OJÉN".encode("cp1252"), b"MAIRENA (LA)"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "x.zip")
            with zipfile.ZipFile(path, "w") as z:
                z.writestr("dir/TRAM.D251231", bytes(line) * 2)
                z.writestr("dir/VIAS.D251231", b"")
            self.assertEqual(update.read_zip(path), {("29610", "29076", "0001702"): ("Mairena (La)", "Ojén")})

    def run_update(self, root, units, names, modified="v1", period="2026-07"):
        """Run a whole update against fake INE files."""
        def download(url, path):
            if url == geonames.URL:
                return geonames_zip(path, [("29699", "Marbella", "29069", "1")])
            with zipfile.ZipFile(path, "w") as z:
                if url.endswith(".zip"):
                    z.writestr("TRAM.D260630", "".join(
                        f"{mun:13}{unit:29}{zipcode:68}{entity:25}{name:25}\r\n"
                        for (zipcode, mun, unit), (name, entity) in units.items()).encode("cp1252"))
                    return
                rows = [["Title"], ["CODAUTO", "CPRO", "CMUN", "DC", "NOMBRE "]]
                rows += [["01", mun[:2], mun[2:], "0", name] for mun, name in names.items()]
                ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
                cells = [v for r in rows for v in r]
                index = iter(range(len(cells)))
                z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(f"<si><t>{v}</t></si>" for v in cells) + "</sst>")
                z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>" + "".join(
                    "<row>" + "".join(f'<c t="s"><v>{next(index)}</v></c>' for _ in r) + "</row>" for r in rows)
                    + "</sheetData></worksheet>")

        out = io.StringIO()
        with mock.patch.object(update, "last_modified", return_value=modified), \
             mock.patch.object(update, "recent_periods", return_value=[period]), \
             mock.patch.object(update, "download", download), mock.patch.object(update, "MIN_MUNICIPALITIES", 1), \
             mock.patch.object(geonames, "MIN_ZIPCODES", 1), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            update.update(root)
        return out.getvalue()

    def make_root(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        write_data(root / "data", update.make_tables(UNITS, NAMES))
        (root / "datapackage.json").write_text('{"version": "1.0.0"}')
        return root

    def snapshot(self, root):
        return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def test_successful_updates(self):
        root = self.make_root()
        new = {**UNITS, ("29610", "29076", "0001702"): ("Mairena", "Ojen")}
        self.run_update(root, new, NAMES)
        self.assertEqual(update.read_tables(root / "data"), update.make_tables(new, NAMES))
        self.assertIn("29699", (root / "data" / "spain_municipality_zipcodes.json").read_text())
        log = export.read_csv(root / "data" / "changelog" / "2026.csv")
        self.assertEqual([(r["action"], r["record"], r["zipcode"], r["name"]) for r in log], [
            ("create", "unit", "", "Mairena"), ("create", "zipcode_municipality", "29610", ""),
            ("create", "zipcode_unit", "29610", "")])

        before = self.snapshot(root)
        self.assertIn("Already up to date", self.run_update(root, UNITS, NAMES))
        self.assertEqual(self.snapshot(root), before)

        self.run_update(root, new, {**NAMES, "29076": "Ojén Nuevo"}, modified="v2")
        later = export.read_csv(root / "data" / "changelog" / "2026.csv")
        self.assertEqual(later[:3], log)
        self.assertEqual([(r["action"], r["previous_name"], r["name"]) for r in later[3:]], [("update", "Ojén", "Ojén Nuevo")])
        self.assertEqual(json.loads((root / "datapackage.json").read_text())["version"], "1.0.2")

    def test_rebuild(self):
        root = self.make_root()
        second = {**UNITS, ("29610", "29099", "0001702"): ("Mairena", "Ojen")}
        del second["01001", "01059", "0001701"]
        second_names = {**NAMES, "29099": "Nuevo", "29076": "Ojén Nuevo"}
        self.run_update(root, second, second_names, period="2026-07")
        self.run_update(root, UNITS, NAMES, period="2027-01")
        data = root / "data"
        self.assertEqual(rebuild.rebuild(data, "2026-01"), update.make_tables(UNITS, NAMES))
        self.assertEqual(rebuild.rebuild(data, "2026-07"), update.make_tables(second, second_names))
        self.assertEqual(rebuild.rebuild(data, "2027-01"), update.make_tables(UNITS, NAMES))
        (data / "changelog" / "2027.csv").unlink()
        with self.assertRaisesRegex(ValueError, "does not match"):
            rebuild.rebuild(data, "2026-01")

    def test_missing_names(self):
        root = self.make_root()
        output = self.run_update(root, UNITS, {"29069": "Marbella"})
        self.assertIn("no new name for municipalities 01059, 29076", output)
        self.assertEqual(update.read_tables(root / "data"), update.make_tables(UNITS, NAMES))
        before = self.snapshot(root)
        with mock.patch.object(update, "MAX_MISSING_NAMES", 1), self.assertRaisesRegex(ValueError, "2 municipalities"):
            self.run_update(root, UNITS, {"29069": "Marbella"}, modified="v2")
        self.assertEqual(self.snapshot(root), before)

    def test_impossible_zipcode_warns(self):
        units = {**UNITS, ("56662", "29069", "0001701"): ("N", "E")}
        self.assertIn("('56662', '29069')", self.run_update(self.make_root(), units, NAMES))

    def test_interrupted_replacement_is_undone(self):
        new = {**UNITS, ("29610", "29076", "0001702"): ("Mairena", "Ojen")}
        for fail_at in range(1, 7):
            with self.subTest(fail_at):
                root, calls, replace = self.make_root(), [], update.os.replace
                before = self.snapshot(root)

                def failing(src, dst):
                    calls.append(dst)
                    if len(calls) == fail_at:
                        raise OSError("disk")
                    replace(src, dst)

                with mock.patch.object(update.os, "replace", failing), self.assertRaises(OSError):
                    self.run_update(root, new, NAMES)
                self.assertEqual(self.snapshot(root), before)

    def test_recent_periods(self):
        self.assertEqual(list(update.recent_periods(datetime.date(2026, 3, 1))),
                         ["2026-01", "2025-07", "2025-01", "2024-07"])

    def test_changelog(self):
        old = update.make_tables({("29602", "29069", "0001701"): ("N", "E"), ("29601", "29076", "0001701"): ("N", "E")}, NAMES)
        new = update.make_tables({("29602", "29069", "0001701"): ("X", "E"), ("29602", "29069", "0001702"): ("N", "E"),
                                  ("29610", "29099", "0001701"): ("N", "E")}, NAMES)
        changes = update.changelog_rows(old, new, "2026-07", "2026-08-15")
        self.assertEqual([(c["action"], c["record"], c["municipality_code"]) for c in changes], [
            ("create", "municipality", "29099"),
            ("create", "unit", "29069"), ("create", "unit", "29099"), ("update", "unit", "29069"),
            ("create", "zipcode_municipality", "29099"),
            ("create", "zipcode_unit", "29069"), ("create", "zipcode_unit", "29099"),
            ("delete", "zipcode_unit", "29076"), ("delete", "zipcode_municipality", "29076"),
            ("delete", "unit", "29076"), ("delete", "municipality", "29076")])
        self.assertEqual((changes[3]["previous_name"], changes[3]["name"]), ("N", "X"))
        self.assertLessEqual({k for c in changes for k in c}, set(update.CHANGELOG_COLUMNS))
        self.assertEqual(update.changelog_rows(new, new, "2026-07", "2026-08-15"), [])

    def test_failed_download_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "data").mkdir()
            (root / "data" / export.STRUCTURE).write_bytes(b"old")
            (root / "datapackage.json").write_text('{"version": "1.0.0"}')
            with mock.patch.object(update, "last_modified", return_value="x"), \
                 mock.patch.object(update, "download", side_effect=OSError("down")), \
                 contextlib.redirect_stdout(io.StringIO()), self.assertRaises(OSError):
                update.update(root)
            self.assertEqual((root / "data" / export.STRUCTURE).read_bytes(), b"old")
            self.assertEqual((root / "datapackage.json").read_text(), '{"version": "1.0.0"}')
            self.assertEqual(len(list(root.rglob("*"))), 3)


if __name__ == "__main__":
    unittest.main()
