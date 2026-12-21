"""Shared raster helpers for the round builder (plans.json -> walkable grids)."""
import math, json
import numpy as np, cv2
from scipy import ndimage as ndi
from skimage.graph import MCP_Geometric

CELL = 0.2
SOLID = {"IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcWindow", "IfcCurtainWall", "IfcPlate", "IfcMember", "IfcRailing"}
SHELL = {"IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcWindow", "IfcCurtainWall", "IfcPlate", "IfcDoor"}


class Floor:
    def __init__(self, els, bounds):
        x0, y0, x1, y1 = bounds
        self.x0, self.y0 = x0, y0
        self.nx, self.ny = int((x1 - x0) / CELL) + 2, int((y1 - y0) / CELL) + 2
        self.solid = self._raster(els, SOLID)
        self.shell = self._raster(els, SHELL)
        self.doors = self._raster(els, {"IfcDoor"})
        # distance (m) to the nearest solid
        self.dist = ndi.distance_transform_edt(~self.solid) * CELL
        # outside = flood fill of non-shell cells from the border
        passable = ~ndi.binary_closing(self.shell, iterations=1)
        lab, n = ndi.label(passable)
        border = set(np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))) - {0}
        self.outside = np.isin(lab, list(border))
        self.inside = ~self.outside & ~self.solid

    def _raster(self, els, types):
        img = np.zeros((self.ny, self.nx), np.uint8)
        for e in els:
            if e["type"] not in types:
                continue
            for poly in e["polys"]:
                for k, ring in enumerate(poly):
                    pts = np.array([[(x - self.x0) / CELL, (y - self.y0) / CELL] for x, y in ring])
                    pts = np.round(pts * 8).astype(np.int32)           # 3 bit sub-pixel
                    cv2.fillPoly(img, [pts.reshape(-1, 1, 2)], 255 if k == 0 else 0, shift=3)
        return img > 0

    def ij(self, x, y):
        return (int(round((y - self.y0) / CELL)), int(round((x - self.x0) / CELL)))

    def xy(self, j, i):
        return (self.x0 + i * CELL, self.y0 + j * CELL)

    def inb(self, j, i):
        return 0 <= j < self.ny and 0 <= i < self.nx

    def snap(self, x, y, mask, radius=6.0, min_clear=0.0):
        j, i = self.ij(x, y)
        r = int(radius / CELL)
        j0, j1, i0, i1 = max(j - r, 0), min(j + r + 1, self.ny), max(i - r, 0), min(i + r + 1, self.nx)
        sub = mask[j0:j1, i0:i1] & (self.dist[j0:j1, i0:i1] >= min_clear)
        js, is_ = np.nonzero(sub)
        if not len(js):
            return None
        d = (js + j0 - j) ** 2 + (is_ + i0 - i) ** 2
        k = int(np.argmin(d))
        return (int(js[k] + j0), int(is_[k] + i0))

    def cost(self, region, want=0.9, hard=0.32, w=14.0):
        """cost field: wall-hugging is expensive, the middle of a corridor / open space is cheap"""
        d = self.dist
        c = 1.0 + w * np.clip((want - d) / want, 0, 1) ** 2
        c = np.where(region & (d >= hard), c, np.inf)
        return c

    def route(self, a, b, cost):
        """a, b = (j, i).  returns list of (j, i) or None"""
        m = MCP_Geometric(cost, fully_connected=True)
        costs, _ = m.find_costs([a], [b])
        if not np.isfinite(costs[b]):
            return None
        return [tuple(p) for p in m.traceback(b)]

    def costs_from(self, a, cost):
        m = MCP_Geometric(cost, fully_connected=True)
        costs, _ = m.find_costs([a])
        return costs, m


def smooth(path_xy, iters=2):
    """Chaikin corner cutting, endpoints kept"""
    p = np.array(path_xy, float)
    for _ in range(iters):
        if len(p) < 3:
            break
        q = [p[0]]
        for k in range(len(p) - 1):
            q.append(0.75 * p[k] + 0.25 * p[k + 1]); q.append(0.25 * p[k] + 0.75 * p[k + 1])
        q.append(p[-1]); p = np.array(q)
    return p


def simplify(p, tol=0.12):
    pts = np.array(p, np.float32).reshape(-1, 1, 2)
    return cv2.approxPolyDP(pts, tol, False).reshape(-1, 2).astype(float)


def clean(path_ij, fl, clear=0.28):
    """grid path -> world polyline: smoothed and checked against the solid mask (falls back to raw cells)"""
    raw = [fl.xy(j, i) for j, i in path_ij]
    sm = smooth(simplify(raw, 0.08), 2)
    ok = True
    for x, y in sm[:: 2]:
        j, i = fl.ij(x, y)
        if not fl.inb(j, i) or fl.dist[j, i] < clear:
            ok = False; break
    return [list(map(float, q)) for q in (sm if ok else simplify(raw, 0.05))]
