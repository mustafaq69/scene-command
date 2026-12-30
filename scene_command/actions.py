"""The actions Claude can use on the scene. They sit on top of the existing keyframes, so the
original animation is kept and reset() brings it back."""
import fnmatch
import json
import math

import bpy
from mathutils import Euler, Matrix, Vector


def find(pattern):
    """Objects by name or wildcard, for example 'Gold_Ring' or 'Beam_*'. Accepts a list too."""
    pats = [pattern] if isinstance(pattern, str) else list(pattern)
    out = []
    for p in pats:
        if hasattr(p, 'matrix_world'):
            hit = [p]
        else:
            hit = [o for o in bpy.context.scene.objects if fnmatch.fnmatchcase(o.name.lower(), p.lower())]
        if not hit:
            raise ValueError(f'No object matches {p!r}')
        out += [o for o in hit if o not in out]
    return out


def _tops(pattern):
    """Matches without the children of other matches, which follow their parent anyway."""
    obs = find(pattern)
    names = {o.name for o in obs}
    def inside(o):
        while o.parent:
            o = o.parent
            if o.name in names:
                return True
        return False
    return [o for o in obs if not inside(o)]


def _centre(o):
    if o.type in {'EMPTY', 'CAMERA', 'LIGHT', 'ARMATURE'}:
        return Vector()
    return sum((Vector(c) for c in o.bound_box), Vector()) / 8


def _apply(o):
    move, turn, size = Vector(o.get('cc_move', (0, 0, 0))), Euler(o.get('cc_turn', (0, 0, 0))).to_matrix(), o.get('cc_size', 1.0)
    bpy.context.view_layer.update()
    if o.rotation_mode == 'QUATERNION':
        rot = o.rotation_quaternion.to_matrix()
    elif o.rotation_mode == 'AXIS_ANGLE':
        rot = Matrix.Rotation(o.rotation_axis_angle[0], 3, Vector(o.rotation_axis_angle[1:]))
    else:
        rot = o.rotation_euler.to_matrix()
    c = _centre(o)
    s = Matrix.Diagonal(o.scale)
    # grow and turn around the visible middle of the object, not around its origin
    keep = rot @ s @ c - turn @ rot @ s @ (c * size)
    o.delta_location = move + keep
    o.delta_scale = (size,) * 3
    if o.rotation_mode == 'QUATERNION':
        o.delta_rotation_quaternion = turn.to_quaternion()
    else:
        o.delta_rotation_euler = turn.to_euler(o.rotation_mode if len(o.rotation_mode) == 3 else 'XYZ')
    bpy.context.view_layer.update()


def _axes():
    m = bpy.context.scene.camera.matrix_world.to_3x3()
    fwd = -m.col[2]
    flat = Vector((fwd.x, fwd.y, 0))
    fwd = flat.normalized() if flat.length > .05 else m.col[1].normalized()
    return fwd.cross(Vector((0, 0, 1))).normalized(), Vector((0, 0, 1)), fwd


def move(pattern, right=0, up=0, away=0, x=0, y=0, z=0):
    """Shift in metres. right/up/away are as seen by the active camera, x/y/z are world axes."""
    r, u, f = _axes()
    d = r * right + u * up + f * away + Vector((x, y, z))
    for o in _tops(pattern):
        o['cc_move'] = list(Vector(o.get('cc_move', (0, 0, 0))) + d)
        _apply(o)


def turn(pattern, x=0, y=0, z=0):
    """Rotate in degrees around the world axes, on the object's own middle."""
    for o in _tops(pattern):
        m = Euler([math.radians(a) for a in (x, y, z)]).to_matrix() @ Euler(o.get('cc_turn', (0, 0, 0))).to_matrix()
        o['cc_turn'] = list(m.to_euler())
        _apply(o)


def resize(pattern, factor):
    """1.5 is half again as big, 0.5 is half the size."""
    for o in _tops(pattern):
        o['cc_size'] = o.get('cc_size', 1.0) * factor
        _apply(o)


