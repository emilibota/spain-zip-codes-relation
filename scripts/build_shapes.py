#!/usr/bin/env python3
"""Generate the shapes that export.py --format geojson needs, from IGN and "Códigos postales de España".

They are not part of the repository. Requires Node.js, for mapshaper.
"""
import json
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from shapes import SHAPES

MAPSHAPER = "mapshaper@0.8.26"
IGN_URL = ("https://api-features.ign.es/collections/administrativeunit/items"
           "?f=json&nationallevelname=Municipio&limit={limit}&offset={offset}")
ZIPCODES_URL = "https://zenodo.org/records/23698419/files/codigos_postales_simplificado.gpkg?download=1"
PAGE = 200


def get(url):
    with urllib.request.urlopen(url, timeout=300) as response:
        return response.read()


def ign_page(offset):
    """Municipalities with only what we need: nationalcode is 34, CCAA, province and municipality code."""
    page = json.loads(get(IGN_URL.format(limit=PAGE, offset=offset)))
    features = []
    for f in page["features"]:
        code = f["properties"]["nationalcode"]
        properties = {"ccaa": code[2:4], "province": code[4:6], "municipality": code[6:]}
        features.append({"type": "Feature", "properties": properties, "geometry": f["geometry"]})
    return page["numberMatched"], features


def mapshaper(*args):
    subprocess.run(["npx", "--yes", MAPSHAPER, *map(str, args)], check=True)


def main():
    if not shutil.which("npx"):
        sys.exit("Error: Node.js is needed (https://nodejs.org)")
    SHAPES.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, ThreadPoolExecutor(4) as pool:
        zipcodes = pool.submit(get, ZIPCODES_URL)
        total, features = ign_page(0)
        for _, more in pool.map(ign_page, range(PAGE, total, PAGE)):
            features += more
        if len(features) != total:
            raise ValueError(f"IGN returned {len(features)} of {total} municipalities")
        municipalities, zipcodes_path = Path(tmp, "municipality.json"), Path(tmp, "zipcode.gpkg")
        municipalities.write_text(json.dumps({"type": "FeatureCollection", "features": features}))
        zipcodes_path.write_bytes(zipcodes.result())

        output = ["quantization=1000000", "format=topojson", "fix-geometry", "gzip", "force"]
        # codes from 53000 are land shared by several municipalities: part of a province, but not municipalities
        mapshaper(municipalities, "-simplify", "interval=60", "keep-shapes", "-clean",
                  "-dissolve", "province", "copy-fields=ccaa", "+", "name=province",
                  "-dissolve", "ccaa", "+", "name=ccaa", "target=municipality",
                  "-filter", "municipality < '53'", "target=municipality",
                  "-o", SHAPES / "boundaries.topojson.gz", "target=*", *output)
        mapshaper(zipcodes_path, "layers=codigos_postales", "-proj", "wgs84", "-clean", "-rename-fields", "zipcode=COD_POSTAL",
                  "-filter-fields", "zipcode", "-rename-layers", "zipcode",
                  "-o", SHAPES / "zipcodes.topojson.gz", *output)


if __name__ == "__main__":
    main()
