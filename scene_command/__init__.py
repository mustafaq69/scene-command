import subprocess
import threading
import time
import traceback

import blf
import bpy
import gpu
from bpy.app.handlers import persistent
from gpu_extras.batch import batch_for_shader

from . import actions, arabic, brain, editor, texts

ar = arabic.show


class State:
    """Lives outside the file, so that undo never touches the conversation."""
    history = []        # {ask, reply, code, ok, undone}
    status = ''
    error = ''
    job = None          # {proc, out, ask, tries, began}
    typing = False
    edit = editor.Editor()
    bars = {}           # where the bar was last drawn, for the mouse: region -> {box, rows, top, step}
    drag = None         # the region in which the mouse is selecting
    link = None         # None unknown, 'no_claude', 'no_login', 'ok'
    link_job = None


S = State()


def prefs():
    return bpy.context.preferences.addons[__package__].preferences


def t(key):
    return texts.T[prefs().language][key]


def redraw():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def view():
    """A context override for the 3D view, also from a timer."""
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                return dict(window=w, area=a, region=next(r for r in a.regions if r.type == 'WINDOW'))
    return {}


# ---- talking to Claude ----------------------------------------------------------------------

def spawn(args, text=''):
    exe = brain.claude_path(prefs().path)
    if not exe:
        S.link = 'no_claude'
        return None
    try:
        job = {'proc': brain.start(exe, args, prefs().own_key), 'out': None}
    except OSError as e:
        S.link, S.error = 'no_claude', str(e)
        return None

    slow = t('slow')

    def wait():
        try:
            job['out'] = job['proc'].communicate(text.encode('utf-8'), timeout=180)
        except subprocess.TimeoutExpired:
            job['proc'].kill()
            job['out'] = (b'', slow.encode())
        except Exception as e:
            job['out'] = (b'', str(e).encode())
    threading.Thread(target=wait, daemon=True).start()
    return job


def send(ask, error='', tries=0):
    job = spawn(brain.ask_args(prefs().model), brain.prompt(ask, [h for h in S.history if h['ok']], error, prefs().language))
    if not job:
        S.error = S.error or t('no_program')
        return
    job.update(ask=ask, tries=tries, began=time.time())
    S.job, S.error = job, ''
    if not bpy.app.timers.is_registered(poll):
        bpy.app.timers.register(poll, first_interval=.2, persistent=True)


def poll():
    job = S.job
    if not job:
        return None
    if job['out'] is None:
        redraw()
        return .3
    S.job = None
    try:
        finish(job)
    except Exception as e:
        traceback.print_exc()
        S.error = str(e)
    redraw()
    return .2 if S.job else None


def finish(job):
    try:
        reply, code = brain.read_answer(*job['out'])
    except RuntimeError as e:
        S.error = str(e)
        if any(k in S.error.lower() for k in ('log in', 'login', 'authenticat', 'signed in', 'oauth')):
            S.link, S.error = 'no_login', t('sign_in')
        elif 'limit' in S.error.lower():
            S.error = t('limit') + S.error
        return
    S.link = 'ok'
    turn = dict(ask=job['ask'], reply=reply, code=code, ok=True, undone=False)
    if code:
        with bpy.context.temp_override(**view()):
            if bpy.context.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            frame = bpy.context.scene.frame_current
            bpy.ops.ed.undo_push(message='Before Claude')
            try:
                brain.run(code)
                bpy.context.scene['cc_step'] = len(S.history) + 1
                bpy.ops.ed.undo_push(message='Claude: ' + job['ask'][:40])
            except Exception as e:
                why = f'{code}\n{type(e).__name__}: {e}'
                print('Scene Command:', why)
                bpy.ops.ed.undo_push(message='Claude failed')
                bpy.ops.ed.undo()   # drop what the code did
                bpy.ops.ed.undo()   # drop the extra step, so that the next undo reaches a real change
                bpy.context.scene.frame_set(frame)
                if job['tries'] < 1:
                    send(job['ask'], why, job['tries'] + 1)
                    return
                turn.update(ok=False, reply=t('failed'))
    S.history.append(turn)


