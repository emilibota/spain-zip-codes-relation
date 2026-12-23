"""Zip codes that INE does not have, from GeoNames, matched to INE municipalities."""
import re
import unicodedata
import zipfile
from collections import defaultdict

URL = "https://download.geonames.org/export/zip/ES.zip"
MIN_ZIPCODES = 10000  # GeoNames has about 11,150 for Spain; fewer means a truncated or changed file

# Checked by hand in cartociudad.es, where matching by name gets them wrong
CORRECTIONS = {"28668": "28022"}  # Monteprincipe: Boadilla del Monte, not the unit of that name in Alcorcón

ARTICLES = "el|la|los|las|l'|els|les|o|a|os|as|es|sa|ses|n'|lo"


def normalize(name):
    """'Coruña, A', 'Coruña (A)' and 'A CORUÑA' all become 'a coruna'."""
    name = "".join(c for c in unicodedata.normalize("NFD", name.lower()) if not unicodedata.combining(c))
    if m := re.fullmatch(rf"(.*?)(?:, | \()({ARTICLES})\)?", name):
        name = f"{m[2]} {m[1]}"
    return " ".join(re.findall(r"[a-z0-9]+", name))


def only(values):
    """The single value of a set, or None if there are none or several."""
    return next(iter(values)) if len(values) == 1 else None


def extra_zipcodes(path, units, names):
    """Sorted (zipcode, municipality) pairs for the zip codes missing in units; municipality is "" if unknown.

    Tried in order of how often each one agrees with INE on the zip codes both have: the municipality code in
    GeoNames (97%), the municipality's name (98%), a population unit's name (99%, but fewer places have one), and
    the municipality of other places at the same coordinates (77%).
    """
    with zipfile.ZipFile(path) as z:
        rows = [line.split("\t") for line in z.read("ES.txt").decode("utf-8").splitlines()]
    # zip code, place name, municipality code, coordinates
    places = [(r[1], r[2], r[8], (r[9], r[10])) for r in rows]
    if len({p[0] for p in places}) < MIN_ZIPCODES or not all(re.fullmatch(r"\d{5}", p[0]) for p in places):
        raise ValueError("the GeoNames file is incomplete or has changed format")

    # names are only compared within a province: {(province, name): municipalities}
    by_municipality, by_unit, by_point = defaultdict(set), defaultdict(set), defaultdict(set)
    for mun, name in names.items():
        for n in (name, *name.split("/")):
            by_municipality[mun[:2], normalize(n)].add(mun)
    for mun, name in {(mun, name) for (_, mun, _), pair in units.items() for name in pair}:
        if name != "*Diseminado*":
            for n in (name, *name.split("/")):
                by_unit[mun[:2], normalize(n)].add(mun)
    for zipcode, _, mun, point in places:
        if mun in names and mun[:2] == zipcode[:2]:
            by_point[zipcode[:2], point].add(mun)

    def match(zipcode, place, mun, point):
        if zipcode in CORRECTIONS:
            return CORRECTIONS[zipcode]
        if mun in names:
            return mun
        province = zipcode[:2]
        candidates = [place]
        if m := re.fullmatch(r"(.*?) ?\((.*)\)", place):  # "Noalla (San Cibrao Das Viñas)"
            candidates += [m[2], m[1]]
        for name in candidates:
            if found := only(by_municipality.get((province, normalize(name)), ())):
                return found
        return only(by_unit.get((province, normalize(place)), ())) or only(by_point.get((province, point), ()))

    known = {zipcode for zipcode, _, _ in units}
    matches = defaultdict(set)
    for zipcode, *place in places:
        if zipcode not in known:
            matches[zipcode].add(match(zipcode, *place) or "")
    return sorted((zipcode, mun) for zipcode, muns in matches.items() for mun in (muns - {""} or {""}))
