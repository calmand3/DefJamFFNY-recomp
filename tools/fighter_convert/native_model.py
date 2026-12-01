"""Typed arrays in and out of a native fighter model (fork Track A).

`decode` reads the textured skinned meshes of a data-only EAGL model into
vertices and oriented triangles. `write` puts new arrays for those meshes into
the same model, the way `setup/fighter_model_compile.compile_geometry` re-homes
a native source: render programs, materials and relocation layout stay the
template's; streams, strips, palettes and counts are replaced.

The template bytes come from the owner's own dump. Nothing here ships game data.
"""
from dataclasses import dataclass, field
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'setup'))
from fighter_elf import Model, ModelError, MAX_BYTES  # noqa: E402
from fighter_geometry import Geometry  # noqa: E402
from fighter_render import RenderProgram  # noqa: E402
from fighter_skin import Skin, palette_slot, MAX_PALETTE_ROWS  # noqa: E402

SKINNED = [12, 8, 4, 4, 2]


def require(value, message):
    if not value:
        raise ModelError(message)


def slot_value(slot):
    """Inverse of fighter_skin.palette_slot: the signed short a vertex stores."""
    require(0 <= slot < MAX_PALETTE_ROWS, 'Palette slot outside the two uploaded banks')
    value = 4 * slot - 96 if slot < 14 else 4 * (slot - 14) - 36
    assert palette_slot(value) == slot
    return value


@dataclass
class Mesh:
    """One textured skinned render resource.

    A vertex is (position, uv, colour, normal, row): the raw bytes of streams
    0 to 3 and the 16-byte palette row the vertex selects. Triangles hold three
    vertex indices in the strip's canonical orientation.
    """
    index: int
    group: str
    program: str
    vertices: list = field(default_factory=list)
    triangles: list = field(default_factory=list)


def strip_triangles(strip):
    """Triangle k of a strip is (s[k], s[k+1], s[k+2]), with odd k reversed."""
    result = []
    for k in range(len(strip) - 2):
        a, b, c = strip[k:k + 3]
        if len({a, b, c}) == 3:
            result.append((a, b, c) if k % 2 == 0 else (b, a, c))
    return result


def streams_of(model, geometry, index):
    found = sorted((int(match[1]), model.export_offset(symbol)) for symbol in model.exports
                   if (match := re.fullmatch('__VB:::__GPvb_([0-9]+)_' + str(index) + '_' + re.escape(geometry.name), symbol)))
    return [offset for _, offset in found]


def decode(model):
    geometry = Geometry(model)
    Skin(model)
    groups = {index: group['name'] for group in geometry.groups for index in group['render_resources']}
    meshes = {}
    for mesh in geometry.meshes:
        index = mesh['index']
        if mesh['strides'] != SKINNED:
            continue
        buffers = [geometry.vertex_buffer(offset) for offset in streams_of(model, geometry, index)]
        count = mesh['vertex_count']

        def rows(buffer, size):
            at = geometry.scalars(buffer['data'], count * size)
            return [model.data[at + i * size:at + (i + 1) * size] for i in range(count)]
        position, uv, colour, normal, selector = (rows(b, s) for b, s in zip(buffers, SKINNED))
        program = RenderProgram(model, model.export_offset('__RM:::__GP_RM_' + geometry.name + '_' + str(index)))
        palette = program.matching(31)[0]
        row_count, = model.data_words(palette.parameter, 1)
        at = geometry.scalars(model.local_pointer(palette.parameter + 4, row_count * 16), row_count * 16)
        table = [model.data[at + i * 16:at + (i + 1) * 16] for i in range(row_count)]
        command = program.matching(14)[0]
        index_count, = model.data_words(command.parameter, 1)
        at = geometry.scalars(model.local_pointer(command.parameter + 4, index_count * 2), index_count * 2)
        strip = struct.unpack_from('<' + str(index_count) + 'H', model.data, at)
        vertices = [(position[i], uv[i], colour[i], normal[i], table[palette_slot(struct.unpack('<h', selector[i])[0])])
                    for i in range(count)]
        meshes[index] = Mesh(index, groups[index], mesh['render_program']['sha256'], vertices, strip_triangles(strip))
    return geometry, meshes


@dataclass
class Encoded:
    streams: list   # five byte strings, strides 12, 8, 4, 4, 2
    strip: list     # 16-bit indices
    palette: bytes  # 16 bytes per row
    vertex_count: int


def encode(vertices, strip):
    """Vertices as in Mesh; the palette is the sorted set of rows they select."""
    require(0 < len(vertices) <= 65536 and len(strip) >= 3, 'Mesh needs vertices and one strip')
    table = sorted({vertex[4] for vertex in vertices})
    require(len(table) <= MAX_PALETTE_ROWS, 'Mesh needs more than 40 palette rows')
    slot = {row: i for i, row in enumerate(table)}
    streams = [b''.join(vertex[part] for vertex in vertices) for part in range(4)]
    selectors = b''.join(struct.pack('<h', slot_value(slot[vertex[4]])) for vertex in vertices)
    streams.append(selectors + bytes(-len(selectors) % 4))
    return Encoded(streams, list(strip), b''.join(table), len(vertices))


