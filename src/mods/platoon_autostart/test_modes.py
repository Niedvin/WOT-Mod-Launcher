import ast
import os
import sys
import types
import unittest


def load_functions(*names):
    source = os.path.join(os.path.dirname(__file__), 'mod_platoon_autostart.py')
    with open(source, 'rb') as handle:
        nodes = ast.parse(handle.read(), source).body
    selected = [node for node in nodes if isinstance(node, ast.FunctionDef) and node.name in names]
    namespace = {}
    exec compile(ast.Module(body=selected), source, 'exec') in namespace
    return namespace


class Entity(object):
    def __init__(self, queue, entity_type=None):
        self.queue = queue
        self.entity_type = entity_type

    def getQueueType(self):
        return self.queue

    def getEntityType(self):
        return self.entity_type


class SquadModesTest(unittest.TestCase):
    def test_lobby_queue_allowlist(self):
        namespace = load_functions('_allowed_squad_entity')
        namespace['QUEUE_TYPE'] = type('Queues', (), dict(RANDOMS=1, STRONGHOLD_UNITS=2))
        namespace['PREBATTLE_TYPE'] = type('Types', (), dict(TRAINING=3, STRONGHOLD=9))
        allowed = namespace['_allowed_squad_entity']
        self.assertTrue(allowed(Entity(1)))
        self.assertTrue(allowed(Entity(2)))
        self.assertTrue(allowed(Entity(None, 3)))
        self.assertFalse(allowed(Entity(8, 3)))
        self.assertFalse(allowed(Entity(40)))
        self.assertFalse(allowed(None))

    def test_event_windows_delegate_to_the_original_handlers(self):
        names = ('_hooked_MembersWindow_init', '_hooked_SelectionWindow_init',
                 '_hooked_MembersWindow_move', '_hooked_SquadMembersView_onLeavePlatoon')
        namespace = load_functions(*names)
        namespace['_is_in_hangar'] = lambda: False
        view = object()
        for name in names:
            original = name.replace('_hooked_', '_orig_')
            namespace[original] = lambda *args: args
        self.assertEqual(namespace[names[0]](view, 10), (view, 10))
        self.assertEqual(namespace[names[1]](view), (view,))
        self.assertEqual(namespace[names[2]](view, 20, 30), (view, 20, 30))
        self.assertEqual(namespace[names[3]](view), (view,))

    def test_battle_events_do_not_get_solo_features(self):
        namespace = load_functions('_battle_features_enabled')
        arena = type('Modes', (), dict(REGULAR=1, TRAINING=2, SORTIE_2=3, FORT_BATTLE_2=4))
        player = type('Player', (), {})()
        namespace.update(
            BigWorld=type('BigWorld', (), dict(player=staticmethod(lambda: player))),
            ARENA_BONUS_TYPE=arena,
            _CONFIG={'enabled': True},
        )
        allowed = namespace['_battle_features_enabled']
        for mode in (None, 188, 154, 45):
            player.arenaBonusType = mode
            self.assertFalse(allowed())
        player.arenaBonusType = 1
        self.assertTrue(allowed())
        namespace['_CONFIG']['enabled'] = False
        self.assertFalse(allowed())

    def test_event_visibility_and_clicks_use_stock_handlers(self):
        focus = '_hooked_SquadMembersView_onFocusChange'
        visible = '_hooked_PlatoonController_evaluateVisibility'
        namespace = load_functions(focus, visible)
        namespace['_is_in_hangar'] = lambda: False
        namespace['_squad_features_enabled'] = lambda: False
        namespace['_orig_SquadMembersView_onFocusChange'] = lambda view, data: data
        namespace['_orig_PlatoonController_evaluateVisibility'] = lambda view, toggleUI: toggleUI
        self.assertEqual(namespace[focus](object(), {'closeFriendList': True}), {'closeFriendList': True})
        self.assertTrue(namespace[visible](object(), True))

    def test_native_position_change_keeps_locked_window_and_saves_unlocked_window(self):
        name = '_hooked_MembersWindow_positionChanged'
        namespace = load_functions(name)
        moves = []
        config = {'fixed_window_pos': True}
        window = type('Window', (), {'isReady': True})()
        namespace.update(
            _orig_MembersWindow_positionChanged=lambda view, x, y: moves.append((x, y)),
            _CONFIG=config,
            _IS_SETTING_WINDOW_POS=False,
            _is_in_hangar=lambda: True,
            _apply_platoon_window_position=lambda view, is_create_btn: moves.append('anchored'),
            _window_scale=lambda: 2.0,
            _save_config_later=lambda: moves.append('save'),
        )
        namespace[name](window, 300, 400)
        self.assertEqual([(300, 400), 'anchored'], moves)
        config['fixed_window_pos'] = False
        namespace[name](window, 320, 460)
        self.assertEqual((160, 230), (config['window_pos_x'], config['window_pos_y']))
        self.assertEqual([(320, 460), 'save'], moves[-2:])
        namespace['_IS_SETTING_WINDOW_POS'] = True
        namespace[name](window, 350, 490)
        self.assertEqual((350, 490), moves[-1])
        self.assertEqual((160, 230), (config['window_pos_x'], config['window_pos_y']))

    def test_default_welcome_stays_above_the_carousel_filters(self):
        scope = load_functions('_apply_platoon_window_position', '_carousel_welcome_position')
        defaults = {'create_btn_pos_x': 26, 'create_btn_pos_y': 776}
        config = dict(defaults)
        moves = []
        window_class = type('SelectionWindow', (), {'move': lambda self, x, y: moves.append((x, y))})
        scope.update(SelectionWindow=window_class, _CONFIG=config, _DEFAULT_CONFIG=defaults,
                     _is_in_hangar=lambda: True, _refresh_config=lambda: None,
                     _window_scale=lambda: 1.25, LOG_CURRENT_EXCEPTION=lambda: self.fail(sys.exc_info()))
        apply_position = scope['_apply_platoon_window_position']
        window = window_class()

        for width, height, rows, expected in (
            (2560, 1440, 2, (48, 1027)),
            (2560, 1440, 1, (48, 1057)),
            (1920, 1080, 2, (48, 713)),
            (1366, 768, 1, (30, 517)),
        ):
            scope['_hangar_carousel_layout'] = lambda: (width, height, rows)
            apply_position(window, is_create_btn=True)
            self.assertEqual(expected, moves[-1])

        config.update(create_btn_pos_x=100, create_btn_pos_y=300)
        apply_position(window, is_create_btn=True)
        self.assertEqual((125, 375), moves[-1])
        apply_position(window, is_create_btn=False)
        self.assertEqual((32, 610), moves[-1])

    def test_solo_invite_capacity_uses_native_team_and_platoon(self):
        name = '_solo_platoon_is_full'
        scope = load_functions(name)
        self.calls = []
        player = type('Vehicle', (), {'team': 1, 'prebattleID': 55})()

        class Arena(object):
            count = 2
            def getPlayerVehicleID(self):
                return 6
            def getVehicleInfo(self, vehicle_id):
                return player
            def getVehiclesCountInPrebattle(inner, team, prebattle_id):
                self.calls.append((team, prebattle_id))
                return inner.count

        arena = Arena()
        self.assertFalse(scope[name](arena))
        arena.count = 3
        self.assertTrue(scope[name](arena))
        player.prebattleID = 0
        self.assertFalse(scope[name](arena))
        self.assertEqual([(1, 55), (1, 55)], self.calls)


