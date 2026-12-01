#!/usr/bin/env python3
"""Round trip of a retail fighter model through the converter's back half.

Decode an exported retail appearance, pool its body triangles, cut them again
into the donor's fixed meshes (at most 40 weight rows each), build new strips,
write the result into the same model and emit an ordinary fighter pack that
uses it. The output looks like the donor if every step is right; that is the
test. Proves decode, partition, strip and write before any generated mesh.

    python tools/fighter_convert/roundtrip.py DONOR_FOLDER OUT_PACK_FOLDER \
        --pack-id solo-roundtrip --fighter rt=Solo-RT --donor retail/solo

DONOR_FOLDER is the output of
`scripts/fighter-contract.py export-retail-appearance` (model.bin, textures.bin,
face.bin). The pack holds data from the owner's dump: keep it out of the repository.
"""
import argparse
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_model import decode, encode, write, Model  # noqa: E402
from partition import bucket, stripify  # noqa: E402
from fighter_assets import unpack  # noqa: E402
from pack import emit  # noqa: E402


def rebuild(model, pool='program', log=print):
    geometry, meshes = decode(model)
    pools = collections.defaultdict(list)
    for mesh in meshes.values():
        pools[(mesh.group, mesh.program) if pool == 'program' else (mesh.group,)].append(mesh)
    replacements, totals = {}, collections.Counter()
    for key, members in sorted(pools.items()):
        triangles = [tuple(mesh.vertices[i] for i in triangle) for mesh in members for triangle in mesh.triangles]
        rows_before = len({vertex[4] for mesh in members for vertex in mesh.vertices})
        parts = bucket([{vertex[4] for vertex in triangle} for triangle in triangles], len(members))
        used = []
        for mesh, part in zip(sorted(members, key=lambda m: m.index), parts):
            numbering, vertices, indexed = {}, [], []
            for number in part:
                corners = []
                for vertex in triangles[number]:
                    if vertex not in numbering:
                        numbering[vertex] = len(vertices)
                        vertices.append(vertex)
                    corners.append(numbering[vertex])
                indexed.append(tuple(corners))
            encoded = encode(vertices, stripify(indexed))
            replacements[mesh.index] = encoded
            used.append(len(encoded.palette) // 16)
            totals['vertices'] += len(vertices); totals['indices'] += len(encoded.strip); totals['triangles'] += len(part)
        totals['vertices_before'] += sum(len(mesh.vertices) for mesh in members)
        log('%-58s meshes %2d  triangles %4d  distinct rows %3d  rows per mesh %s'
            % (' / '.join(part[:40] for part in key), len(members), len(triangles), rows_before, used))
    result = write(model, replacements)
    check_geometry, check = decode(result)
    before = collections.Counter(tuple(mesh.vertices[i] for i in t) for mesh in meshes.values() for t in mesh.triangles)
    after = collections.Counter(tuple(mesh.vertices[i] for i in t) for mesh in check.values() for t in mesh.triangles)

    def canonical(counter):
        out = collections.Counter()
        for (a, b, c), n in counter.items():
            out[min((a, b, c), (b, c, a), (c, a, b))] += n
        return out
    if canonical(before) != canonical(after):
        raise ValueError('Round trip changed the triangle set')
    log('total: triangles %d, vertices %d (was %d), strip indices %d; triangle set identical after re-decode'
        % (totals['triangles'], totals['vertices'], totals['vertices_before'], totals['indices']))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('donor_folder', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--pack-id', required=True)
    parser.add_argument('--fighter', required=True, help='id=Name')
    parser.add_argument('--donor', required=True, help='for example retail/solo')
    parser.add_argument('--pool', choices=('program', 'group'), default='program',
                        help='pool triangles per material group and render program (default), or per material group')
    args = parser.parse_args()
    if args.out.exists():
        parser.error('output folder already exists')
    model = Model(unpack((args.donor_folder / 'model.bin').read_bytes()))
    result = rebuild(model, args.pool)
    emit(args.out, args.pack_id, args.fighter, args.donor, result.data,
         (args.donor_folder / 'textures.bin').read_bytes(), (args.donor_folder / 'face.bin').read_bytes())
    print('wrote', args.out)


if __name__ == '__main__':
    sys.exit(main())
