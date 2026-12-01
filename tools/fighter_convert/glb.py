"""Read the triangles of a binary glTF (GLB) file. Pure Python, geometry only.

Supported: one buffer in the BIN chunk, triangle-list primitives with
POSITION, NORMAL and TEXCOORD_0, optional indices, node translation, rotation,
scale or matrix. Not read: skins, animations, morph targets, materials,
images. Orientation and handedness against the native model are not settled
here; the caller decides.
"""
import json
import struct

COMPONENT = {5120: 'b', 5121: 'B', 5122: 'h', 5123: 'H', 5125: 'I', 5126: 'f'}
WIDTH = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4, 'MAT4': 16}


class GlbError(ValueError):
    pass


def multiply(a, b):
    return [sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4)) for r in range(4) for c in range(4)]


def node_matrix(node):
    """Row-major 4x4 for a node (glTF stores matrices column-major)."""
    if 'matrix' in node:
        m = node['matrix']
        return [m[c * 4 + r] for r in range(4) for c in range(4)]
    tx, ty, tz = node.get('translation', (0, 0, 0))
    x, y, z, w = node.get('rotation', (0, 0, 0, 1))
    sx, sy, sz = node.get('scale', (1, 1, 1))
    return [(1 - 2 * (y * y + z * z)) * sx, 2 * (x * y - z * w) * sy, 2 * (x * z + y * w) * sz, tx,
            2 * (x * y + z * w) * sx, (1 - 2 * (x * x + z * z)) * sy, 2 * (y * z - x * w) * sz, ty,
            2 * (x * z - y * w) * sx, 2 * (y * z + x * w) * sy, (1 - 2 * (x * x + y * y)) * sz, tz,
            0, 0, 0, 1]


def read(data):
    """Return (vertices, triangles): vertices are (position, uv, normal) tuples
    in scene space, triangles are index triples in the file's winding."""
    if len(data) < 20 or data[:4] != b'glTF' or struct.unpack_from('<I', data, 4)[0] != 2:
        raise GlbError('Not a GLB version 2 file')
    at, document, binary = 12, None, b''
    while at + 8 <= len(data):
        size, kind = struct.unpack_from('<II', data, at)
        chunk = data[at + 8:at + 8 + size]
        if kind == 0x4E4F534A:
            document = json.loads(chunk)
        elif kind == 0x004E4942:
            binary = chunk
        at += 8 + size + (-size % 4)
    if document is None:
        raise GlbError('GLB has no JSON chunk')

    def accessor(number):
        info = document['accessors'][number]
        if 'sparse' in info or 'bufferView' not in info:
            raise GlbError('Sparse or empty accessors are not supported')
        view = document['bufferViews'][info['bufferView']]
        if view.get('buffer', 0) != 0:
            raise GlbError('Only the embedded buffer is supported')
        code, width = COMPONENT[info['componentType']], WIDTH[info['type']]
        size = struct.calcsize(code) * width
        stride = view.get('byteStride') or size
        start = view.get('byteOffset', 0) + info.get('byteOffset', 0)
        scale = 1.0
        if info.get('normalized'):
            scale = {'b': 1 / 127, 'B': 1 / 255, 'h': 1 / 32767, 'H': 1 / 65535}[code]
        rows = [struct.unpack_from('<' + str(width) + code, binary, start + i * stride) for i in range(info['count'])]
        return [tuple(v * scale for v in row) for row in rows] if scale != 1.0 else rows

    vertices, triangles = [], []

    def visit(number, parent):
        node = document['nodes'][number]
        matrix = multiply(parent, node_matrix(node))
        if 'mesh' in node:
            for primitive in document['meshes'][node['mesh']]['primitives']:
                if primitive.get('mode', 4) != 4:
                    raise GlbError('Only triangle lists are supported')
                attributes = primitive['attributes']
                positions = accessor(attributes['POSITION'])
                normals = accessor(attributes['NORMAL']) if 'NORMAL' in attributes else [(0.0, 1.0, 0.0)] * len(positions)
                uvs = accessor(attributes['TEXCOORD_0']) if 'TEXCOORD_0' in attributes else [(0.0, 0.0)] * len(positions)
                base = len(vertices)
                for p, n, uv in zip(positions, normals, uvs):
                    place = tuple(matrix[r * 4] * p[0] + matrix[r * 4 + 1] * p[1] + matrix[r * 4 + 2] * p[2] + matrix[r * 4 + 3]
                                  for r in range(3))
                    # Rotation and uniform scale only: enough for exported characters.
                    normal = tuple(matrix[r * 4] * n[0] + matrix[r * 4 + 1] * n[1] + matrix[r * 4 + 2] * n[2] for r in range(3))
                    vertices.append((place, tuple(uv[:2]), normal))
                order = ([row[0] for row in accessor(primitive['indices'])] if 'indices' in primitive
                         else list(range(len(positions))))
                if len(order) % 3:
                    raise GlbError('Triangle list length is not a multiple of three')
                triangles.extend((base + order[i], base + order[i + 1], base + order[i + 2]) for i in range(0, len(order), 3))
        for child in node.get('children', ()):
            visit(child, matrix)

    identity = [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]
    scenes = document.get('scenes') or [{'nodes': list(range(len(document.get('nodes', ()))))}]
    for root in scenes[document.get('scene', 0)]['nodes']:
        visit(root, identity)
    if not triangles:
        raise GlbError('GLB has no triangles')
    return vertices, triangles