def write(template, replacements):
    """Return a new Model: `template` with the given meshes' data replaced.

    replacements: {mesh index: Encoded}. Every other resource is left as it is.
    """
    geometry = Geometry(template)
    start, length = template.sections[1][4:6]
    payload = bytearray(template.data[start:start + length])
    pointers = {at: dict(pointer) for at, pointer in template.pointers.items()}
    moved = {}

    def allocate(data):
        require(len(payload) + len(data) + 16 <= MAX_BYTES, 'Model exceeds its data budget')
        payload.extend(bytes(-len(payload) % 16))
        at = len(payload)
        payload.extend(data)
        return at

    def word(at, value):
        struct.pack_into('<I', payload, at, value)

    def local(at, target):
        pointers[at] = {'symbol': '', 'imported': False, 'target': target}

    by_index = {mesh['index']: mesh for mesh in geometry.meshes}
    for index, new in sorted(replacements.items()):
        require(by_index[index]['strides'] == SKINNED, 'Only textured skinned meshes can be replaced')
        offsets = streams_of(template, geometry, index)
        data_of = {}
        for ordinal, old in enumerate(offsets):
            existing = geometry.vertex_buffer(old)
            require(existing['stride'] == SKINNED[ordinal] and existing['data'] == old + 20,
                    'Template stream has an unsupported header')
            at = template.data_range(old, 20)
            header = bytearray(template.data[at:at + 20])
            struct.pack_into('<I', header, 4, len(new.streams[ordinal]))
            fresh = allocate(bytes(header) + new.streams[ordinal])
            moved[old], moved[existing['data']] = fresh, fresh + 20
            local(fresh, template.local_pointer(old, 8))
            local(fresh + 16, fresh + 20)
            data_of[ordinal] = existing['data']
        rm = template.export_offset('__RM:::__GP_RM_' + geometry.name + '_' + str(index))
        for command in RenderProgram(template, rm).commands:
            if command.opcode == 14:
                word(command.parameter, len(new.strip))
                local(command.parameter + 4, allocate(struct.pack('<' + str(len(new.strip)) + 'H', *new.strip)))
            elif command.opcode == 31:
                word(command.parameter, len(new.palette) // 16)
                local(command.parameter + 4, allocate(new.palette))
            elif command.opcode == 2:
                local(command.parameter + 4, allocate(struct.pack('<4I', len(new.strip), 0, 0, 0)))
            elif command.opcode == 9:
                require(command.arguments[0] == 0 and
                        template.local_pointer(command.parameter + 4, 1) == data_of[command.arguments[1]],
                        'Template stream command does not reference its own stream')
                word(command.parameter, new.vertex_count)

    # Same serialisation as compile_geometry: one section-local base, the
    # template's relocation order, new fixups appended.
    section_symbols = [i for i, row in enumerate(template.symbols) if row == ('', 0, 0, 3, 1)]
    inserted = not section_symbols
    section_symbol = section_symbols[0] if section_symbols else 1
    symbols = [('', 0, 0, 0, 0)] + ([('', 0, 0, 3, 1)] if inserted else [])
    for name, value, size, info, section in template.symbols[1:]:
        symbols.append((name, moved.get(value, value) if section else value, size, info, section))
    imports = {name: i for i, (name, _, _, _, section) in enumerate(symbols) if name and section == 0}
    relocations = bytearray()
    for at, pointer in pointers.items():
        if pointer['imported']:
            symbol = imports[pointer['symbol']]
            word(at, 0)
        else:
            symbol = section_symbol
            word(at, moved.get(pointer['target'], pointer['target']))
        relocations.extend(struct.pack('<II', at, symbol << 8 | 2))
    strings, table = bytearray(b'\0'), bytearray()
    for name, value, size, info, section in symbols:
        at = len(strings) if name else 0
        if name:
            strings.extend(name.encode('ascii') + b'\0')
        table.extend(struct.pack('<IIIBBH', at, value, size, info, 0, section))
    names = template.sections[2]
    sections = [b'', bytes(payload), template.data[names[4]:names[4] + names[5]], bytes(strings), bytes(table),
                bytes(relocations)]
    image, rows = bytearray(template.data[:52]), [(0,) * 10]
    for i in range(1, 6):
        row = list(template.sections[i])
        image.extend(bytes(-len(image) % row[8]))
        row[4:6] = [len(image), len(sections[i])]
        if i == 4:
            row[7] += int(inserted)
        image.extend(sections[i])
        rows.append(tuple(row))
    image.extend(bytes(-len(image) % 4))
    section_at = len(image)
    image.extend(b''.join(struct.pack('<10I', *row) for row in rows))
    struct.pack_into('<I', image, 32, section_at)
    result = Model(bytes(image))
    Geometry(result)
    Skin(result)
    return result
