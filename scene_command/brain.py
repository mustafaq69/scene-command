"""Everything between the typed command and the scene: the summary that is sent, the call to
Claude Code, the check of the returned code and its execution."""
import ast
import builtins
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile

import bpy
import mathutils

from . import actions, texts

WIN = sys.platform == 'win32'

RULES = '''You control an open Blender scene for a person who types commands inside Blender, in Arabic or English, and watches the viewport change live. They are new to Blender.

Answer with one or two short sentences in the language given with the command that say what you changed (plain text, no markdown, no Blender jargon), then one ```python block. If the command is a question, or if you cannot tell what they mean, answer or ask in one sentence and leave the block out.

The code runs in the open file. These functions are already available, need no import, and are preferred over raw bpy because they keep the original animation and can be reset:
move(name, right=0, up=0, away=0, x=0, y=0, z=0)   metres; right/up/away as seen by the camera
turn(name, x=0, y=0, z=0)   degrees, around the object's middle
resize(name, factor)
camera(right=0, up=0, forward=0, pan=0, tilt=0, zoom=1.0)   the active camera, keeps its motion
retime(name, speed=1.0, delay=0)   speed 2 is twice as fast, delay in frames
glow(name, factor)   brightness of glowing materials, by material or object name
colour(name, r, g, b)   0 to 1
light(name, factor)   power of lamp objects
thickness(name, factor)   beams
shot(camera_name)   switch camera
reset(name='*')   back to the original
find(name)   list of objects
All names accept wildcards ("Beam_*") or lists. All changes add to what is already there.
For anything else use bpy, math, random or mathutils. The code must not touch files, the network, preferences, handlers or rendering, and must not use names that start with an underscore.

Pick amounts from the sizes and distances in the summary so that the change is clearly visible but not extreme. A move should be judged against the object's size and its distance to the camera. Never delete objects unless asked to.
Only change objects by names that are in the summary.
Words: كاميرا، لقطة = the camera. هذا، هاي = the selected object. A glow around a beam is often a second object with "Halo" in its name; change the two together.'''


# ---- Claude Code ----------------------------------------------------------------------------

def claude_path(custom=''):
    if custom and os.path.isfile(bpy.path.abspath(custom)):
        return bpy.path.abspath(custom)
    home = os.path.expanduser('~')
    exe = 'claude.exe' if WIN else 'claude'
    for p in (os.path.join(home, '.local', 'bin', exe),
              os.path.join(os.environ.get('LOCALAPPDATA', home), 'Microsoft', 'WinGet', 'Links', exe),
              os.path.join(os.environ.get('APPDATA', home), 'npm', 'claude.cmd'),
              '/opt/homebrew/bin/claude', '/usr/local/bin/claude'):
        if os.path.isfile(p):
            return p
    return shutil.which('claude') or ''


