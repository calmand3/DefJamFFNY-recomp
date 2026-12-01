"""Fork Track A: the converter's partition and strip steps (no game data)."""
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools/fighter_convert'))
from partition import PartitionError, bucket, stripify  # noqa: E402


def decode(strip):
    out = []
    for k in range(len(strip) - 2):
        a, b, c = strip[k:k + 3]
        if len({a, b, c}) == 3:
            out.append((a, b, c) if k % 2 == 0 else (b, a, c))
    return out


def canonical(triangles):
    return sorted(min((a, b, c), (b, c, a), (c, a, b)) for a, b, c in triangles)


def grid(width, height):
    triangles = []
    for y in range(height):
        for x in range(width):
            a, b, c, d = y * (width + 1) + x, y * (width + 1) + x + 1, (y + 1) * (width + 1) + x, (y + 1) * (width + 1) + x + 1
            triangles += [(a, b, c), (b, d, c)]
    return triangles


def test_strip_draws_the_same_oriented_triangles():
    triangles = grid(7, 5)
    random.Random(3).shuffle(triangles)
    strip = stripify(triangles)
    assert canonical(decode(strip)) == canonical(triangles)
    assert len(strip) < 3 * len(triangles)


def test_strip_keeps_orientation_of_isolated_triangles():
    triangles = [(0, 1, 2), (5, 4, 3), (6, 7, 8), (11, 10, 9)]
    assert canonical(decode(stripify(triangles))) == canonical(triangles)


def test_bucket_respects_capacity_and_count():
    rng = random.Random(1)
    rows = [{rng.randrange(i // 4, i // 4 + 6) for _ in range(3)} for i in range(400)]
    parts = bucket(rows, 30, capacity=10)
    assert len(parts) == 30 and all(parts)
    assert sorted(n for part in parts for n in part) == list(range(400))
    assert all(len(set().union(*(rows[n] for n in part))) <= 10 for part in parts)


def test_bucket_fills_spare_meshes_by_splitting():
    parts = bucket([{0}] * 9, 4)
    assert len(parts) == 4 and all(parts)


def test_bucket_reports_when_the_donor_is_too_small():
    with pytest.raises(PartitionError):
        bucket([{i, i + 1000, i + 2000} for i in range(50)], 2, capacity=6)
