import imp
import os
import shutil
import sys
import tempfile
import types
import unittest


class Event(list):
    def __call__(self, *args):
        for handler in self[:]:
            handler(*args)

    def __iadd__(self, handler):
        self.append(handler)
        return self

    def __isub__(self, handler):
        self.remove(handler)
        return self


class Avatar(object):
    pass


class FpsLifecycleTest(unittest.TestCase):
    def setUp(self):
        self.previous = dict(sys.modules)
        self.cwd = os.getcwd()
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root)
        self.addCleanup(os.chdir, self.cwd)
        self.addCleanup(self.restore_modules)
        os.chdir(self.root)
        self.player = object()
        self.limits = []
        self.world = self.module('BigWorld')
        self.world.player = lambda: self.player
        self.world.wg_setMaxFrameRate = self.limits.append
        self.world.callback = lambda delay, handler: 1
        self.world.cancelCallback = lambda ident: None
        self.world.isWindowVisible = lambda: True
        self.module('Avatar').PlayerAvatar = Avatar
        debug = self.module('debug_utils')
        debug.LOG_NOTE = lambda *args: None
        debug.LOG_CURRENT_EXCEPTION = lambda *args: None
        self.events = type('Events', (), {})()
        for name in ('onArenaCreated', 'onArenaJoinFailure', 'onAvatarBecomePlayer',
                     'onAccountBecomePlayer', 'onDisconnected'):
            setattr(self.events, name, Event())
        self.module('PlayerEvents').g_playerEvents = self.events
        source = os.environ.get('FPS_SUBJECT') or os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                            'mod_background_fps_limiter.py')
        loader = imp.load_compiled if source.endswith('.pyc') else imp.load_source
        self.mod = loader('fps_subject', source)
        self.mod.init()
        self.addCleanup(self.mod.fini)
        self.mod._CONFIG.update(enable_in_battle=False, focused_fps=180, target_fps=5)

    def module(self, name):
        mod = types.ModuleType(name)
        sys.modules[name] = mod
        return mod

    def restore_modules(self):
        for name in set(sys.modules) - set(self.previous):
            sys.modules.pop(name, None)
        sys.modules.update(self.previous)

    def test_disabled_battle_releases_cap_while_account_still_loads_arena(self):
        self.mod._update_fps_limit(False)
        self.events.onArenaCreated()
        self.assertEqual([5, 1000], self.limits)
        self.mod._update_fps_limit(False)
        self.player = Avatar()
        self.events.onAvatarBecomePlayer()
        self.mod._update_fps_limit(True)
        self.assertEqual([5, 1000], self.limits)

    def test_canceled_loading_applies_hangar_limit_again(self):
        self.mod._update_fps_limit(False)
        self.events.onArenaCreated()
        self.events.onArenaJoinFailure('queue canceled')
        self.assertEqual([5, 1000, 180], self.limits)

    def test_enabled_battle_uses_configured_limits_and_returns_to_hangar(self):
        self.mod._CONFIG.update(enable_in_battle=True, enable_in_hangar=False)
        self.mod._update_fps_limit(True)
        self.assertEqual([], self.limits)
        self.events.onArenaCreated()
        self.player = Avatar()
        self.events.onAvatarBecomePlayer()
        self.mod._update_fps_limit(False)
        self.assertEqual([180, 180, 5], self.limits)
        self.player = object()
        self.events.onAccountBecomePlayer()
        self.assertEqual([180, 180, 5, 1000], self.limits)


if __name__ == '__main__':
    unittest.main()