def clean_env(own_key):
    """With own_key off, an API key set on this computer is not passed on, so Claude Code uses the plan."""
    env = dict(os.environ)
    for k in ('PYTHONPATH', 'PYTHONHOME') + (() if own_key else ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')):
        env.pop(k, None)
    return env


def start(exe, args, own_key):
    folder = os.path.join(tempfile.gettempdir(), 'scene_command')
    os.makedirs(folder, exist_ok=True)
    kw = {'creationflags': subprocess.CREATE_NO_WINDOW} if WIN else {}
    p = subprocess.Popen([exe, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         cwd=folder, env=clean_env(own_key), **kw)
    return p


def ask_args(model):
    folder = os.path.join(tempfile.gettempdir(), 'scene_command')
    os.makedirs(folder, exist_ok=True)
    rules = os.path.join(folder, 'rules.txt')
    with open(rules, 'w', encoding='utf-8') as f:
        f.write(RULES)
    return ['-p', '--safe-mode', '--tools', '', '--strict-mcp-config', '--no-session-persistence',
            '--output-format', 'json', '--model', model, '--system-prompt-file', rules]


def read_answer(out, err):
    """-> (reply, code) or raises with a readable reason."""
    text = out.decode('utf-8', 'replace').strip()
    data = None
    for line in [text, *reversed(text.splitlines())]:
        try:
            data = json.loads(line)
            break
        except ValueError:
            pass
    if isinstance(data, list):
        data = next((d for d in reversed(data) if d.get('type') == 'result'), None)
    if not isinstance(data, dict) or 'result' not in data:
        raise RuntimeError((err.decode('utf-8', 'replace').strip() or text or 'no answer')[-400:])
    if data.get('is_error'):
        raise RuntimeError(str(data['result'])[:400])
    res = data['result'] or ''
    m = re.search(r'```(?:python|py)?\s*\n(.*?)```', res, re.S)
    return re.sub(r'```.*?```', '', res, flags=re.S).strip(), (m.group(1).strip() if m else '')


# ---- the summary ----------------------------------------------------------------------------

def _r(v):
    return '(' + ', '.join(f'{x:.4g}' for x in v) + ')'


def summary():
    sc = bpy.context.scene
    cam = sc.camera
    f = sc.frame_current
    L = [f'File: {os.path.basename(bpy.data.filepath) or "unsaved"}; {sc.render.fps} fps; frame {f}; range {sc.frame_start}-{sc.frame_end}; image {sc.render.resolution_x}x{sc.render.resolution_y}']
    marks = sorted((m for m in sc.timeline_markers if m.camera), key=lambda m: m.frame)
    if marks:
        L.append('Shots: ' + '; '.join(f'{m.camera.name} from frame {m.frame}' for m in marks))
    if cam:
        r, u, fw = actions._axes()
        L.append(f'Active camera: {cam.name} at {_r(cam.matrix_world.translation)}, lens {cam.data.lens:.0f} mm, looks along {_r(-cam.matrix_world.to_3x3().col[2])}, screen right is {_r(r)}')
    sel = [o.name for o in bpy.context.view_layer.objects if o.select_get()]
    L.append('Selected: ' + (', '.join(sel[:20]) or 'nothing'))
    from bpy_extras.object_utils import world_to_camera_view
    rows, seen, more = [], {}, {}
    for o in sc.objects:
        if o.type == 'CAMERA' and o != cam and not any(m.camera == o for m in marks):
            continue
        fam = re.sub(r'[-_. ]?-?\d+', '#', o.name)
        seen[fam] = seen.get(fam, 0) + 1
        if seen[fam] > 3 and not o.select_get():
            more[fam] = more.get(fam, 0) + 1
            continue
        c = o.matrix_world @ actions._centre(o)
        row = f'{o.name} | {o.type} | at {_r(c)}'
        if o.type in {'MESH', 'CURVE', 'FONT'}:
            row += f' | size {_r(o.dimensions)}'
        if cam and o != cam:
            v = world_to_camera_view(sc, cam, c)
            row += f' | {(c - cam.matrix_world.translation).length:.4g} m away' + (', in view' if 0 <= v.x <= 1 and 0 <= v.y <= 1 and v.z > 0 else '')
        keys = [k.co.x for w in actions._timed(o) for cu in actions._curves(w) for k in cu.keyframe_points]
        if keys:
            row += f' | animated {min(keys):.0f}-{max(keys):.0f}'
        if o.parent:
            row += f' | child of {o.parent.name}'
        if o.hide_viewport or o.hide_get():
            row += ' | hidden'
        rows.append(row)
    if len(rows) > 260:
        rows.sort(key=lambda s: ('in view' not in s, 'animated' not in s))
        L.append(f'({len(rows) - 260} more objects not listed)')
        rows = rows[:260]
    L.append('Objects:\n' + '\n'.join(rows))
    if more:
        L.append('More of the same kind: ' + ', '.join(f'{k} +{n}' for k, n in more.items()))
    L.append('Glowing materials: ' + ', '.join(m.name for m in bpy.data.materials if m.users and m.node_tree and any(True for _ in actions._emitters(m))))
    return '\n'.join(L)


def prompt(command, history, error='', lang='en'):
    t = ['<scene>', summary(), '</scene>']
    for h in history[-6:]:
        t.append(f'<earlier>\nPerson: {h["ask"]}\nYou: {h["reply"]}\n{h["code"]}\n{"(the person undid this)" if h.get("undone") else ""}</earlier>')
    t.append(f'<command>\n{command}\n</command>\nWrite your sentences in {texts.REPLY_IN[lang]}.')
    if error:
        t.append(f'Your previous code for this command failed and was undone. Fix it:\n{error}')
    return '\n'.join(t)


# ---- running the code -----------------------------------------------------------------------

MODULES = {'bpy', 'math', 'mathutils', 'random', 'bmesh', 'colorsys'}
OPS = {'object', 'mesh', 'curve', 'transform', 'anim', 'action', 'graph', 'node', 'material', 'marker', 'collection', 'pose', 'view3d', 'screen'}
BLOCKED = {'open', 'exec', 'eval', 'compile', 'input', 'breakpoint', 'globals', 'locals', 'vars', 'memoryview', 'help', 'exit', 'quit'}
NO_ATTR = {'libraries', 'texts', 'handlers', 'timers', 'driver_namespace', 'user_preferences', 'preferences', 'save_render', 'save', 'write',
           'filepath_raw', 'load', 'app', 'utils', 'types', 'msgbus', 'expression', 'as_module', 'path', 'render_frame_finish'}


def _root(node):
    while isinstance(node, ast.Attribute):
        node = node.value
    return node.id if isinstance(node, ast.Name) else ''


def check(code):
    """Refuses code that reaches for files, programs or settings. It catches mistakes, it is not a sandbox."""
    tree = ast.parse(code)
    ops = set()     # the "bpy.ops" of a direct call such as bpy.ops.object.shade_smooth()
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Attribute) and n.value.attr == 'ops':
            if _root(n) != 'bmesh' and n.attr not in OPS:
                raise PermissionError('ops.' + n.attr)
            ops.add(n.value)
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in n.names]
            whole = names if isinstance(n, ast.Import) else [n.module or '']
            for m in whole:
                # bpy.ops, bpy.app and the like are only reached through bpy, where they are checked
                if m.split('.')[0] not in MODULES or m.startswith('bpy.'):
                    raise PermissionError(f'import {m}')
            if any(p.startswith('_') or p in NO_ATTR or p in {'ops', '*'} for a in names for p in a.split('.')):
                raise PermissionError('import ' + ', '.join(names))
        if isinstance(n, ast.MatchClass):
            raise PermissionError('match')
        if isinstance(n, ast.Name) and (n.id in BLOCKED or n.id.startswith('_')):
            raise PermissionError(n.id)
        if isinstance(n, ast.Attribute):
            if n.attr.startswith('_') or n.attr in NO_ATTR or n.attr == 'ops' and n not in ops:
                raise PermissionError(n.attr)
    return compile(tree, '<claude>', 'exec')


def _import(name, g=None, l=None, fromlist=(), level=0):
    if name.split('.')[0] not in MODULES:
        raise PermissionError('import ' + name)
    return __import__(name, g, l, fromlist, level)


def _named(fn):
    def inner(o, name, *a):
        if not isinstance(name, str) or name.startswith('_') or name in NO_ATTR or name == 'ops':
            raise PermissionError(str(name))
        return fn(o, name, *a)
    return inner


def run(code):
    prog = check(code)
    safe = {k: v for k, v in vars(builtins).items() if k not in BLOCKED and not k.startswith('_')}
    safe.update(__import__=_import, getattr=_named(getattr), setattr=_named(setattr), hasattr=_named(hasattr), delattr=_named(delattr))
    env = {'__builtins__': safe, '__name__': 'claude', 'bpy': bpy, 'math': math, 'random': random, 'mathutils': mathutils,
           'Vector': mathutils.Vector, **actions.API}
    exec(prog, env)
    bpy.context.view_layer.update()
