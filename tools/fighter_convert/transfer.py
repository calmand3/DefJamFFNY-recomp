"""Skin weights for a foreign mesh, taken from the nearest point of a skinned
donor surface, then reduced to the native three-bone palette row. Pure Python.
"""
from collections import defaultdict
import math
import struct


def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def closest_point(p, a, b, c):
    """Squared distance from p to triangle abc and the barycentric weights of
    the closest point (Ericson, Real-Time Collision Detection 5.1.5)."""
    ab, ac, ap = sub(b, a), sub(c, a), sub(p, a)
    d1, d2 = dot(ab, ap), dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        bary = (1.0, 0.0, 0.0)
    else:
        bp = sub(p, b)
        d3, d4 = dot(ab, bp), dot(ac, bp)
        if d3 >= 0 and d4 <= d3:
            bary = (0.0, 1.0, 0.0)
        else:
            vc = d1 * d4 - d3 * d2
            if vc <= 0 and d1 >= 0 and d3 <= 0:
                v = d1 / (d1 - d3)
                bary = (1 - v, v, 0.0)
            else:
                cp = sub(p, c)
                d5, d6 = dot(ab, cp), dot(ac, cp)
                if d6 >= 0 and d5 <= d6:
                    bary = (0.0, 0.0, 1.0)
                else:
                    vb = d5 * d2 - d1 * d6
                    if vb <= 0 and d2 >= 0 and d6 <= 0:
                        w = d2 / (d2 - d6)
                        bary = (1 - w, 0.0, w)
                    else:
                        va = d3 * d6 - d5 * d4
                        if va <= 0 and d4 - d3 >= 0 and d5 - d6 >= 0:
                            w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
                            bary = (0.0, 1 - w, w)
                        else:
                            total = va + vb + vc
                            if total <= 0:   # degenerate triangle
                                bary = (1.0, 0.0, 0.0)
                            else:
                                bary = (va / total, vb / total, vc / total)
    q = tuple(a[i] * bary[0] + b[i] * bary[1] + c[i] * bary[2] for i in range(3))
    d = sub(p, q)
    return dot(d, d), bary


class Surface:
    """Triangles in a uniform grid, for nearest-point queries."""

    def __init__(self, triangles, cell=1.0):
        self.triangles, self.cell = triangles, cell
        self.normals = [cross(sub(b, a), sub(c, a)) for a, b, c in triangles]
        self.grid = defaultdict(list)
        for number, corners in enumerate(triangles):
            low = [int(math.floor(min(p[i] for p in corners) / cell)) for i in range(3)]
            high = [int(math.floor(max(p[i] for p in corners) / cell)) for i in range(3)]
            for x in range(low[0], high[0] + 1):
                for y in range(low[1], high[1] + 1):
                    for z in range(low[2], high[2] + 1):
                        self.grid[x, y, z].append(number)

    def nearest(self, p, facing=None, limit=64):
        """(triangle number, barycentric weights) of the closest point.

        facing: a direction; triangles whose geometric normal points away from
        it are passed over unless nothing else is found in reach."""
        home = [int(math.floor(p[i] / self.cell)) for i in range(3)]
        best, fallback, seen = None, None, set()
        for ring in range(limit):
            for x in range(home[0] - ring, home[0] + ring + 1):
                for y in range(home[1] - ring, home[1] + ring + 1):
                    for z in range(home[2] - ring, home[2] + ring + 1):
                        if max(abs(x - home[0]), abs(y - home[1]), abs(z - home[2])) != ring:
                            continue
                        for number in self.grid.get((x, y, z), ()):
                            if number in seen:
                                continue
                            seen.add(number)
                            distance, bary = closest_point(p, *self.triangles[number])
                            entry = (distance, number, bary)
                            if facing is not None and dot(self.normals[number], facing) < 0:
                                if fallback is None or entry < fallback:
                                    fallback = entry
                            elif best is None or entry < best:
                                best = entry
            reach = (ring * self.cell) ** 2
            if best is not None and best[0] <= reach:
                break
            if best is None and fallback is not None and fallback[0] * 9 <= reach:
                break   # nothing faces the right way within three times the distance
        chosen = best if best is not None else fallback
        if chosen is None:
            raise ValueError('No donor surface within reach of a vertex')
        return chosen[1], chosen[2]


def row_weights(row):
    """A native 16-byte palette row as {bone: weight}."""
    w0, w1, w2, packed = struct.unpack('<4f', row)
    packed = int(packed)
    bones = (packed >> 24, packed >> 16 & 255, packed >> 8 & 255)
    out = defaultdict(float)
    for bone, weight in zip(bones, (w0, w1, w2)):
        if weight > 0:
            out[bone] += weight
    return dict(out)


def blend(corner_weights, bary):
    out = defaultdict(float)
    for weights, share in zip(corner_weights, bary):
        for bone, weight in weights.items():
            out[bone] += weight * share
    return dict(out)


def quantised_row(weights, step=0.05, keep=3):
    """The native row for {bone: weight}: at most `keep` bones, weights in
    multiples of `step` summing to one, largest first, no zero before a
    non-zero weight. step 1.0 gives one rigid bone."""
    units = round(1 / step)
    top = sorted(weights.items(), key=lambda item: (-item[1], item[0]))[:keep]
    total = sum(weight for _, weight in top)
    if total <= 0:
        raise ValueError('Vertex has no skin weight')
    exact = [(bone, weight / total * units) for bone, weight in top]
    shares = {bone: int(value) for bone, value in exact}
    for bone, value in sorted(exact, key=lambda item: (-(item[1] - int(item[1])), item[0]))[:units - sum(shares.values())]:
        shares[bone] += 1
    ordered = sorted(((share, bone) for bone, share in shares.items() if share), key=lambda item: (-item[0], item[1]))
    bones = [bone for _, bone in ordered] + [0] * (3 - len(ordered))
    values = [share / units for share, _ in ordered] + [0.0] * (3 - len(ordered))
    return struct.pack('<4f', *values, float(bones[0] << 24 | bones[1] << 16 | bones[2] << 8))


def pack_normal(normal):
    """Inverse of fighter_appearance_authoring.normal: 11/11/10 signed bits."""
    length = math.sqrt(dot(normal, normal)) or 1.0
    word = 0
    for value, bits, shift in ((normal[0], 11, 0), (normal[1], 11, 11), (normal[2], 10, 22)):
        limit = (1 << (bits - 1)) - 1
        word |= (round(value / length * limit) & ((1 << bits) - 1)) << shift
    return struct.pack('<I', word)


def unpack_normal(data):
    word, = struct.unpack('<I', data)
    result = []
    for value, bits in ((word, 11), (word >> 11, 11), (word >> 22, 10)):
        sign = 1 << (bits - 1)
        result.append(((value & (sign - 1)) - (value & sign)) / (sign - 1))
    return tuple(result)
