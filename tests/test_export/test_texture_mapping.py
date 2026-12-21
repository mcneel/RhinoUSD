#! python 3
"""
Texture mapping export test (RH-76405).

Exports files/texture-mapping.3dm to every USD format and checks the .usda:
  - a texture's offset, repeat and rotation are written as a UsdTransform2d shader that sits next to
    the texture shader under the material, and matches Rhino's texture transform
  - the texture's wrap mode is written as wrapS and wrapT
  - the material reads the texture coordinates of its texture's mapping channel (primvar st<channel>)
  - a mapping channel the object has no mapping for gets the coordinates Rhino would use:
    channel 1's, or surface parameter coordinates when channel 1 is missing too

The model has one plane per case in CASES, named after the case and labeled with a text dot (text dots are not
exported). Each material has a PBR base color texture, files/texture-mapping.png: an F with a square in its
lower left corner, so the texture's orientation shows when the model or the export is opened.
"""
import math
import os
import re
import sys

script = os.path.dirname(os.path.dirname(__file__))
sys.path.append(script)
from lib import *

MODEL_FILE = 'texture-mapping.3dm'

# name, texture (mapping channel, offset, repeat, rotation in degrees, wrap), the object's planar mappings
# {channel: size} on its 4 x 4 plane, uses the material of
CASES = [
    ('Identity',           (1, (0.0, 0.0),  (1.0, 1.0), 0.0,  'repeat'),  {},       None),
    ('OffsetOnly',         (1, (0.3, 0.2),  (1.0, 1.0), 0.0,  'repeat'),  {},       None),
    ('RepeatOnly',         (1, (0.0, 0.0),  (3.0, 2.0), 0.0,  'repeat'),  {},       None),
    ('RotOffsetUniform',   (1, (0.25, 0.1), (2.0, 2.0), 30.0, 'repeat'),  {},       None),
    ('Rot90NonUniform',    (1, (0.2, 0.1),  (2.0, 1.0), 90.0, 'repeat'),  {},       None),
    ('NonUniformRot30',    (1, (0.0, 0.0),  (2.0, 1.0), 30.0, 'repeat'),  {},       None),
    ('ClampedOffset',      (1, (0.3, 0.2),  (1.0, 1.0), 0.0,  'clamped'), {},       None),
    ('Ch2NoMapping',       (2, (0.0, 0.0),  (1.0, 1.0), 0.0,  'repeat'),  {},       None),
    ('Ch3WithCh1Planar',   (3, (0.0, 0.0),  (1.0, 1.0), 0.0,  'repeat'),  {1: 2.0}, None),
    ('Ch2WithOnlyCh5',     (2, (0.0, 0.0),  (1.0, 1.0), 0.0,  'repeat'),  {5: 2.0}, None),
    ('SharedMatCh2Planar', None,                                          {2: 2.0}, 'Ch2NoMapping'),
]

# Repeat (2, 1) rotated 30 degrees skews the texture, which UsdTransform2d can't express: the exporter keeps the
# rotation and writes the closest scale.
CLOSEST_TRANSFORM2D = {'NonUniformRot30': (30.0, (1.75, 1.25), (0.0, 0.0))}

# Rhino's clamped wrap is a decal, transparent black outside the texture, which is USD's "black" (USD's "clamp"
# repeats the edge pixels).
USD_WRAP = {'repeat': 'repeat', 'clamped': 'black'}

TOLERANCE = 1e-4


def expected_transform2d(offset, repeat, rotation):
    """UsdTransform2d inputs (rotation, scale, translation) for a Rhino texture, or None for no transform.

    Rhino transforms texture coordinates by S(repeat) * R(rotation) * T(-offset), UsdTransform2d by
    R(rotation) * S(scale) * st + translation. They are equal for a uniform repeat, or for any repeat when the
    rotation is a multiple of 90 degrees (at 90 and 270 degrees u and v of the scale swap)."""
    if offset == (0.0, 0.0) and repeat == (1.0, 1.0) and rotation == 0.0:
        return None
    r = math.radians(rotation)
    c, s = math.cos(r), math.sin(r)
    ou, ov = -offset[0], -offset[1]
    translation = (repeat[0] * (c * ou - s * ov), repeat[1] * (s * ou + c * ov))
    quarter_turns = round(rotation / 90.0)
    swap = abs(rotation - 90.0 * quarter_turns) < 1e-9 and quarter_turns % 2 == 1
    scale = (repeat[1], repeat[0]) if swap else repeat
    return rotation, scale, translation


