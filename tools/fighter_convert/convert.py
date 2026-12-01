#!/usr/bin/env python3
"""Put a foreign body mesh on a retail donor's rig and emit a fighter pack.

The source is fitted to the donor's height, skin weights are copied from the
nearest point of the donor's own body, rounded to palette rows, and the
triangles are cut into the donor's body meshes (at most 40 rows each). The
donor's other textured meshes (eyes, eyelids, jewellery) are collapsed.

Source for now: another exported retail appearance, standing in for a
generated mesh (same pose convention, unseen geometry, its own texture):

    python tools/fighter_convert/convert.py DONOR_FOLDER OUT_PACK_FOLDER \
        --native-source SOURCE_FOLDER --pack-id solo-on-house \
        --fighter mix=Mix --donor retail/house

Both folders come from `scripts/fighter-contract.py export-retail-appearance`.
The pack holds data from the owner's dump: keep it out of the repository.
"""
import argparse
import collections
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_model import decode, encode, write, Encoded, Model  # noqa: E402
from partition import PartitionError, bucket, stripify  # noqa: E402
from transfer import Surface, blend, cross, dot, quantised_row, row_weights, sub, unpack_normal  # noqa: E402
from pack import emit  # noqa: E402
from fighter_assets import unpack  # noqa: E402
from fighter_xsh import Textures  # noqa: E402

BODY = ('emc2_skin', 'emc4_cloth', 'Suspect')
WHITE = b'\xff\xff\xff\xff'
STEPS = (0.05, 0.1, 0.25, 0.5, 1.0)


def transparent(group):
    return 'alpha' in group.lower() or 'MatAlph' in group


def position(vertex):
    return struct.unpack('<3f', vertex[0])


def orientation(meshes):
    """+1 if a triangle's (b-a)x(c-a) agrees with its stored vertex normals."""
    score = 0
    for mesh in meshes:
        for a, b, c in mesh.triangles:
            pa, pb, pc = (position(mesh.vertices[i]) for i in (a, b, c))
            score += 1 if dot(cross(sub(pb, pa), sub(pc, pa)), unpack_normal(mesh.vertices[a][3])) > 0 else -1
    return 1 if score >= 0 else -1


def native_source(folder, log=print):
    """Opaque meshes of an exported appearance that use its main atlas.

    Returns vertices [(position, uv bytes, normal bytes)], oriented triangles
    and the texture file with the main atlas' name."""
    model = Model(unpack((Path(folder) / 'model.bin').read_bytes()))
    texture_data = (Path(folder) / 'textures.bin').read_bytes()
    main = Textures(unpack(texture_data)).images[0]['name']
    geometry, meshes = decode(model)
    numbering, vertices, triangles, skipped = {}, [], [], []
    for mesh in meshes.values():
        rm = model.export_offset('__RM:::__GP_RM_' + geometry.name + '_' + str(mesh.index))
        shapes = {match[1] for at, pointer in model.pointers.items() if rm <= at < rm + 0xe0 and pointer['imported']
                  if (match := re.search('SHAPENAME=([A-Za-z0-9_]{4}),1;', pointer['symbol']))}
        if transparent(mesh.group) or shapes != {main}:
            skipped.append(mesh.group.split('~')[0])
            continue
        for triangle in mesh.triangles:
            corners = []
            for i in triangle:
                key = mesh.vertices[i][:2] + (mesh.vertices[i][3],)
                if key not in numbering:
                    numbering[key] = len(vertices)
                    vertices.append((position(mesh.vertices[i]), key[1], key[2]))
                corners.append(numbering[key])
            triangles.append(tuple(corners))
    log('source: %d vertices, %d triangles; left out: %s' % (len(vertices), len(triangles), sorted(set(skipped)) or 'nothing'))
    return vertices, triangles, texture_data, main


def fit(vertices, target_low, target_high):
    """Uniform scale to the target's height; feet and the x/z centre aligned."""
    low = [min(v[0][i] for v in vertices) for i in range(3)]
    high = [max(v[0][i] for v in vertices) for i in range(3)]
    scale = (target_high[1] - target_low[1]) / (high[1] - low[1])
    offset = [(target_low[i] + target_high[i]) / 2 - (low[i] + high[i]) / 2 * scale for i in range(3)]
    offset[1] = target_low[1] - low[1] * scale
    return [(tuple(v[0][i] * scale + offset[i] for i in range(3)),) + v[1:] for v in vertices], scale