class SquadVisibilityTest(unittest.TestCase):
    def setUp(self):
        self.modules = dict(sys.modules)
        self.layouts = type('Layouts', (), {'WELCOME': 1, 'MEMBER': 2})
        self.status = type('WindowStatus', (), {'LOADING': 1, 'LOADED': 2})
        for name in ('helpers', 'skeletons', 'skeletons.gui', 'skeletons.gui.game_control',
                     'gui', 'gui.impl', 'gui.impl.lobby', 'gui.impl.lobby.platoon',
                     'gui.impl.lobby.platoon.platoon_config', 'frameworks', 'frameworks.wulf'):
            module = sys.modules[name] = types.ModuleType(name)
            module.__path__ = []
        sys.modules['gui.impl.lobby.platoon.platoon_config'].EPlatoonLayout = self.layouts
        sys.modules['frameworks.wulf'].WindowStatus = self.status
        sys.modules['skeletons.gui.game_control'].IPlatoonController = object()

    def tearDown(self):
        for name in set(sys.modules) - set(self.modules):
            sys.modules.pop(name, None)
        sys.modules.update(self.modules)

    def test_welcome_position_tracks_only_the_open_window(self):
        scope = load_functions('_update_welcome_position')
        moves, scheduled = [], []
        window = type('Window', (), {'windowStatus': self.status.LOADING, 'isReady': False})()
        window.isHidden = lambda: False
        scope.update(_CONFIG={'fixed_window_pos': True}, _is_in_hangar=lambda: True,
                     _apply_platoon_window_position=lambda view, is_create_btn: moves.append(view),
                     _schedule_welcome_position_check=scheduled.append)
        check = scope['_update_welcome_position']

        check(window)
        self.assertEqual([window], scheduled)
        self.assertEqual([], moves)

        window.windowStatus, window.isReady = self.status.LOADED, True
        check(window)
        window.isHidden = lambda: True
        check(window)
        self.assertEqual([window, window], scheduled)
        self.assertEqual([window], moves)

    def check_window_load(self, in_platoon, target):
        namespace = load_functions('_update_visibility', '_squad_window_waiting')
        namespace.update(_CONFIG={'keep_window_open': True},
                         _get_sub_view_alias=lambda: 'hangar',
                         _is_any_hangar_state=lambda: True,
                         _is_in_hangar=lambda: True,
                         _squad_features_enabled=lambda: True,
                         _hangar_ui_busy_reason=lambda: None,
                         LOG_CURRENT_EXCEPTION=lambda: self.fail(str(sys.exc_info()[1])),
                         _USER_CLOSED_WINDOW=False,
                         _sync_solo_mode_to_views=lambda: None,
                         _UI_FREE_RETRIES=0, _HANGAR_WAIT_RETRIES=0,
                         _WINDOW_READY_RETRIES=0, _HANGAR_WAIT_MAX_RETRIES=12)
        window = type('Window', (), {'windowStatus': self.status.LOADING, 'isReady': False})()
        view = type('View', (), {'getParentWindow': lambda self: window})()
        shows, retries = [], []
        controller = type('Controller', (), {})()
        controller.isInPlatoon = lambda: in_platoon
        controller.isAnyPlatoonUIShown = lambda: bool(shows)
        controller._PlatoonController__getView = lambda layout: view if layout == target else None
        controller._PlatoonController__isViewProperPrbType = lambda value: value is view
        controller._PlatoonController__showWindow = shows.append
        controller.evaluateVisibility = lambda toggleUI: shows.append(target)
        sys.modules['helpers'].dependency = type('Dependency', (), {'instance': lambda self, kind: controller})()
        namespace['_schedule_visibility_check'] = retries.append
        namespace['BigWorld'] = type('World', (), {'callback': lambda *args: None})()
        update = namespace['_update_visibility']
        update()
        self.assertEqual([], shows)
        self.assertEqual(1, len(retries))
        window.windowStatus = self.status.LOADED
        update()
        self.assertEqual([], shows)
        window.isReady = True
        update()
        update()
        self.assertEqual([target], shows)

    def test_welcome_appears_once_the_game_finishes_loading_it(self):
        self.check_window_load(False, self.layouts.WELCOME)

    def test_members_window_is_retried_after_returning_to_hangar(self):
        self.check_window_load(True, self.layouts.MEMBER)

    def test_pending_subview_is_allowed_only_for_preparing_the_squad_model(self):
        namespace = load_functions('_is_in_hangar', '_squad_model_getter')
        namespace.update(_is_any_hangar_state=lambda: True,
                         _get_sub_view_alias=lambda: None,
                         _squad_features_enabled=lambda: True,
                         _has_fullscreen_window=lambda: False,
                         _hangar_debug=lambda gate: None,
                         _CONFIG={},
                         _STANDARD_HANGAR_ALIASES=('hangar',))

        class NativeModel(object):
            def __init__(self, properties=0, commands=0):
                self.options = {}

            def _initialize(self):
                pass

            def _addBoolProperty(self, name, enabled):
                self.options[name] = enabled

        self.assertFalse(namespace['_is_in_hangar']())
        model_type = namespace['_squad_model_getter'](lambda view: NativeModel)(None)
        model = model_type()
        model._initialize()
        self.assertTrue(model.options['squadPlusEnabled'])
        namespace['_get_sub_view_alias'] = lambda: 'vehicleHub'
        model = model_type()
        model._initialize()
        self.assertFalse(model.options['squadPlusEnabled'])



if __name__ == '__main__':
    unittest.main()