# ---- .usda reading ------------------------------------------------------------------------------------------

_DEF = re.compile(r'^\s*(?:def|over|class)\s+(?:(\w+)\s+)?"([^"]+)"')
_ATTRIBUTE = re.compile(r'^\s*(?:uniform\s+|custom\s+)*\S+\s+([\w:.]+)\s*=\s*(.+?)\s*\(?\s*$')
_NUMBER = r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?'


def read_prims(usda_text):
    """Prim path -> {'type': type name, 'attributes': {name: value text}} for a .usda as USD writes it."""
    prims = {}
    names = []      # prim names of the open braces, None for other braces such as dictionaries
    pending = None  # (type, name) of a prim whose '{' has not been read yet
    for line in usda_text.splitlines():
        stripped = line.strip()
        definition = _DEF.match(line)
        if definition:
            pending = (definition.group(1) or '', definition.group(2))
        elif stripped == '{' and pending:
            names.append(pending[1])
            prims['/' + '/'.join(n for n in names if n is not None)] = {'type': pending[0], 'attributes': {}}
            pending = None
        elif stripped.endswith('{'):
            names.append(None)
        elif stripped.startswith('}'):
            if names:
                names.pop()
        elif names and names[-1] is not None and pending is None:
            attribute = _ATTRIBUTE.match(line)
            if attribute:
                prims['/' + '/'.join(n for n in names if n is not None)]['attributes'][attribute.group(1)] = attribute.group(2)
    return prims


def numbers(value):
    return [float(n) for n in re.findall(_NUMBER, value)]


def coordinate_pairs(value):
    return [(float(u), float(v)) for u, v in re.findall(r'\((%s),\s*(%s)\)' % (_NUMBER, _NUMBER), value)]


def connection(value):
    """'</a/b.outputs:result>' -> ('/a/b', 'outputs:result'); '</a/b>' -> ('/a/b', None)"""
    found = re.search(r'<([^>]+)>', value or '')
    if not found:
        return None, None
    path = found.group(1)
    parent, _, last = path.rpartition('/')
    if '.' not in last:
        return path, None
    name, _, prop = last.partition('.')
    return f'{parent}/{name}', prop


def shader_id(prim):
    return (prim or {}).get('attributes', {}).get('info:id', '').strip('"')


def close_to(a, b):
    return len(a) == len(b) and all(abs(x - y) <= TOLERANCE for x, y in zip(a, b))


def same_coordinates(a, b):
    return a is not None and b is not None and len(a) == len(b) and all(close_to(p, q) for p, q in zip(a, b))


# ---- checks -------------------------------------------------------------------------------------------------

def check_case(prims, name, texture, material_of, failures):
    """Checks the mesh and material of one case; returns (material path, the mesh's primvars {name: coordinates})."""
    meshes = [p for p, d in prims.items() if d['type'] == 'Mesh' and p.rpartition('/')[2].startswith(name + '_Mesh')]
    if len(meshes) != 1:
        failures.append(f'{name}: expected one mesh, found {meshes}')
        return None, {}
    mesh = prims[meshes[0]]['attributes']
    primvars = {k.split(':', 1)[1]: coordinate_pairs(v) for k, v in mesh.items() if re.fullmatch(r'primvars:st\d+', k)}

    material_path, _ = connection(mesh.get('material:binding'))
    if material_path not in prims or prims[material_path]['type'] != 'Material':
        failures.append(f'{name}: material {material_path} not found')
        return material_path, primvars
    if material_of is not None:
        return material_path, primvars  # checked with the case that owns the material

    textures = [p for p, d in prims.items() if p.rpartition('/')[0] == material_path and shader_id(d) == 'UsdUVTexture']
    if len(textures) != 1:
        failures.append(f'{name}: expected one UsdUVTexture under {material_path}, found {textures}')
        return material_path, primvars
    texture_shader = prims[textures[0]]['attributes']

    channel, offset, repeat, rotation, wrap = texture
    for wrap_input in ('inputs:wrapS', 'inputs:wrapT'):
        written = texture_shader.get(wrap_input, '').strip('"') or None
        if written != USD_WRAP[wrap]:
            failures.append(f'{name}: {wrap_input} is {written!r}, expected {USD_WRAP[wrap]!r} for a {wrap} texture')

    expected = CLOSEST_TRANSFORM2D.get(name, expected_transform2d(offset, repeat, rotation))
    source, _ = connection(texture_shader.get('inputs:st.connect'))

    if shader_id(prims.get(source)) == 'UsdTransform2d':
        transform2d = prims[source]['attributes']
        if expected is None:
            failures.append(f'{name}: unexpected UsdTransform2d {source}')
        else:
            if source.rpartition('/')[0] != material_path:
                failures.append(f'{name}: UsdTransform2d {source} is not next to the texture shader under {material_path}')
            written = (numbers(transform2d.get('inputs:rotation', '0')),
                       numbers(transform2d.get('inputs:scale', '(1, 1)')),
                       numbers(transform2d.get('inputs:translation', '(0, 0)')))
            if not (close_to(written[0], [expected[0]]) and close_to(written[1], expected[1]) and close_to(written[2], expected[2])):
                failures.append(f'{name}: UsdTransform2d rotation, scale, translation = {written}, expected {expected}')
        reader_path, _ = connection(transform2d.get('inputs:in.connect'))
    else:
        if expected is not None:
            failures.append(f'{name}: no UsdTransform2d, expected rotation, scale, translation = {expected}')
        reader_path = source

    reader = prims.get(reader_path)
    if shader_id(reader) != 'UsdPrimvarReader_float2':
        failures.append(f'{name}: the texture coordinates come from {reader_path}, not from a primvar reader')
        return material_path, primvars
    varname = reader['attributes'].get('inputs:varname')
    if varname is None:
        prim, prop = connection(reader['attributes'].get('inputs:varname.connect'))
        varname = prims.get(prim, {'attributes': {}})['attributes'].get(prop)
    varname = (varname or '').strip('"')

    if varname != f'st{channel}':
        failures.append(f'{name}: the material reads primvar {varname!r}, expected st{channel}')
    if varname not in primvars:
        failures.append(f'{name}: the mesh has no primvar {varname!r} (it has {sorted(primvars)})')
    return material_path, primvars


