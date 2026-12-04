from __future__ import unicode_literals

from contextlib import contextmanager
import sys
import types
import unittest


module_names = ('BigWorld', 'GUI', 'Keys', 'constants', 'gui', 'gui.ua_mod_manager', 'gui.ua_mod_manager.manager',
                'gui.ua_mod_manager.bindings', 'gui.ua_bui', 'gui.ua_bui.battle')
original_modules = {name: sys.modules.get(name) for name in module_names}
try:
    for name in module_names:
        sys.modules[name] = types.ModuleType(str(name))
    sys.modules['Keys'].KEY_LEFTMOUSE = 1
    sys.modules['Keys'].KEY_RIGHTMOUSE = 2
    sys.modules['Keys'].KEY_ESCAPE = 3
    sys.modules['Keys'].KEY_LSHIFT = 42
    sys.modules['Keys'].KEY_RSHIFT = 54
    sys.modules['BigWorld'].isKeyDown = lambda key: False
    sys.modules['gui.ua_mod_manager.manager'].read_json = lambda path: {}
    sys.modules['gui.ua_mod_manager.manager'].write_json = lambda path, state: None
    sys.modules['gui.ua_mod_manager.bindings'].binding_for = lambda identifier, fallback: fallback
    sys.modules['constants'].ARENA_BONUS_TYPE = type(str('Modes'), (), dict(
        REGULAR=1, TRAINING=2, EPIC_RANDOM=24, EVENT_RANDOM=33, COMP7=43, FORT_RUSH=154))

    from . import battle
    from . import layout
    from . import modes
    from . import overlay
    from . import rating
    sys.modules['gui.ua_bui'] = sys.modules[__package__]
    sys.modules['gui.ua_bui.battle'] = battle
    from . import entry
finally:
    for name, module in original_modules.items():
        if module is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = module


class Bounds(object):
    def __init__(self, x, y, width, height):
        self.x, self.y, self.width, self.height = x, y, width, height


class Clip(object):
    def __init__(self, parent=None, x=0, y=0, width=0, height=0):
        self.parent = parent
        self.x, self.y = x, y
        self.scaleX = self.scaleY = 1.0
        self.visible = True
        self.alpha = 1.0
        self.scrollRect = None
        self.width, self.height = width, height
        self.children = []
        if parent is not None:
            parent.children.append(self)

    @property
    def numChildren(self):
        return len(self.children)

    def getChildAt(self, index):
        return self.children[index]

    def getChildByName(self, name):
        return next((child for child in self.children if getattr(child, 'name', None) == name), None)

    def getBounds(self, relative_to):
        x = y = 0.0
        width, height = self.width, self.height
        clip = self
        while clip is not relative_to:
            x = clip.x + x * clip.scaleX
            y = clip.y + y * clip.scaleY
            width *= clip.scaleX
            height *= clip.scaleY
            clip = clip.parent
        return Bounds(x, y, width, height)


class Page(object):
    _isBattleLoading = False
    _isInPostmortem = False

    def isGuiVisible(self):
        return True

    def as_getComponentsVisibilityS(self):
        return self.aliases


class KeyEvent(object):
    def __init__(self, key, down):
        self.key = key
        self.down = down

    def isMouseButton(self):
        return self.key in battle.MOUSE_BUTTONS

    def isKeyDown(self):
        return self.down


