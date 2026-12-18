"""Shapely STRtree O(N log N) spatial indexer for wall junctions & opening hosts (PV12, PV17)."""
from __future__ import annotations

from typing import Any, Sequence

from shapely.geometry import LineString, Point, box
from shapely.strtree import STRtree


class WallSpatialIndex:
    """Fast STRtree spatial index over wall segments for O(N log N) queries."""

    def __init__(self, walls: Sequence[dict[str, Any]]) -> None:
        self._walls = list(walls)
        self._lines: list[LineString] = []
        for w in self._walls:
            s = w.get("start") or (0.0, 0.0)
            e = w.get("end") or (0.0, 0.0)
            self._lines.append(LineString([(float(s[0]), float(s[1])), (float(e[0]), float(e[1]))]))
        self._tree = STRtree(self._lines) if self._lines else None

    def query_near_point(self, x: float, y: float, radius: float) -> list[dict[str, Any]]:
        if not self._tree:
            return []
        search_box = box(x - radius, y - radius, x + radius, y + radius)
        pt = Point(x, y)
        idxs = self._tree.query(search_box)
        hits: list[tuple[float, dict[str, Any]]] = []
        for i in idxs:
            d = float(self._lines[int(i)].distance(pt))
            if d <= radius:
                hits.append((d, self._walls[int(i)]))
        hits.sort(key=lambda pair: pair[0])
        return [w for _, w in hits]

    def find_wall_junction_pairs(self, tolerance: float = 0.05) -> list[tuple[int, int]]:
        """Find all touching/intersecting wall index pairs in O(N log N) instead of O(N^2)."""
        if not self._tree:
            return []
        pairs: set[tuple[int, int]] = set()
        for i, line in enumerate(self._lines):
            minx, miny, maxx, maxy = line.bounds
            cand_idxs = self._tree.query(box(minx - tolerance, miny - tolerance, maxx + tolerance, maxy + tolerance))
            for j_raw in cand_idxs:
                j = int(j_raw)
                if j <= i:
                    continue
                if float(line.distance(self._lines[j])) <= tolerance:
                    pairs.add((i, j))
        return sorted(pairs)