def check_link():
    if S.link_job:
        return
    S.link_job = spawn(['auth', 'status'])
    if S.link_job:
        bpy.app.timers.register(poll_link, first_interval=.3, persistent=True)


def poll_link():
    j = S.link_job
    if j and j['out'] is None:
        return .3
    S.link_job = None
    S.link = 'ok' if j and b'"loggedIn": true' in j['out'][0].replace(b'":true', b'": true') else 'no_login'
    redraw()


# ---- operators ------------------------------------------------------------------------------

class CC_OT_type(bpy.types.Operator):
    """Type a command for Claude. Enter sends, Esc closes"""
    bl_idname = 'scene_command.type'
    bl_label = 'Type a command'

    def invoke(self, context, event):
        if S.typing or context.area.type != 'VIEW_3D':
            return {'CANCELLED'}
        S.typing, S.drag = True, None
        S.edit.go(len(S.edit.text))
        context.window.cursor_modal_set('TEXT')
        context.window_manager.modal_handler_add(self)
        redraw()
        return {'RUNNING_MODAL'}

    def done(self, context, clear=True):
        S.typing, S.drag = False, None
        if clear:
            S.edit.set('')
        context.window.cursor_modal_restore()
        redraw()

    def modal(self, context, event):
        e = S.edit
        if event.type == 'LEFTMOUSE' and event.value == 'RELEASE':
            if S.drag:
                S.drag = None
                return {'RUNNING_MODAL'}
            return {'PASS_THROUGH'}
        if event.type == 'MOUSEMOVE' and S.drag:
            e.go(place(S.drag, event.mouse_x, event.mouse_y), keep=True)
            redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE' and event.value in {'PRESS', 'DOUBLE_CLICK'}:
            bar = bar_at(context, event.mouse_x, event.mouse_y)
            if bar:
                i = place(bar, event.mouse_x, event.mouse_y)
                if event.value == 'DOUBLE_CLICK':
                    e.select(*e.word_at(i))
                else:
                    S.drag = bar
                    e.go(i, keep=event.shift)
                redraw()
                return {'RUNNING_MODAL'}
        if event.type in {'LEFTMOUSE', 'RIGHTMOUSE'} and event.value == 'PRESS':
            self.done(context, clear=False)
            return {'FINISHED', 'PASS_THROUGH'}
        if event.type in {'MOUSEMOVE', 'INBETWEEN_MOUSEMOVE', 'MIDDLEMOUSE', 'WHEELUPMOUSE', 'WHEELDOWNMOUSE'} or event.type.startswith('TIMER'):
            return {'PASS_THROUGH'}
        if event.value != 'PRESS':
            return {'RUNNING_MODAL'}
        cmd = event.ctrl or event.oskey
        if event.type == 'ESC':
            self.done(context)
            return {'CANCELLED'}
        if event.type in {'RET', 'NUMPAD_ENTER'}:
            ask = e.text.strip()
            self.done(context)
            if ask and not S.job:
                send(ask)
            return {'FINISHED'}
        if event.type in {'BACK_SPACE', 'DEL'}:
            e.erase(-1 if event.type == 'BACK_SPACE' else 1, word=cmd)
        elif event.type in {'LEFT_ARROW', 'RIGHT_ARROW'}:
            # in Arabic the text runs to the left
            step = 1 if (event.type == 'RIGHT_ARROW') != bool(arabic.AR.search(e.text)) else -1
            if e.selected and not event.shift:
                e.go(e.span[step > 0])
            else:
                e.go(e.next_word(step) if cmd else e.pos + step, keep=event.shift)
        elif event.type in {'UP_ARROW', 'DOWN_ARROW'}:
            e.go(beside(-1 if event.type == 'UP_ARROW' else 1), keep=event.shift)
        elif event.type in {'HOME', 'END'}:
            e.go(0 if event.type == 'HOME' else len(e.text), keep=event.shift)
        elif event.type == 'A' and cmd:
            e.select(0, len(e.text))
        elif event.type in {'C', 'X'} and cmd:
            if e.selected:
                context.window_manager.clipboard = e.selected
                if event.type == 'X':
                    e.insert('')
        elif event.type == 'V' and cmd:
            e.insert(' '.join(context.window_manager.clipboard.split()))
        elif event.unicode and event.unicode.isprintable() and not (event.ctrl and not event.alt):
            e.insert(event.unicode)
        redraw()
        return {'RUNNING_MODAL'}