def camera(right=0, up=0, forward=0, pan=0, tilt=0, zoom=1.0, name=None):
    """Move the camera in metres, turn it in degrees (pan > 0 looks right, tilt > 0 looks up), zoom > 1 is closer."""
    cam = find(name)[0] if name else bpy.context.scene.camera
    r, u, f = _axes()
    cam['cc_move'] = list(Vector(cam.get('cc_move', (0, 0, 0))) + r * right + u * up + f * forward)
    m = Matrix.Rotation(math.radians(tilt), 3, r) @ Matrix.Rotation(math.radians(-pan), 3, 'Z')
    cam['cc_turn'] = list((m @ Euler(cam.get('cc_turn', (0, 0, 0))).to_matrix()).to_euler())
    _apply(cam)
    if zoom != 1.0:
        d = cam.data
        d['cc_zoom'] = d.get('cc_zoom', 1.0) * zoom
        curves = [c for c in _curves(d) if c.data_path == 'lens']
        if curves:
            _rebuild(d)
        else:
            if 'cc_lens' not in d:
                d['cc_lens'] = d.lens
            d.lens = d['cc_lens'] * d['cc_zoom']


# ---- time -----------------------------------------------------------------------------------

def _curves(owner):
    ad = owner.animation_data
    if not ad or not ad.action:
        return []
    out = []
    for layer in ad.action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                if bag.slot == ad.action_slot:
                    out += list(bag.fcurves)
    return out


def _rebuild(owner):
    """Write the keyframes again from the stored originals with the current speed, delay and gain."""
    curves = _curves(owner)
    if 'cc_keys' not in owner:
        owner['cc_keys'] = json.dumps([[c.data_path, c.array_index, [[*k.co, *k.handle_left, *k.handle_right] for k in c.keyframe_points]] for c in curves])
    keys = {(p, i): k for p, i, k in json.loads(owner['cc_keys'])}
    speed, delay = owner.get('cc_speed', 1.0), owner.get('cc_delay', 0.0)
    start = min((k[0][0] for k in keys.values() if k), default=0)
    for c in curves:
        old = keys.get((c.data_path, c.array_index))
        if not old or len(old) != len(c.keyframe_points):
            continue
        gain = owner.get('cc_gain', 1.0) if c.data_path in {'energy'} else owner.get('cc_zoom', 1.0) if c.data_path == 'lens' else 1.0
        for k, v in zip(c.keyframe_points, old):
            t = [start + (a - start) / speed + delay for a in v[::2]]
            k.co, k.handle_left, k.handle_right = [(t[i], v[i * 2 + 1] * gain) for i in range(3)]
        c.update()


def _timed(o):
    owners = [o, o.data] if o.data else [o]
    owners += [s.material.node_tree for s in o.material_slots if s.material and s.material.node_tree and o.type == 'MESH']
    return [w for w in owners if _curves(w)]


def retime(pattern, speed=1.0, delay=0):
    """Change the timing of animated objects: speed 2 is twice as fast, delay is in frames (negative is earlier)."""
    todo = []
    for o in find(pattern):
        todo += [w for w in _timed(o) if w not in todo]
    if not todo:
        raise ValueError(f'{pattern!r} has no keyframes to retime')
    for w in todo:
        w['cc_speed'] = w.get('cc_speed', 1.0) * speed
        w['cc_delay'] = w.get('cc_delay', 0.0) + delay
        _rebuild(w)


# ---- light and colour -----------------------------------------------------------------------

def _materials(pattern):
    pats = [pattern] if isinstance(pattern, str) else list(pattern)
    hit = [m for m in bpy.data.materials if m.node_tree and any(fnmatch.fnmatchcase(m.name.lower(), p.lower()) for p in pats)]
    if not hit:
        for o in find(pattern):
            hit += [s.material for s in o.material_slots if s.material and s.material.node_tree and s.material not in hit]
    return hit


def _emitters(mat):
    for n in mat.node_tree.nodes:
        if n.type == 'EMISSION':
            yield n, n.inputs['Strength'], n.inputs['Color']
        elif n.type == 'BSDF_PRINCIPLED' and (n.inputs['Emission Strength'].is_linked or n.inputs['Emission Strength'].default_value > 0):
            yield n, n.inputs['Emission Strength'], n.inputs['Emission Color']