class BattleLayoutTest(unittest.TestCase):
    def setUp(self):
        self.hud = battle.BattleLayout(Page(), None)
        self.hud.stage = Clip()
        self.hud.screen = (1000.0, 800.0)
        self.hud.page.aliases = self.hud.native_visible

    def add(self, key, x=0, y=0, width=0, height=0, draw_clip=None):
        clip = Clip(self.hud.stage, x, y, width, height)
        self.hud.add_widget(key, clip, draw_clip)
        self.hud.native_visible.add(key)
        return clip

    def render(self):
        self.hud.bounds.clear()
        self.hud.hit_bounds.clear()
        self.hud.render_widgets(True)

    def test_stock_equipment_uses_the_display_list_instance(self):
        stage = self.hud.page.flashObject = self.hud.stage
        displayed = Clip(stage)
        displayed.name = 'consumablesPanel'
        stage.consumablesPanel = Clip()
        ghost = type(str('Component'), (), {'flashObject': Clip()})()
        self.hud.page.components = {'consumablesPanel': ghost}
        self.hud.page.getComponent = self.hud.page.components.get
        self.hud.refresh_widgets()
        self.assertIs(self.hud.widgets['consumablesPanel'].clip, displayed)

    def test_docked_roster_hides_the_display_list_instance(self):
        panel = Clip(self.hud.stage)
        panel.name = 'playersPanel'
        panel.listLeft = Clip()
        left = Clip(panel)
        left.name = 'listLeft'
        right = Clip(panel)
        right.name = 'listRight'
        right.mouseEnabled = right.mouseChildren = True
        self.hud.native_visible.add('playersPanel')
        self.hud.state['top'] = ['enemies']
        self.hud.row_data = lambda: {'enemies': [(1, 'IS-4', 10, 'is-4', 1.0)]}
        shown = []
        self.hud.strips['enemies'].update = lambda rows, *args: shown.extend(rows)

        self.hud.render_layout()

        self.assertIs(self.hud.widgets['allies'].clip, left)
        self.assertEqual(0, right.alpha)
        self.assertFalse(right.mouseEnabled)
        self.assertFalse(right.mouseChildren)
        self.assertEqual(1, len(shown))
        self.hud.state['top'] = []
        self.hud.render_layout()
        self.assertEqual(1.0, right.alpha)
        self.assertTrue(right.mouseEnabled)
        self.assertTrue(right.mouseChildren)

    def test_spectator_equipment_uses_its_own_position_until_spectating_stops(self):
        clip = self.add('consumablesPanel', x=500, y=700)
        slot = Clip(clip, width=60, height=60)
        hit = Clip(slot, width=40, height=40)
        hit.name = 'hit'
        wanted = (120, 700, 40, 40)
        self.hud.state['elements']['consumablesPanel'] = {'slots': layout.normalize(wanted, self.hud.screen)}
        self.render()
        self.assertAlmostEqual(120, clip.x)
        self.hud.spectator_owns_panel = lambda key: key == 'consumablesPanel'
        self.render()
        self.assertAlmostEqual(500, clip.x)
        clip.x = 232
        self.render()
        self.assertAlmostEqual(232, clip.x)
        self.hud.spectator_owns_panel = lambda key: False
        self.render()
        self.assertAlmostEqual(120, clip.x)

    def test_invalid_flash_handle_is_dropped_without_skipping_other_widgets(self):
        dead = self.add('damagePanel', x=20, y=620, width=160, height=160)
        self.add('minimap', x=680, y=520, width=250, height=250)
        self.hud.state['elements']['damagePanel'] = {'normal': [.1, .6, .16, .2]}
        dead_widget = self.hud.widgets['damagePanel']
        dead_widget.apply = lambda *args: self.invalid_flash_value()
        self.hud.next_scan = 10
        self.render()
        self.assertNotIn('damagePanel', self.hud.widgets)
        self.assertIn('minimap', self.hud.bounds)
        self.assertEqual(0, self.hud.next_scan)
        self.hud.add_widget('damagePanel', Clip(dead.parent, 20, 620, 160, 160))
        self.render()
        self.assertIn('damagePanel', self.hud.bounds)

    def test_crop_restores_native_position_with_rounded_flash_coordinates(self):
        class QuantizedClip(Clip):
            def __setattr__(self, name, value):
                if name in ('x', 'y'):
                    value = round(value * 20) / 20.0
                super(QuantizedClip, self).__setattr__(name, value)

        clip = QuantizedClip(x=1643.05, y=721.85, width=490, height=490)
        clip.scaleX = 1.17347
        widget = battle.Widget(clip)
        native = widget.transform()
        for unused in range(3):
            widget.apply_crop((138, 138, 490, 490), (0.2086956, 0, 0, 0))
            self.assertNotEqual(native[:2], widget.transform()[:2])
            widget.clear_crop()
            self.assertEqual(native, widget.transform())

    @staticmethod
    def invalid_flash_value():
        raise AttributeError('PyGFxValue is no longer valid')

    def test_registered_hidden_contents_and_empty_labels_are_not_selectable(self):
        postmortem = self.add('postmortemPanel', width=1000, height=400)
        Clip(postmortem, width=200, height=200)
        sixth_sense = self.add('sixthSense', x=100, y=100, width=100, height=100)
        sixth_sense.currentFrame = 1
        ribbons = self.add('ribbonsPanel', x=400, y=200, width=400, height=400)
        hidden_parent = Clip(ribbons)
        hidden_parent.visible = 0
        Clip(hidden_parent, width=300, height=200)
        empty = Clip(ribbons, width=200, height=100)
        empty.text = '  '
        self.render()
        self.assertEqual(self.hud.bounds, {})

        sixth_sense.currentFrame = 2
        text = Clip(ribbons, x=40, y=30, width=45, height=24)
        text.text = '\u0428\u043a\u043e\u0434\u0430'
        self.render()
        self.assertEqual(self.hud.bounds['ribbonsPanel'], (440, 230, 45, 24))
        self.assertEqual(self.hud.pick((600, 350))[0], None)
        self.assertEqual(self.hud.pick((164, 164))[0], 'sixthSense')

    def test_minimap_recovers_after_native_move_and_respects_native_visibility(self):
        minimap = self.add('minimap', x=1200, y=600)
        mask = Clip(minimap, width=200, height=200)
        mask.visible = False
        self.hud.add_widget('minimap', minimap, mask)
        wanted = (730, 520, 270, 270)
        self.hud.state['elements']['minimap'] = {'normal': layout.normalize(wanted, self.hud.screen)}
        self.render()
        for actual, expected in zip(self.hud.bounds['minimap'], wanted):
            self.assertAlmostEqual(actual, expected)
        self.assertAlmostEqual(minimap.scaleX, 1.35)

        minimap.x, minimap.y = 1300, 550
        self.render()
        for actual, expected in zip(self.hud.bounds['minimap'], wanted):
            self.assertAlmostEqual(actual, expected)
        minimap.visible = False
        self.render()
        self.assertNotIn('minimap', self.hud.bounds)
        self.assertFalse(minimap.visible)

    def test_empty_chat_space_cannot_be_picked(self):
        chat = self.add('battleMessenger', y=250, width=325, height=390)
        hidden = Clip(chat, x=5, y=20, width=300, height=350)
        hidden.visible = False
        line = Clip(chat, x=8, y=367, width=95, height=17)
        line.text = 'Battle message'
        self.render()
        self.assertIsNone(self.hud.pick((155, 400))[0])
        self.assertEqual(self.hud.pick((50, 625))[0], 'battleMessenger')
        line.text = ''
        self.render()
        self.assertNotIn('battleMessenger', self.hud.bounds)

    def test_chat_remains_selectable_when_its_text_is_past_an_edge(self):
        chat = self.add('battleMessenger', y=250, width=325, height=390)
        line = Clip(chat, x=8, y=367, width=95, height=17)
        line.text = 'Battle message'
        self.hud.state['elements']['battleMessenger'] = {'normal': [-.26, .3, .325, .4875]}
        self.render()
        self.assertEqual(self.hud.pick((20, 400))[0], 'battleMessenger')

    def test_consumables_use_visible_slot_bounds_and_discard_old_container_preset(self):
        panel = self.add('consumablesPanel', x=350, y=650, width=430, height=310)
        slot = Clip(panel, x=10, y=120, width=50, height=200)
        hit = Clip(slot, y=0, width=50, height=60)
        hit.name = 'hit'
        empty = Clip(panel, x=300, y=120, width=55, height=200)
        hidden_hit = Clip(empty, width=55, height=65)
        hidden_hit.name = 'hit'
        empty.visible = False
        self.hud.state['elements']['consumablesPanel'] = {'normal': [0.1, 0.1, 0.44, 0.38]}
        self.render()
        self.assertEqual(self.hud.bounds['consumablesPanel'], (360, 770, 50, 60))
        self.assertIsNone(self.hud.pick((420, 705))[0])

    def test_moved_equipment_keeps_natural_slot_size_when_layout_grows(self):
        panel = self.add('consumablesPanel', x=350, y=700)
        for i in range(3):
            Clip(Clip(panel, x=50 * i), width=50, height=50).name = b'hit'
        self.render()
        original = self.hud.bounds['consumablesPanel']
        self.hud.drag = dict(key='consumablesPanel', mode='slots', rect=original, target=original,
                             grip=(0, 0), start=(400, 725))
        self.hud.update_drag((100, 525))
        self.hud.end_drag(True)
        saved = self.hud.preset('consumablesPanel', 'slots')
        self.assertEqual(saved, [.05, .625, None, None])
        self.assertTrue(layout.valid_preset('consumablesPanel', saved))
        self.render()
        for i in range(3, 7):
            Clip(Clip(panel, x=50 * i), width=50, height=50).name = b'hit'
        self.render()
        self.assertEqual(self.hud.bounds['consumablesPanel'], (50, 500, 350, 50))
        self.assertEqual((panel.scaleX, panel.scaleY), (1, 1))

    def test_legacy_equipment_layout_preserves_position_and_recovers_slot_proportions(self):
        panel = self.add('consumablesPanel', x=350, y=700)
        for i in range(7):
            Clip(Clip(panel, x=50 * i), width=50, height=50).name = b'hit'
        self.hud.state['elements']['consumablesPanel'] = {'slots': [.05, .625, .15, .0625]}
        self.render()
        self.assertEqual(self.hud.bounds['consumablesPanel'], (50, 500, 350, 50))
        self.assertEqual((panel.scaleX, panel.scaleY), (1, 1))

    def test_rating_hit_rect_excludes_the_gameface_viewport(self):
        self.hud.page._isInPostmortem = True
        panel = self.add('postmortemInfoPage', y=600, width=1000, height=200)
        self.hud.native_visible.clear()
        previous = rating._rect
        try:
            rating.receive(dict(x=.35, y=.7, width=.3, height=.3))
            self.render()
            self.assertEqual(self.hud.bounds['postmortemInfoPage'], (350, 740, 300, 60))
            self.assertIsNone(self.hud.pick((50, 650))[0])
            self.assertEqual(self.hud.pick((500, 760))[0], 'postmortemInfoPage')
            panel.visible = False
            self.render()
            self.assertNotIn('postmortemInfoPage', self.hud.bounds)
        finally:
            rating._rect = previous

    def test_equipment_ownership_works_without_spectator_or_with_an_older_build(self):
        name = 'gui.mods.mod_spectator_teammate_hud'
        previous = sys.modules.pop(name, None)
        try:
            self.assertFalse(entry.spectator_owns_panel('consumablesPanel'))
            spectator = sys.modules[name] = types.ModuleType(str(name))
            self.assertFalse(entry.spectator_owns_panel('consumablesPanel'))
            spectator.owns_equipment_layout = lambda: True
            self.assertTrue(entry.spectator_owns_panel('consumablesPanel'))
            self.assertFalse(entry.spectator_owns_panel('situationIndicators'))
            spectator.owns_panel_layout = lambda key: key == 'situationIndicators'
            self.assertFalse(entry.spectator_owns_panel('consumablesPanel'))
            self.assertTrue(entry.spectator_owns_panel('situationIndicators'))
        finally:
            sys.modules.pop(name, None)
            if previous is not None:
                sys.modules[name] = previous

    def test_distant_transient_children_do_not_make_a_fullscreen_target(self):
        ribbon = self.add('ribbonsPanel')
        Clip(ribbon, x=8, y=10, width=43, height=28)
        Clip(ribbon, x=920, y=740, width=67, height=39)
        self.render()
        self.assertNotIn('ribbonsPanel', self.hud.bounds)

    def test_reset_actions_keep_unrelated_layout_and_have_two_categories(self):
        read, write = layout.read_json, layout.write_json
        data = {'elements': {'minimap': {'normal': [0.75, 0.7, 0.25, 0.3]},
                             'sixthSense': {'normal': [0.4, 0.1, 0.1, 0.1]}},
                'top': ['enemies']}
        written = {}
        layout.read_json = lambda path: data
        layout.write_json = lambda path, state: written.update(state)
        try:
            fields = layout.actions('test-layout.json')
            self.assertEqual(len([field for field in fields if field['kind'] == 'section']), 2)
            self.assertTrue(next(field for field in fields if field.get('key') == 'allies')['disabled'])
            self.assertFalse(next(field for field in fields if field.get('key') == 'minimap')['disabled'])
            layout.reset('minimap', 'test-layout.json')
            self.assertEqual(written['top'], ['enemies'])
            self.assertEqual(set(written['elements']), {'sixthSense'})
            layout.reset('*', 'test-layout.json')
            self.assertEqual(written, {'elements': {}, 'top': []})
        finally:
            layout.read_json, layout.write_json = read, write

    def test_oversized_legacy_postmortem_preset_is_ignored_and_visible_edges_resize(self):
        read = layout.read_json
        layout.read_json = lambda path: {'elements': {
            'postmortemPanel': {'normal': [0, 0.3263889, 1.0, 0.6736111]},
            'minimap': {'normal': [0.75, 0.75, 0.25, 0.25]},
        }}
        try:
            self.hud.state = layout.load()
        finally:
            layout.read_json = read
        self.assertEqual(self.hud.state['elements']['postmortemPanel'], {})
        self.assertIn('normal', self.hud.state['elements']['minimap'])
        self.hud.page._isInPostmortem = True
        panel = self.add('postmortemPanel', x=350, y=550)
        Clip(panel, width=100, height=25)
        Clip(panel, x=190, y=25, width=110, height=25)
        self.render()
        key, rect, grip = self.hud.pick((620, 550))
        self.assertEqual((key, rect, grip), ('postmortemPanel', (350, 550, 300, 50), (0, -1)))
        self.hud.drag = dict(key=key, mode='normal', rect=rect, target=rect, grip=grip, start=(620, 550))
        self.hud.update_drag((620, 0))
        self.assertEqual(self.hud.drag['target'], (350, 264, 300, 336))

    def test_battle_allowlist_rejects_events_even_on_the_same_page(self):
        self.assertEqual(modes.SUPPORTED_MODES, set((1, 2, 24)))
        player = type(str('Player'), (), {})()
        modes.BigWorld.player = lambda: player
        for bonus_type in (None, 0, 33, 43, 154, 999):
            player.arenaBonusType = bonus_type
            self.assertFalse(modes.is_supported_battle())
            self.assertEqual('original', entry.populate(lambda page: 'original', self.hud.page))
            self.assertIsNone(entry._session)
        player.arenaBonusType = 1
        self.assertTrue(modes.is_supported_battle())

    def test_roster_right_click_is_consumed_before_native_gui_only_in_edit_mode(self):
        calls = []
        editor = self.hud.editor
        editor.open_menu = lambda team, top, point, screen, anchor: calls.append((team, top))
        self.hud.bounds['allies'] = (0, 40, 200, 250)
        self.hud.bounds['debugPanel'] = (0, 40, 50, 100)
        self.hud.pointer = lambda: (15, 75)
        self.hud.render_layout = lambda: None
        self.hud.enter = lambda: setattr(self.hud, 'active', True)
        self.hud.can_edit = lambda: True
        self.hud.edit_key = 184
        held = set()
        battle.BigWorld.isKeyDown = held.__contains__
        entry.GUI.mcursor = lambda: type(str('Cursor'), (), {'inFocus': True})()

        def native(event):
            calls.append('native')
            return True

        entry._session = self.hud
        try:
            click = KeyEvent(battle.Keys.KEY_RIGHTMOUSE, True)
            release = KeyEvent(battle.Keys.KEY_RIGHTMOUSE, False)
            self.assertTrue(entry.gui_key_event(native, click))
            self.assertEqual(calls, ['native'])
            held.add(self.hud.edit_key)
            self.assertTrue(entry.gui_key_event(native, click))
            self.assertTrue(entry.gui_key_event(native, release))
            self.assertEqual(calls, ['native', ('allies', False)])
            self.hud.state['top'] = ['allies']
            self.hud.bounds['allies'] = (350, 20, 420, 60)
            self.hud.pointer = lambda: (525, 55)
            self.assertTrue(entry.gui_key_event(native, click))
            self.assertTrue(entry.gui_key_event(native, release))
            self.assertEqual(calls[-1], ('allies', True))
            self.assertEqual(calls.count('native'), 1)
        finally:
            entry._session = None

    def test_focused_edge_resizes_over_other_widget_and_stays_at_screen_edge(self):
        panel = self.add('damagePanel', x=800, y=600, width=200, height=200)
        self.add('debugPanel', x=780, y=670, width=80, height=60)
        self.render()
        self.hud.focus_key = 'damagePanel'
        self.hud.active = True
        self.hud.pointer = lambda: (806, 700)
        self.hud.bounds.clear()
        self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, True))
        self.assertEqual(self.hud.drag['grip'], (-1, 0))
        self.hud.pointer = lambda: (766, 700)
        self.hud.update_drag(self.hud.pointer())
        self.render()
        self.assertEqual(self.hud.bounds['damagePanel'], (760, 600, 240, 200))
        self.assertAlmostEqual(panel.scaleX, 1.2)
        self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, False))
        self.assertEqual(self.hud.state['elements']['damagePanel']['normal'], [0.76, 0.75, 0.24, 0.25])

    def test_side_roster_resize_preserves_proportions_and_opposite_corner(self):
        panel = self.add('allies', x=100, y=100)
        self.hud.native_visible.add('playersPanel')
        rows = Clip(panel, x=15, y=12, width=150, height=300)
        self.hud.add_widget('allies', panel, rows)
        self.render()
        original = self.hud.bounds['allies']
        self.hud.drag = dict(key='allies', mode='normal', rect=original, target=original,
                             grip=(1, 0), start=(265, 200))
        self.hud.update_drag((340, 200))
        self.render()
        self.assertEqual(self.hud.bounds['allies'], (115, 112, 225, 450))
        self.hud.end_drag(True)
        self.render()
        self.assertEqual(panel.scaleX, panel.scaleY)

    def test_offscreen_limits_preserve_visible_area_on_every_edge_and_at_corners(self):
        screen = self.hud.screen
        rect = (100, 100, 200, 100)
        for dx, dy, expected in ((-2000, 0, (-170, 100)), (2000, 0, (970, 100)),
                                 (0, -2000, (100, -85)), (0, 2000, (100, 785))):
            moved = layout.adjust(rect, (0, 0), dx, dy, screen, 24)
            self.assertEqual(moved, expected + rect[2:])
            self.assertEqual(layout.denormalize(layout.normalize(moved, screen), screen), moved)
        x, y, w, h = layout.adjust(rect, (0, 0), -2000, -2000, screen, 24)
        self.assertAlmostEqual((x + w) * (y + h), w * h * .15)
        self.assertGreater(w, 0)
        self.assertGreater(h, 0)

    def test_offscreen_widget_keeps_all_children_in_its_measured_region(self):
        panel = self.add('ribbonsPanel', x=200, y=100)
        Clip(panel, width=100, height=100)
        Clip(panel, x=100, width=100, height=100)
        self.hud.state['elements']['ribbonsPanel'] = {'normal': [-.17, .125, .2, .125]}
        for _ in range(3):
            self.render()
            self.assertEqual(self.hud.bounds['ribbonsPanel'], (-170, 100, 200, 100))
            self.assertEqual(self.hud.pick((10, 150))[0], 'ribbonsPanel')
        resized = layout.adjust(self.hud.bounds['ribbonsPanel'], (1, 0), -200, 0, self.hud.screen, 24)
        self.assertGreaterEqual((resized[0] + resized[2]) / resized[2], .15 - 1e-6)

    def test_reset_menu_restores_base_position_and_retains_size(self):
        panel = self.add('damagePanel', x=200, y=150, width=100, height=100)
        self.hud.state['elements'] = {'damagePanel': {'normal': [.5, .5, .2, .25]},
                                      'debugPanel': {'normal': [.2, .3, .2, .2]}}
        self.hud.active = True
        self.hud.pointer = lambda: (550, 450)
        with self.fake_menu_surfaces():
            self.click(battle.Keys.KEY_RIGHTMOUSE)
            x, y, w, h = self.hud.editor.menu_rect
            self.hud.pointer = lambda: (x + w / 2, y + h / 2)
            self.click(battle.Keys.KEY_LEFTMOUSE)
        self.hud.render_layout()
        self.assertEqual(self.hud.bounds['damagePanel'], (200, 150, 200, 200))
        preset = self.hud.preset('damagePanel', 'normal')
        self.assertEqual(preset, [None, None, .2, .25])
        self.assertTrue(layout.valid_preset('damagePanel', preset))
        self.assertEqual(self.hud.state['elements']['debugPanel']['normal'], [.2, .3, .2, .2])
        panel.x = 300
        self.hud.render_layout()
        self.assertEqual(self.hud.bounds['damagePanel'], (300, 150, 200, 200))

    def test_scaled_parent_preserves_widget_local_origin_when_position_is_reset(self):
        parent = Clip(self.hud.stage, x=50, y=20)
        parent.scaleX, parent.scaleY = 2, 1.5
        panel = Clip(parent, x=100, y=60)
        rows = Clip(panel, x=10, y=20, width=150, height=200)
        self.hud.add_widget('allies', panel, rows)
        self.hud.native_visible.add('playersPanel')
        self.hud.state['elements']['allies'] = {'normal': [.3, .25, .45, .5625]}
        self.render()
        self.assertEqual(self.hud.bounds['allies'], (300, 200, 450, 450))
        self.hud.reset_position('allies')
        self.render()
        self.assertEqual(self.hud.bounds['allies'], (270, 140, 450, 450))

    def test_reset_minimap_keeps_resized_and_cropped_panel_at_stock_corner(self):
        self.add('minimap', x=800, y=600, width=200, height=200)
        self.hud.state['elements']['minimap'] = {
            'normal': [.4, .3, .27, .3125],
            'normalCrop': [.2, 0, 0, 0],
        }
        self.render()
        self.hud.reset_position('minimap')
        for unused in range(3):
            self.render()
            self.assertEqual((730, 550, 270, 250), self.hud.full_bounds['minimap'])
            self.assertEqual((784, 550, 216, 250), self.hud.bounds['minimap'])

    def test_shift_drag_crops_without_changing_scale_and_can_restore_the_edge(self):
        panel = self.add('damagePanel', x=200, y=100, width=300, height=200)
        self.hud.active = True
        held, battle.BigWorld.isKeyDown = battle.BigWorld.isKeyDown, lambda key: key == battle.Keys.KEY_LSHIFT
        try:
            self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LSHIFT, True))
            self.hud.pointer = lambda: (200, 190)
            self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, True))
            self.hud.pointer = lambda: (290, 190)
            self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, False))
            self.hud.render_layout()
            self.assertEqual(self.hud.bounds['damagePanel'], (290, 100, 210, 200))
            self.assertEqual((panel.scaleX, panel.scaleY), (1, 1))
            self.assertEqual((panel.scrollRect.x, panel.scrollRect.width), (90, 210))
            self.assertTrue(layout.valid_crop(self.hud.preset('damagePanel', 'normalCrop')))
            self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, True))
            self.hud.pointer = lambda: (190, 190)
            self.hud.update_drag(self.hud.pointer())
            self.hud.end_drag(True)
            self.assertIsNone(panel.scrollRect)
            self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, False))
            self.hud.render_layout()
            self.assertEqual(self.hud.bounds['damagePanel'], (200, 100, 300, 200))
            self.hud.active = False
            self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LSHIFT, False))
        finally:
            battle.BigWorld.isKeyDown = held

    def test_mouse_event_shift_modifier_crops_the_team_list(self):
        panel = self.add('allies', x=40, y=100, width=200, height=300)
        self.hud.native_visible.add('playersPanel')
        self.hud.active = True
        self.hud.pointer = lambda: (240, 200)
        press = KeyEvent(battle.Keys.KEY_LEFTMOUSE, True)
        press.isShiftDown = lambda: True
        self.assertTrue(self.hud.input(press))
        self.hud.pointer = lambda: (200, 200)
        self.assertTrue(self.hud.input(KeyEvent(battle.Keys.KEY_LEFTMOUSE, False)))
        self.render()
        self.assertEqual((40, 100, 160, 300), self.hud.bounds['allies'])
        self.assertEqual((1, 1), (panel.scaleX, panel.scaleY))
        self.assertEqual([0, 0, .2, 0], self.hud.preset('allies', 'normalCrop'))

    def test_shift_pressed_after_grabbing_edge_starts_crop(self):
        panel = self.add('damagePanel', x=200, y=100, width=300, height=200)
        self.hud.active = True
        self.hud.pointer = lambda: (200, 190)
        self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, True)
        self.hud.handle_key(battle.Keys.KEY_LSHIFT, True)
        self.hud.pointer = lambda: (290, 190)
        self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, False)
        self.render()
        self.assertEqual((290, 100, 210, 200), self.hud.bounds['damagePanel'])
        self.assertEqual((1, 1), (panel.scaleX, panel.scaleY))

    def test_releasing_edit_key_commits_last_pointer_position(self):
        panel = self.add('damagePanel', x=200, y=100, width=300, height=200)
        self.hud.page.app = type(str('App'), (), {'leaveGuiControlMode': lambda *args: None})()
        self.hud.edit_key = 184
        self.hud.wants_alt = self.hud.active = True
        self.hud.pointer = lambda: (200, 190)
        self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, True)
        self.hud.pointer = lambda: (260, 190)
        self.assertTrue(self.hud.handle_key(184, False))
        self.render()
        self.assertEqual((260, 100, 240, 200), self.hud.bounds['damagePanel'])
        self.assertAlmostEqual(.8, panel.scaleX)
        self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, False))

    def start_position_drag(self):
        panel = self.add('damagePanel', x=200, y=100, width=300, height=200)
        self.hud.page.app = type(str('App'), (), {'leaveGuiControlMode': lambda *args: None})()
        self.hud.active = True
        self.hud.pointer = lambda: (350, 200)
        self.assertTrue(self.hud.handle_key(battle.Keys.KEY_LEFTMOUSE, True))
        self.assertEqual((0, 0), self.hud.drag['grip'])
        self.hud.pointer = lambda: (400, 240)
        self.hud.update_drag(self.hud.pointer())
        self.hud.render_layout()
        self.assertEqual((250, 140), (panel.x, panel.y))
        return panel

    @contextmanager
    def interrupted_frame(self, focused=True, editable=True, screen=(1000, 800)):
        cursor = type(str('Cursor'), (), {'inFocus': focused})()
        gui = types.ModuleType(b'GUI')
        gui.mcursor = lambda: cursor
        gui.screenResolution = lambda: screen
        world = types.ModuleType(b'BigWorld')
        world.time = lambda: 5.0
        world.isKeyDown = lambda key: key == battle.Keys.KEY_LEFTMOUSE
        self.hud.next_scan = float('inf')
        self.hud.can_edit = lambda: editable
        self.hud.editor.highlight = self.hud.editor.resize_cursor = lambda *args: None
        previous_gui, previous_world = battle.GUI, battle.BigWorld
        battle.GUI, battle.BigWorld = gui, world
        try:
            yield
        finally:
            battle.GUI, battle.BigWorld = previous_gui, previous_world

    def test_focus_loss_saves_the_displayed_position(self):
        panel = self.start_position_drag()
        with self.interrupted_frame(focused=False):
            self.hud.update()
        self.assertFalse(self.hud.active)
        self.assertEqual((250, 140), (panel.x, panel.y))
        self.assertEqual([.25, .175, .3, .25], self.hud.preset('damagePanel', 'normal'))

    def test_temporary_hud_block_saves_the_displayed_position(self):
        panel = self.start_position_drag()
        with self.interrupted_frame(editable=False):
            self.hud.update()
        self.assertFalse(self.hud.active)
        self.assertEqual((250, 140), (panel.x, panel.y))
        self.assertEqual([.25, .175, .3, .25], self.hud.preset('damagePanel', 'normal'))

    def test_screen_change_saves_the_position_at_the_previous_resolution(self):
        panel = self.start_position_drag()
        with self.interrupted_frame(screen=(1200, 960)):
            self.hud.update()
        self.assertIsNone(self.hud.drag)
        self.assertEqual([.25, .175, .3, .25], self.hud.preset('damagePanel', 'normal'))
        self.assertAlmostEqual(300.0, panel.x)
        self.assertAlmostEqual(168.0, panel.y)

    def test_escape_cancels_an_unfinished_position_change(self):
        panel = self.start_position_drag()
        self.assertTrue(self.hud.handle_key(battle.Keys.KEY_ESCAPE, True))
        self.assertIsNone(self.hud.preset('damagePanel', 'normal'))
        self.assertEqual((200, 100), (panel.x, panel.y))

    def click(self, key):
        self.assertTrue(self.hud.handle_key(key, True))
        self.assertTrue(self.hud.handle_key(key, False))

    def test_resize_indicator_tracks_grip_and_stays_on_screen(self):
        created = []
        old_quad = overlay.quad

        def quad(texture, depth):
            surface = Clip()
            surface.component = surface
            surface.close = lambda: setattr(surface, 'closed', True)
            surface.place = lambda rect, screen: setattr(surface, 'rect', rect)
            created.append((texture, surface))
            return surface

        overlay.quad = quad
        try:
            editor = self.hud.editor
            editor.resize_cursor((-1, 1), (995, 795), self.hud.screen)
            name, icon = created[-1]
            self.assertTrue(name.endswith('resize_diagonal_up.png'))
            self.assertLess(icon.rect[0] + icon.rect[2], self.hud.screen[0])
            self.assertLess(icon.rect[1] + icon.rect[3], self.hud.screen[1])
            editor.resize_cursor((1, 0), (500, 500), self.hud.screen)
            self.assertTrue(icon.closed)
            name, icon = created[-1]
            self.assertTrue(name.endswith('resize_horizontal.png'))
            editor.resize_cursor((-1, 0), (420, 400), self.hud.screen)
            self.assertLess(icon.rect[0] + icon.rect[2], 420)
            editor.resize_cursor((0, 0), (500, 500), self.hud.screen)
            self.assertFalse(icon.visible)
            editor.close()
            self.assertTrue(icon.closed)
        finally:
            overlay.quad = old_quad

    @contextmanager
    def fake_menu_surfaces(self):
        textures = []
        original = overlay.quad

        def quad(texture, depth):
            textures.append(texture.rsplit('/', 1)[-1])
            surface = Clip()
            surface.place = lambda *args: None
            surface.close = lambda: None
            return surface

        overlay.quad = quad
        try:
            yield textures
        finally:
            overlay.quad = original

    def test_roster_menu_uses_drawn_labels_for_both_directions(self):
        with self.fake_menu_surfaces() as textures:
            editor = self.hud.editor
            editor.open_menu('allies', False, (20, 60), self.hud.screen, (0, 40, 200, 210))
            x, y, w, h = editor.menu_rect
            self.assertGreater(x, 200)
            self.assertTrue(editor.menu_hit((x + 4, y + 4)))
            editor.open_menu('enemies', False, (900, 60), self.hud.screen, (750, 40, 260, 210))
            x, _, w, _ = editor.menu_rect
            self.assertLess(x + w, 750)
            editor.open_menu('allies', True, (20, 60), self.hud.screen, (0, 49, 420, 40))
            self.assertGreater(editor.menu_rect[1], 89)
            self.assertEqual(editor.menu_hit((editor.menu_rect[0] + 4, editor.menu_rect[1] + 40)), 'reset')
            self.assertEqual(textures, ['menu_top.png', 'menu_reset.png', 'menu_top.png', 'menu_reset.png',
                                        'menu_side.png', 'menu_reset.png'])

    def test_roster_label_keeps_vehicle_identity_when_bitmap_lacks_glyphs(self):
        self.assertEqual(overlay.roster_name('\u0406\u0421-7'), 'IS-7')
        self.assertEqual(overlay.roster_name('\u0418\u0421-7'), 'IS-7')
        self.assertEqual(overlay.roster_name('\u041e\u0431. 907'), 'Ob. 907')
        self.assertEqual(overlay.roster_name('\u0160koda T 56'), 'Skoda T 56')

    def test_roster_health_resizes_and_unknown_or_dead_health_hides_fill(self):
        class Part(object):
            def __init__(self, text=''):
                self.component = self
                self.text = text
                self.width = .026
                self.visible = True

            def place(self, rect, screen, size=True):
                self.rect = rect

        make_quad, make_label = overlay.quad, overlay.label
        overlay.quad = lambda texture, depth, parent=None: Part()
        overlay.label = lambda text, depth, parent=None: Part(text)
        try:
            card = overlay.TankCard((7, 'Maus', 10, 'germany-G42_Maus', 1.0), 'allies')
            card.render((100, 50, 74, 36), self.hud.screen, .25)
            self.assertEqual(card.health.rect, (100, 50, 18.5, 36))
            self.assertTrue(card.health.visible)
            self.assertEqual(card.nameplate.text, 'Maus')
            self.assertEqual(card.level.text, 'X')
            card.render((100, 50, 74, 36), self.hud.screen, None)
            self.assertFalse(card.health.visible)
            card.render((100, 50, 74, 36), self.hud.screen, 0)
            self.assertFalse(card.health.visible)
            self.assertLess(card.nameplate.colour[3], 255)
        finally:
            overlay.quad, overlay.label = make_quad, make_label


if __name__ == '__main__':
    unittest.main()