def convert(template, vertices, triangles, log=print):
    """Return the template model carrying the given body."""
    geometry, meshes = decode(template)
    body = sorted((m for m in meshes.values() if m.group.split('~')[0] in BODY), key=lambda m: m.index)
    special = [m for m in meshes.values() if m not in body]
    if not body:
        raise ValueError('Donor has no body meshes this tool knows')
    opaque = [m for m in meshes.values() if not transparent(m.group)]
    sign = orientation(opaque)
    donor_triangles, corner_weights = [], []
    for mesh in opaque:
        for triangle in mesh.triangles:
            donor_triangles.append(tuple(position(mesh.vertices[i]) for i in triangle))
            corner_weights.append(tuple(row_weights(mesh.vertices[i][4]) for i in triangle))
    points = [p for triangle in donor_triangles for p in triangle]
    low = [min(p[i] for p in points) for i in range(3)]
    high = [max(p[i] for p in points) for i in range(3)]
    vertices, scale = fit(vertices, low, high)
    surface = Surface(donor_triangles)
    weights = []
    for place, _, normal in vertices:
        facing = tuple(value * sign for value in unpack_normal(normal))
        number, bary = surface.nearest(place, facing)
        weights.append(blend(corner_weights[number], bary))
    log('donor: %d body meshes, %d collapsed; orientation %+d; source scaled by %.3f'
        % (len(body), len(special), sign, scale))
    for step in STEPS:
        rows = [quantised_row(w, step) for w in weights]
        try:
            parts = bucket([{rows[i] for i in triangle} for triangle in triangles], len(body))
        except PartitionError as error:
            log('weight step %.2f: %s' % (step, error))
            continue
        log('weight step %.2f: %d distinct rows fit %d meshes' % (step, len(set(rows)), len(body)))
        break
    else:
        raise ValueError('The body does not fit the donor even with one bone per vertex')
    replacements, used = {}, []
    for mesh, part in zip(body, parts):
        numbering, out, indexed = {}, [], []
        for number in part:
            corners = []
            for i in triangles[number]:
                if i not in numbering:
                    numbering[i] = len(out)
                    place, uv, normal = vertices[i]
                    out.append((struct.pack('<3f', *place), uv, WHITE, normal, rows[i]))
                corners.append(numbering[i])
            indexed.append(tuple(corners))
        replacements[mesh.index] = encode(out, stripify(indexed))
        used.append(len(replacements[mesh.index].palette) // 16)
    # A mesh cannot be empty: one point inside the pelvis, rigid to bone 0.
    inside = struct.pack('<3f', (low[0] + high[0]) / 2, (low[1] + high[1]) / 2, (low[2] + high[2]) / 2)
    hidden = (inside, struct.pack('<2f', 0, 0), WHITE, struct.pack('<I', 0), quantised_row({0: 1.0}, 1.0))
    for mesh in special:
        replacements[mesh.index] = encode([hidden], [0, 0, 0])
    log('rows per body mesh %s; vertices %d; strip indices %d'
        % (used, sum(r.vertex_count for r in replacements.values()), sum(len(r.strip) for r in replacements.values())))
    others = collections.Counter(m['kind'] + ' ' + str(m['strides']) for m in geometry.meshes if m['index'] not in meshes)
    if others:
        log('left as the donor has them: %s' % dict(others))
    return write(template, replacements)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('donor_folder', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--native-source', type=Path, required=True)
    parser.add_argument('--pack-id', required=True)
    parser.add_argument('--fighter', required=True, help='id=Name')
    parser.add_argument('--donor', required=True, help='for example retail/house')
    args = parser.parse_args()
    if args.out.exists():
        parser.error('output folder already exists')
    template = Model(unpack((args.donor_folder / 'model.bin').read_bytes()))
    vertices, triangles, texture_data, main_shape = native_source(args.native_source)
    result = convert(template, vertices, triangles)
    donor_textures = Textures(unpack((args.donor_folder / 'textures.bin').read_bytes()))
    wanted = donor_textures.images[0]['name']
    textures = Textures(unpack(texture_data))
    if main_shape != wanted:
        textures = Textures(textures.renamed({main_shape: wanted}))
    emit(args.out, args.pack_id, args.fighter, args.donor, result.data, textures.data,
         (args.donor_folder / 'face.bin').read_bytes())
    print('wrote', args.out)


if __name__ == '__main__':
    sys.exit(main())