def check_export(usda_text):
    """Returns a list of failures, empty when the export is right."""
    prims = read_prims(usda_text)
    failures = []
    material = {}
    st = {}
    for name, texture, mappings, material_of in CASES:
        material[name], st[name] = check_case(prims, name, texture, material_of, failures)

    # Mapping channel fallback, as Rhino does it: channel 1, else surface parameter coordinates.
    surface_parameter = st['Identity'].get('st1')
    if surface_parameter is None:
        failures.append('Identity: no primvar st1 to compare surface parameter coordinates with')
    if not same_coordinates(st['Ch2NoMapping'].get('st2'), surface_parameter):
        failures.append('Ch2NoMapping: st2 should be surface parameter coordinates (no mapping on channel 2 or 1)')
    if same_coordinates(st['Ch3WithCh1Planar'].get('st1'), surface_parameter):
        failures.append("Ch3WithCh1Planar: st1 is surface parameter coordinates, not the object's planar mapping")
    if not same_coordinates(st['Ch3WithCh1Planar'].get('st3'), st['Ch3WithCh1Planar'].get('st1')):
        failures.append('Ch3WithCh1Planar: st3 should be the channel 1 coordinates (no mapping on channel 3)')
    if not same_coordinates(st['Ch2WithOnlyCh5'].get('st2'), surface_parameter):
        failures.append('Ch2WithOnlyCh5: st2 should be surface parameter coordinates (no mapping on channel 2 or 1)')
    if st['SharedMatCh2Planar'].get('st2') is None or same_coordinates(st['SharedMatCh2Planar'].get('st2'), surface_parameter):
        failures.append("SharedMatCh2Planar: st2 should be the object's own planar mapping")

    # Objects sharing a Rhino material share one USD material.
    if material['SharedMatCh2Planar'] != material['Ch2NoMapping']:
        failures.append('SharedMatCh2Planar: should be bound to the material of Ch2NoMapping')
    usd_materials = [p for p, d in prims.items() if d['type'] == 'Material']
    rhino_materials = [c for c in CASES if c[3] is None]
    if len(usd_materials) != len(rhino_materials):
        failures.append(f'{len(usd_materials)} USD materials for {len(rhino_materials)} Rhino materials')
    return failures


# ---- run ----------------------------------------------------------------------------------------------------

test_file = get_test_file(MODEL_FILE)
open_file(test_file)
try:
    export_name = os.path.splitext(MODEL_FILE)[0]
    usda_file = export_usda_file(export_name)
    export_usd_file(export_name)
    export_usdc_file(export_name)
    export_usdz_file(export_name)

    failures = check_export(get_usd_file_text(usda_file))
    assertmsg(not failures, 'Texture mapping export is wrong:\n  ' + '\n  '.join(failures))
finally:
    close_file(test_file)