def glow(pattern, factor):
    """Brightness of a glowing material, or of the materials of an object: 2 is twice as bright."""
    done = 0
    for m in _materials(pattern):
        for n, power, _ in list(_emitters(m)):
            done += 1
            if power.is_linked:
                src = power.links[0].from_node
                if src.name.startswith('CC_Gain'):
                    src.inputs[1].default_value *= factor
                    continue
                out = power.links[0].from_socket
                g = m.node_tree.nodes.new('ShaderNodeMath')
                g.name, g.operation = 'CC_Gain', 'MULTIPLY'
                g.inputs[1].default_value = factor
                m.node_tree.links.new(out, g.inputs[0])
                m.node_tree.links.new(g.outputs[0], power)
            else:
                if 'cc_power' not in n:
                    n['cc_power'] = power.default_value
                power.default_value *= factor
    if not done:
        raise ValueError(f'{pattern!r} does not glow')


def colour(pattern, r, g, b):
    """Colour of a glowing material (0 to 1 each), or the base colour when it does not glow."""
    for m in _materials(pattern):
        socks = [(n, c) for n, _, c in _emitters(m)] or [(n, n.inputs['Base Color']) for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED']
        for n, c in socks:
            if 'cc_colour' not in n:
                link = c.links[0] if c.is_linked else None
                n['cc_colour'] = json.dumps([c.name, list(c.default_value), link and [link.from_node.name, link.from_socket.name]])
            if c.is_linked:
                m.node_tree.links.remove(c.links[0])
            c.default_value = (r, g, b, 1)
        m.diffuse_color = (r, g, b, 1)


def light(pattern, factor):
    """Power of lamp objects: 2 is twice as bright."""
    obs = [o for o in find(pattern) if o.type == 'LIGHT']
    if not obs:
        raise ValueError(f'{pattern!r} is not a light')
    for d in {o.data for o in obs}:
        if any(c.data_path == 'energy' for c in _curves(d)):
            d['cc_gain'] = d.get('cc_gain', 1.0) * factor
            _rebuild(d)
        else:
            if 'cc_energy' not in d:
                d['cc_energy'] = d.energy
            d.energy *= factor


def thickness(pattern, factor):
    """Thickness of beams and other curves."""
    obs = [o for o in find(pattern) if o.type == 'CURVE']
    if not obs:
        raise ValueError(f'{pattern!r} is not a curve')
    for d in {o.data for o in obs}:
        if 'cc_bevel' not in d:
            d['cc_bevel'] = d.bevel_depth
        d.bevel_depth *= factor


def shot(name):
    """Look through another camera, by name. In files with two shots it also goes to that shot's first frame."""
    cam = find(name)[0]
    sc = bpy.context.scene
    marks = [m for m in sc.timeline_markers if m.camera == cam]
    if marks:
        sc.frame_set(marks[0].frame)
    sc.camera = cam


def reset(pattern='*'):
    """Bring the original position, size, timing, light and colour back."""
    mats = []
    for o in find(pattern):
        if any(k in o for k in ('cc_move', 'cc_turn', 'cc_size')):
            for k in ('cc_move', 'cc_turn', 'cc_size'):
                o.pop(k, None)
            _apply(o)
        owners = _timed(o)
        if o.data and o.data not in owners:
            owners.append(o.data)
        for w in owners:
            if 'cc_keys' in w:
                for k in ('cc_speed', 'cc_delay', 'cc_gain', 'cc_zoom'):
                    w.pop(k, None)
                _rebuild(w)
                w.pop('cc_keys', None)
            for k, attr in (('cc_lens', 'lens'), ('cc_energy', 'energy'), ('cc_bevel', 'bevel_depth')):
                if k in w:
                    setattr(w, attr, w.pop(k))
            w.pop('cc_zoom', None)
        mats += [s.material for s in o.material_slots if s.material and s.material.node_tree and s.material not in mats]
    for m in mats:
        t = m.node_tree
        for g in [n for n in t.nodes if n.name.startswith('CC_Gain')]:
            src = g.inputs[0].links[0].from_socket
            for l in list(g.outputs[0].links):
                t.links.new(src, l.to_socket)
            t.nodes.remove(g)
        for n in t.nodes:
            if 'cc_power' in n:
                n.inputs['Strength' if n.type == 'EMISSION' else 'Emission Strength'].default_value = n.pop('cc_power')
            if 'cc_colour' in n:
                name, val, link = json.loads(n.pop('cc_colour'))
                n.inputs[name].default_value = val
                if link:
                    t.links.new(t.nodes[link[0]].outputs[link[1]], n.inputs[name])


API = {f.__name__: f for f in (find, move, turn, resize, camera, retime, glow, colour, light, thickness, shot, reset)}
