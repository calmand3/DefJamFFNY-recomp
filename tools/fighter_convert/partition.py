"""Cut a triangle set into a fixed number of meshes of at most 40 weight rows,
and turn each into one triangle strip. Pure functions; no game data.
"""
from collections import defaultdict


class PartitionError(ValueError):
    pass


def bucket(triangle_rows, count, capacity=40):
    """Partition triangles into exactly `count` non-empty buckets.

    triangle_rows: for each triangle, the set of palette rows its corners use.
    Each bucket's union of rows has at most `capacity` members. Returns a list
    of lists of triangle numbers. Greedy: a bucket takes every triangle its
    rows already cover, then the triangle that adds the fewest rows.
    """
    total = len(triangle_rows)
    if count < 1 or total < count:
        raise PartitionError('Need at least one triangle per mesh (%d triangles, %d meshes)' % (total, count))
    if any(len(rows) > capacity for rows in triangle_rows):
        raise PartitionError('A triangle alone exceeds the row capacity')
    users = defaultdict(list)
    for number, rows in enumerate(triangle_rows):
        for row in rows:
            users[row].append(number)
    remaining, buckets = set(range(total)), []
    while remaining:
        held, members = set(), []
        missing = {number: len(triangle_rows[number]) for number in remaining}
        while True:
            free = [number for number in remaining if missing[number] == 0]
            for number in free:
                members.append(number)
                remaining.discard(number)
                del missing[number]
            room = capacity - len(held)
            best = min((number for number in remaining if missing[number] <= room),
                       key=lambda number: (missing[number], number), default=None)
            if best is None:
                break
            for row in triangle_rows[best] - held:
                held.add(row)
                for number in users[row]:
                    if number in missing:
                        missing[number] -= 1
        buckets.append(sorted(members))
    if len(buckets) > count:
        raise PartitionError('Needs %d meshes of %d rows; the donor has %d' % (len(buckets), capacity, count))
    while len(buckets) < count:
        largest = max(range(len(buckets)), key=lambda i: len(buckets[i]))
        members = buckets[largest]
        if len(members) < 2:
            raise PartitionError('Too few triangles to fill every mesh')
        buckets[largest:largest + 1] = [members[:len(members) // 2], members[len(members) // 2:]]
    return buckets


def stripify(triangles):
    """One strip (list of indices) drawing exactly these oriented triangles.

    Orientation convention: strip triangle k is (s[k], s[k+1], s[k+2]) for even
    k and (s[k+1], s[k], s[k+2]) for odd k. Sub-strips are joined with
    degenerate triangles, keeping that parity.
    """
    if not triangles:
        raise PartitionError('Empty mesh')
    edges = defaultdict(list)   # directed edge -> triangles that contain it
    for number, (a, b, c) in enumerate(triangles):
        if len({a, b, c}) != 3:
            raise PartitionError('Degenerate input triangle')
        for edge, third in (((a, b), c), ((b, c), a), ((c, a), b)):
            edges[edge].append((number, third))
    unused = set(range(len(triangles)))

    def run(first, rotation, commit):
        a, b, c = (triangles[first][rotation:] + triangles[first][:rotation])
        strip, taken = [a, b, c], {first}
        while True:
            position = len(strip) - 2            # the next triangle's k
            p, q = strip[-2], strip[-1]
            edge = (p, q) if position % 2 == 0 else (q, p)
            follower = next(((number, third) for number, third in edges.get(edge, ())
                             if number in unused and number not in taken), None)
            if follower is None:
                break
            taken.add(follower[0])
            strip.append(follower[1])
        if commit:
            unused.difference_update(taken)
        return strip

    result = []
    for first in range(len(triangles)):
        if first not in unused:
            continue
        rotation = max(range(3), key=lambda r: len(run(first, r, False)))
        part = run(first, rotation, True)
        if result:
            result += [result[-1], part[0]]
            if len(result) % 2:                  # keep the part's first triangle on an even k
                result.append(part[0])
        result += part
    return result