def bar_at(context, x, y):
    """The drawn bar under the mouse, in window coordinates."""
    for a in context.window.screen.areas:
        if a.type != 'VIEW_3D':
            continue
        for r in a.regions:
            b = S.bars.get(r.as_pointer()) if r.type == 'WINDOW' else None
            if b and b['box'][0] <= x - r.x <= b['box'][2] and b['box'][1] <= y - r.y <= b['box'][3]:
                return dict(b, x=r.x, y=r.y)
    return None


def place(bar, x, y):
    return editor.hit(bar['rows'], int((bar['top'] - (y - bar['y'])) // bar['step']), x - bar['x'])


def beside(step):
    """The place one line up or down from the cursor."""
    rows = next((b['rows'] for b in S.bars.values()), None)
    if not rows:
        return S.edit.pos
    n = editor.line_of(rows, S.edit.pos)
    if not 0 <= n + step < len(rows):
        return 0 if step < 0 else len(S.edit.text)
    return editor.hit(rows, n + step, rows[n].caret(S.edit.pos))


class CC_OT_send(bpy.types.Operator):
    """Send this command to Claude"""
    bl_idname = 'scene_command.send'
    bl_label = 'Send'
    text: bpy.props.StringProperty()

    def execute(self, context):
        if S.job or not self.text.strip():
            return {'CANCELLED'}
        send(self.text.strip())
        return {'FINISHED'}


class CC_OT_cancel(bpy.types.Operator):
    """Stop waiting for Claude"""
    bl_idname = 'scene_command.cancel'
    bl_label = 'Stop'

    def execute(self, context):
        if S.job:
            job, S.job = S.job, None
            job['proc'].kill()
        return {'FINISHED'}


class CC_OT_undo(bpy.types.Operator):
    """Undo the last change that Claude made (same as Ctrl Z)"""
    bl_idname = 'scene_command.undo'
    bl_label = 'Undo'

    def execute(self, context):
        last = next((h for h in reversed(S.history) if h['ok'] and h['code'] and not h['undone']), None)
        if not last:
            self.report({'INFO'}, ar(t('nothing')))
            return {'CANCELLED'}
        bpy.app.timers.register(self.later, first_interval=.01, persistent=True)
        return {'FINISHED'}

    @staticmethod
    def later():
        with bpy.context.temp_override(**view()):
            step = bpy.context.scene.get('cc_step', 0)
            if bpy.ops.ed.undo.poll():
                bpy.ops.ed.undo()
            # work done by hand after the command is undone first, one step at a time
            if 0 < step <= len(S.history) and bpy.context.scene.get('cc_step', 0) != step:
                S.history[step - 1]['undone'] = True
        redraw()


class CC_OT_original(bpy.types.Operator):
    """Bring everything that Claude moved, resized, retimed or recoloured back to the original"""
    bl_idname = 'scene_command.original'
    bl_label = 'Back to the original'
    bl_options = {'REGISTER', 'UNDO'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        actions.reset('*')
        return {'FINISHED'}


class CC_OT_look(bpy.types.Operator):
    """Switch what the viewport shows"""
    bl_idname = 'scene_command.look'
    bl_label = 'View'
    what: bpy.props.StringProperty()

    def execute(self, context):
        sp = context.space_data
        if self.what == 'camera':
            sp.region_3d.view_perspective = 'PERSP' if sp.region_3d.view_perspective == 'CAMERA' else 'CAMERA'
        elif self.what == 'light':
            sh = sp.shading
            if sh.type == 'MATERIAL':
                sh.type = 'SOLID'
            else:
                sh.type = 'MATERIAL'
                sh.use_scene_lights = sh.use_scene_world = True
        elif self.what == 'play':
            bpy.ops.screen.animation_play()
        return {'FINISHED'}


class CC_OT_setup(bpy.types.Operator):
    """Connect this computer to your Claude account"""
    bl_idname = 'scene_command.setup'
    bl_label = 'Connect'
    step: bpy.props.StringProperty()

    def execute(self, context):
        if self.step == 'check':
            S.link = None
            check_link()
            return {'FINISHED'}
        if not brain.WIN:
            self.report({'INFO'}, 'Open a terminal and run: claude auth login' if self.step == 'login' else 'See code.claude.com/docs')
            return {'FINISHED'}
        if self.step == 'install':
            cmd = ['powershell', '-NoExit', '-ExecutionPolicy', 'Bypass', '-Command', 'irm https://claude.ai/install.ps1 | iex']
        else:
            cmd = [brain.claude_path(prefs().path), 'auth', 'login']
            if not cmd[0]:
                S.link = 'no_claude'
                return {'CANCELLED'}
        subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE, env=brain.clean_env(prefs().own_key))
        return {'FINISHED'}


# ---- the command bar over the viewport ------------------------------------------------------

def draw_bar():
    region = bpy.context.region
    if not (S.typing or S.job):
        S.bars.clear()
        return
    k = bpy.context.preferences.system.ui_scale
    pad, size, font = 14 * k, 19 * k, 0
    side = next((r.width for r in bpy.context.area.regions if r.type == 'UI' and r.width > 1), 0)
    x0, x1 = 60 * k, region.width - side - 20 * k
    y0 = 26 * k
    e = S.edit
    blf.size(font, size)
    if S.job:
        text = t('working') + '  ' + str(int(time.time() - S.job['began']))
        hint = S.job['ask'][:90]
    else:
        text, hint = e.text, t('hint')
    rows = editor.lines(text, max(20, int((x1 - x0) / size * 1.7)), lambda s: blf.dimensions(font, s)[0], x0 + pad, x1 - pad)
    if not text and prefs().language == 'ar':
        rows[0].x = x1 - pad
    step = size * 1.5
    h = pad * 2 + step * len(rows) + size * 1.1
    top = y0 + h - pad + size * .25     # upper edge of the first line
    if S.typing:
        S.bars[region.as_pointer()] = dict(box=(x0, y0, x1, y0 + h), rows=rows, top=top, step=step)
    shader = gpu.shader.from_builtin('UNIFORM_COLOR')

    def fill(a, b, c, d, col):
        shader.uniform_float('color', col)
        batch_for_shader(shader, 'TRI_FAN', {'pos': [(a, b), (c, b), (c, d), (a, d)]}).draw(shader)

    gpu.state.blend_set('ALPHA')
    fill(x0, y0, x1, y0 + h, (.07, .08, .1, .94))
    fill(x0, y0 + h - 3 * k, x1, y0 + h, (.85, .47, .34, 1))
    here = editor.line_of(rows, e.pos)
    for i, row in enumerate(rows):
        y = y0 + h - pad - size - i * step
        if S.typing:
            for a, b in row.marked(*e.span):
                fill(a, y - 6 * k, b, y + size + 2 * k, (.25, .42, .68, 1))
        blf.color(font, 1, 1, 1, 1)
        blf.position(font, row.x, y, 0)
        blf.draw(font, row.shown)
        if S.typing and i == here:
            cx = row.caret(e.pos)
            fill(cx - k, y - 4 * k, cx + k, y + size, (.95, .6, .45, 1))
    blf.size(font, 12.5 * k)
    blf.color(font, .72, .74, .78, 1)
    w = blf.dimensions(font, ar(hint))[0]
    blf.position(font, x1 - pad - w if arabic.AR.search(hint) else x0 + pad, y0 + pad * .8, 0)
    blf.draw(font, ar(hint))
    gpu.state.blend_set('NONE')


# ---- the panel ------------------------------------------------------------------------------

class CC_PT_panel(bpy.types.Panel):
    bl_label = 'Scene Command'
    bl_idname = 'CC_PT_panel'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Scene Command'

    def say(self, layout, text, width, icon='NONE'):
        col = layout.column(align=True)
        col.scale_y = .85
        for i, line in enumerate(arabic.wrap(text, width)):
            row = col.row()
            row.alignment = 'RIGHT' if arabic.AR.search(line) else 'LEFT'
            row.label(text=ar(line), icon=icon if not i else 'NONE')

    def draw(self, context):
        lay = self.layout
        width = max(18, int(context.region.width / context.preferences.system.ui_scale / 7.6))
        lay.row().prop(prefs(), 'language', expand=True)
        if S.link in {'no_claude', 'no_login'}:
            box = lay.box()
            self.say(box, t('connect'), width, 'LINKED')
            c = box.column()
            c.scale_y = 1.4
            if S.link == 'no_claude':
                c.operator('scene_command.setup', text=ar(t('install')), icon='IMPORT').step = 'install'
            else:
                c.operator('scene_command.setup', text=ar(t('login')), icon='USER').step = 'login'
            c.operator('scene_command.setup', text=ar(t('check')), icon='FILE_REFRESH').step = 'check'
        c = lay.column()
        c.scale_y = 1.8
        if S.job:
            c.operator('scene_command.cancel', text=ar(t('stop')), icon='CANCEL')
        else:
            c.operator('scene_command.type', text=ar(t('type')), icon='GREASEPENCIL')
        if S.error:
            self.say(lay.box(), S.error, width, 'ERROR')
        row = lay.row(align=True)
        row.scale_y = 1.3
        row.operator('scene_command.undo', text=ar(t('undo')), icon='LOOP_BACK')
        row.operator('scene_command.original', text=ar(t('original')), icon='FILE_REFRESH')
        row = lay.row(align=True)
        row.operator('scene_command.look', text=ar(t('camera')), icon='CAMERA_DATA').what = 'camera'
        row.operator('scene_command.look', text=ar(t('light')), icon='SHADING_TEXTURE').what = 'light'
        row.operator('scene_command.look', text=ar(t('play')), icon='PLAY').what = 'play'
        for h in reversed(S.history[-5:]):
            box = lay.box()
            self.say(box, h['ask'], width, 'USER')
            box.separator(type='LINE')
            self.say(box, (t('undone') if h['undone'] else '') + h['reply'], width)


class CC_Prefs(bpy.types.AddonPreferences):
    bl_idname = __package__
    model: bpy.props.EnumProperty(name='Model', default='sonnet', items=[
        ('haiku', 'Haiku', 'Fastest, uses the least of the plan'),
        ('sonnet', 'Sonnet', 'Good for most commands'),
        ('opus', 'Opus', 'For harder commands, slower and uses more of the plan')])
    language: bpy.props.EnumProperty(name='Language', default='en', items=[
        ('ar', ar('عربي'), 'Arabic buttons and replies'),
        ('en', 'English', 'English buttons and replies')])
    own_key: bpy.props.BoolProperty(name='Use the API key set on this computer', default=True,
                                    description='If ANTHROPIC_API_KEY is set, Claude Code bills that key. Turn off to use your Claude plan')
    path: bpy.props.StringProperty(name='Claude Code program', subtype='FILE_PATH', description='Leave empty to find it automatically')

    def draw(self, context):
        self.layout.prop(self, 'language')
        self.layout.prop(self, 'model')
        self.layout.prop(self, 'own_key')
        self.layout.prop(self, 'path')


@persistent
def new_file(*_):
    S.history.clear()
    S.error = ''


CLASSES = (CC_OT_type, CC_OT_send, CC_OT_cancel, CC_OT_undo, CC_OT_original, CC_OT_look, CC_OT_setup, CC_PT_panel, CC_Prefs)
HANDLE = None


def first_check():
    try:
        check_link()
    except Exception as e:
        print('Scene Command:', e)


def register():
    global HANDLE
    for c in CLASSES:
        bpy.utils.register_class(c)
    if not bpy.app.background:
        HANDLE = bpy.types.SpaceView3D.draw_handler_add(draw_bar, (), 'WINDOW', 'POST_PIXEL')
        bpy.app.timers.register(first_check, first_interval=1, persistent=True)
    bpy.app.handlers.load_post.append(new_file)


def unregister():
    global HANDLE
    if S.job:
        S.job['proc'].kill()
        S.job = None
    if HANDLE:
        bpy.types.SpaceView3D.draw_handler_remove(HANDLE, 'WINDOW')
        HANDLE = None
    if new_file in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(new_file)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
