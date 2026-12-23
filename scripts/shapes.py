"""Read the shapes made by build_shapes.py (gzipped TopoJSON) as GeoJSON geometries."""
import gzip
import json
from pathlib import Path

SHAPES = Path(__file__).resolve().parent.parent / "data" / "shapes"
FILES = {  # level: file
    "ccaa": "boundaries.topojson.gz",
    "province": "boundaries.topojson.gz",
    "municipality": "boundaries.topojson.gz",
    "zipcode": "zipcodes.topojson.gz",
}


def read_shapes(level, codes, folder=SHAPES):
    """{code: GeoJSON geometry} of the codes that have a shape."""
    with gzip.open(folder / FILES[level], "rt", encoding="utf-8") as f:
        topology = json.load(f)
    scale_x, scale_y = topology["transform"]["scale"]
    move_x, move_y = topology["transform"]["translate"]

    def arc(index):
        """Points of an arc, stored as steps from the previous point. ~index means reversed."""
        points, x, y = [], 0, 0
        for dx, dy in topology["arcs"][index if index >= 0 else ~index]:
            x, y = x + dx, y + dy
            points.append([round(x * scale_x + move_x, 6), round(y * scale_y + move_y, 6)])
        return points if index >= 0 else points[::-1]

    def ring(indexes, outer):
        points = []
        for index in indexes:
            points += arc(index)[1 if points else 0:]  # each arc starts where the previous one ends
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:]))
        return points if (area > 0) == outer else points[::-1]  # GeoJSON: outer rings go counterclockwise

    def polygon(rings):
        return [ring(indexes, i == 0) for i, indexes in enumerate(rings)]

    shapes = {}
    for g in topology["objects"][level]["geometries"]:
        code = g["properties"][level]
        if code in codes:
            multi = g["type"] == "MultiPolygon"
            coordinates = [polygon(p) for p in g["arcs"]] if multi else polygon(g["arcs"])
            shapes[code] = {"type": g["type"], "coordinates": coordinates}
    return shapes
