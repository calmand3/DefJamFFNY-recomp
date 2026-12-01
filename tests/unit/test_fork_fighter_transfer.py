"""Fork Track A: weight transfer, palette rows, normals and the GLB reader (no game data)."""
import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools/fighter_convert'))
sys.path.insert(0, str(ROOT / 'setup'))
from transfer import Surface, blend, closest_point, pack_normal, quantised_row, row_weights, unpack_normal  # noqa: E402
import glb  # noqa: E402
from fighter_skin import palette_rows  # noqa: E402

TRIANGLE = ((0.0, 0.0, 0.0), (2.0, 0.0, 0.0), (0.0, 2.0, 0.0))


@pytest.mark.parametrize('point, expected', [
    ((0.5, 0.5, 3.0), (0.5, 0.25, 0.25)),     # above the face
    ((-1.0, -1.0, 0.0), (1.0, 0.0, 0.0)),     # beyond a corner
    ((1.0, -5.0, 0.0), (0.5, 0.5, 0.0)),      # beyond an edge
    ((3.0, 3.0, 0.0), (0.0, 0.5, 0.5)),       # beyond the long edge
])
def test_closest_point_regions(point, expected):
    _, bary = closest_point(point, *TRIANGLE)
    assert bary == pytest.approx(expected)


def test_surface_finds_the_nearest_triangle_and_respects_facing():
    far = tuple((x, y, 5.0) for x, y, _ in TRIANGLE)
    back = tuple((x, y, 0.4) for x, y, _ in (TRIANGLE[0], TRIANGLE[2], TRIANGLE[1]))   # faces -z
    surface = Surface([TRIANGLE, far, back])
    assert surface.nearest((0.5, 0.5, 0.3))[0] == 2
    assert surface.nearest((0.5, 0.5, 0.3), facing=(0, 0, 1))[0] == 0
    assert surface.nearest((0.5, 0.5, 30.0))[0] == 1


def test_quantised_rows_pass_the_runtime_validator():
    cases = [{3: 0.5, 9: 0.3, 200: 0.15, 7: 0.05}, {1: 1.0}, {4: 0.34, 5: 0.33, 6: 0.33}, {10: 0.999, 11: 0.001}]
    for step in (0.05, 0.1, 0.25, 0.5, 1.0):
        data = b''.join(quantised_row(case, step) for case in cases)
        for row, case in zip(palette_rows(data, 256), cases):
            assert row['weights'] == sorted(row['weights'], reverse=True)
            assert set(b for b, w in zip(row['bones'], row['weights']) if w) <= set(case)
    assert row_weights(quantised_row({3: 0.5, 9: 0.3, 200: 0.2})) == pytest.approx({3: 0.5, 9: 0.3, 200: 0.2})
    assert row_weights(quantised_row({3: 0.6, 9: 0.4}, 1.0)) == {3: 1.0}


def test_blend_mixes_corner_weights():
    assert blend(({1: 1.0}, {2: 1.0}, {1: 0.5, 3: 0.5}), (0.5, 0.25, 0.25)) == pytest.approx({1: 0.625, 2: 0.25, 3: 0.125})


def test_normal_packing_round_trips():
    for normal in ((0, 1, 0), (0, 0, -1), (0.6, -0.64, 0.48), (-1, 0, 0)):
        assert unpack_normal(pack_normal(normal)) == pytest.approx(normal, abs=0.003)


def test_glb_reader_applies_node_transforms():
    positions = struct.pack('<9f', 0, 0, 0, 1, 0, 0, 0, 1, 0)
    uvs = struct.pack('<6f', 0, 0, 1, 0, 0, 1)
    indices = struct.pack('<3H', 0, 2, 1) + b'\0\0'
    binary = positions + uvs + indices
    document = {'asset': {'version': '2.0'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
                'nodes': [{'mesh': 0, 'translation': [0, 5, 0], 'scale': [2, 2, 2]}],
                'meshes': [{'primitives': [{'attributes': {'POSITION': 0, 'TEXCOORD_0': 1}, 'indices': 2}]}],
                'buffers': [{'byteLength': len(binary)}],
                'bufferViews': [{'buffer': 0, 'byteOffset': 0, 'byteLength': 36},
                                {'buffer': 0, 'byteOffset': 36, 'byteLength': 24},
                                {'buffer': 0, 'byteOffset': 60, 'byteLength': 6}],
                'accessors': [{'bufferView': 0, 'componentType': 5126, 'count': 3, 'type': 'VEC3'},
                              {'bufferView': 1, 'componentType': 5126, 'count': 3, 'type': 'VEC2'},
                              {'bufferView': 2, 'componentType': 5123, 'count': 3, 'type': 'SCALAR'}]}
    text = json.dumps(document).encode()
    text += b' ' * (-len(text) % 4)
    body = struct.pack('<II', len(text), 0x4E4F534A) + text + struct.pack('<II', len(binary), 0x004E4942) + binary
    vertices, triangles = glb.read(b'glTF' + struct.pack('<II', 2, 12 + len(body)) + body)
    assert triangles == [(0, 2, 1)]
    assert [v[0] for v in vertices] == [(0, 5, 0), (2, 5, 0), (0, 7, 0)]
    assert vertices[1][1] == (1.0, 0.0)
    with pytest.raises(glb.GlbError):
        glb.read(b'not a glb file at all')
