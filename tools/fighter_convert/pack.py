"""Write an ordinary fighter pack folder around a converted appearance."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'setup'))
from fighter_assets import unpack  # noqa: E402
from fighter_xsh import Textures  # noqa: E402

ALPHABET = '0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ'


def emit(out, pack_id, fighter, donor, model, textures, face):
    """fighter is 'id=Name'; donor is 'retail/<name>'; the rest are file bytes.

    Retail texture names repeat between fighters with different pixels (br01,
    br02), so the pack declares its own four-character names and the compiler
    renames model and textures together (eagl-appearance-2).
    """
    out = Path(out)
    assets = out / 'assets'
    assets.mkdir(parents=True)
    shapes = [image['name'] for image in Textures(unpack(textures)).images]
    tag = int(hashlib.sha256(pack_id.encode()).hexdigest(), 16)
    prefix = 'Q' + ALPHABET[tag % 36] + ALPHABET[tag // 36 % 36]
    source = {'format': 'eagl-appearance-2', 'donor': donor,
              'shape_names': {name: prefix + ALPHABET[i] for i, name in enumerate(shapes)}}
    for part, data in (('model', model), ('textures', textures), ('face', face)):
        (assets / (part + '.bin')).write_bytes(data)
        source[part] = {'path': 'assets/' + part + '.bin', 'sha256': hashlib.sha256(data).hexdigest()}
    identifier, name = fighter.split('=', 1)
    manifest = {'schema': 'fighter-registry-draft-1', 'id': pack_id, 'version': '0.1.0', 'requires': {},
                'resources': [{'id': identifier + '-appearance', 'kind': 'appearance',
                               'compatibility': {'skeleton': 'retail/binding-' + donor.split('/', 1)[1]},
                               'source': source}],
                'fighters': [{'id': identifier, 'name': name, 'inherits': donor,
                              'components': {'appearance': pack_id + '/' + identifier + '-appearance'}}],
                'overrides': []}
    (out / 'fighters.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
