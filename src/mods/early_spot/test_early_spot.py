from __future__ import division

import itertools
import os
import sys
import tempfile
import unittest
from types import ModuleType


def module(name, **attrs):
    value = ModuleType(name)
    value.__dict__.update(attrs)
    sys.modules[name] = value
    if '.' in name:
        parent, attr = name.rsplit('.', 1)
        owner = sys.modules.get(parent) or module(parent)
        setattr(owner, attr, value)
    return value


class Values(object):
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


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


class Vector(object):
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z

    def __add__(self, other):
        return Vector(self.x + other.x, self.y + other.y, self.z + other.z)

    def __sub__(self, other):
        return Vector(self.x - other.x, self.y - other.y, self.z - other.z)

    @property
    def lengthSquared(self):
        return self.x ** 2 + self.y ** 2 + self.z ** 2


class Avatar(object):
    def showTracer(self, *args):
        return args


class SpottingController(object):
    def _showSpottingIndicator(self, detection_type):
        self.lamp.as_showS()


class Lamp(object):
    def __init__(self):
        self.child = Values(visible=True, alpha=0.0)
        self.flashObject = Values(visible=True, alpha=1.0, getChildAt=lambda _: self.child)

    def as_showS(self):
        return 'stock result'

    def _isDAAPIInited(self):
        return True


class Vehicle(object):
    def __init__(self, vehicle_id, x, hidden=False):
        self.id = vehicle_id
        self.inWorld = self.isStarted = True
        self.isDestroyed = False
        self.isHidden = hidden
        self.alive = True
        self.position = Vector(x, 0, 0)
        self.typeDescriptor = Values(turret=Values(circularVisionRadius=400.0))
        self.yaw = 0

    def isAlive(self):
        return self.alive


EVENTS = Values(**{name: Event() for name in (
    'onObservedByEnemy', 'onAvatarBecomePlayer', 'onAvatarReady', 'onAvatarVehicleLeaveWorld',
    'onAvatarBecomeNonPlayer', 'onRoundFinished',
)})
REPLAY_EVENTS = Values(onTimeWarpStart=Event(), onTimeWarpFinish=Event(), isTimeWarp=False)
REPLAY = Values(isPlaying=False, currentTime=0.0, isPaused=False)
WORLD = module('BigWorld')
module('GUI', screenResolution=lambda: (1920.0, 1080.0))
module('Math', Vector3=Vector)
module('SoundGroups')
module('BattleReplay', g_replayCtrl=REPLAY)
module('Avatar', PlayerAvatar=Avatar)
module('PlayerEvents', g_playerEvents=EVENTS)
module('ReplayEvents', g_replayEvents=REPLAY_EVENTS)
module('constants', ARENA_PERIOD=Values(BATTLE=3, AFTERBATTLE=4),
       DIRECT_DETECTION_TYPE=Values(**dict(zip(
           ('RAYTRACE', 'RECON', 'FORCED', 'STEALTH_RADAR', 'SPECIAL_RECON', 'UNSPOTTED',
            'SIGHT_POINTER_IN_SECTOR', 'SIGHT_POINTER_DETECTION', 'ILLUMINATION_FLARE'), range(9)))))
module('gui.Scaleform.daapi.view.meta.SixthSenseMeta', SixthSenseMeta=Lamp)
module('gui.battle_control.controllers.spotting_indicators_ctrl', SpottingIndicatorsController=SpottingController)
module('gui.shared.gui_items.Vehicle', Vehicle=lambda **kwargs: Values(**kwargs))
module('gui.shared.items_parameters.params', VehicleParams=object)
module('helpers', dependency=Values(instance=lambda _: None))
module('skeletons.gui.shared', IItemsCache=object)

import mod_early_spot as spot


class PredictionTests(unittest.TestCase):
    def setUp(self):
        spot._CONFIG.update(spot.DEFAULTS, csv_log=True)
        self.now = 10.0
        self.callbacks = {}
        self.callback_ids = itertools.count(1)
        self.entities = {}
        self.hits = []
        self.shooter = Vehicle(1, 0)
        self.avatar = Avatar()
        self.avatar.spaceID = 1
        self.avatar.team = 1
        self.avatar.vehicles = {self.shooter}
        self.avatar.arena = Values(vehicles={1: {'team': 1}})
        self.entities[1] = self.shooter
        WORLD.player = lambda: None
        WORLD.entity = self.entities.get
        WORLD.callback = self.callback
        WORLD.cancelCallback = self.callbacks.pop
        WORLD.time = lambda: self.now
        WORLD.serverTime = lambda: self.now + 100.0

    def callback(self, delay, method):
        identifier = next(self.callback_ids)
        self.callbacks[identifier] = (self.now + delay, method)
        return identifier

    def add_vehicle(self, vehicle, team):
        self.entities[vehicle.id] = vehicle
        self.avatar.vehicles.add(vehicle)
        self.avatar.arena.vehicles[vehicle.id] = {'team': team}

    def best(self):
        return spot.danger(self.avatar, self.shooter, self.shooter.position, 0.20,
                           spot.time.clock() + 1.0, 2)

    def test_prediction_needs_two_ticks_and_two_clear_samples_to_escalate(self):
        state = spot.Prediction()
        self.assertEqual(state.step(2, spot.LIKELY, False, 0.2), spot.IDLE)
        self.assertEqual(state.step(2, spot.LIKELY, False, 0.4), spot.SUSPECT)
        self.assertEqual(state.step(2, spot.LIKELY, True, 0.6), spot.LIKELY)
        self.assertEqual(state.step(None, spot.IDLE, True, 0.8), spot.LIKELY)
        self.assertEqual(state.step(2, spot.LIKELY, True, 1.0), spot.LIKELY)
        self.assertEqual(state.step(None, spot.IDLE, False, 1.2), spot.IDLE)
        self.assertEqual(state.step(3, spot.LIKELY, False, 1.4), spot.IDLE)
        self.assertEqual(state.step(3, spot.LIKELY, False, 1.6), spot.IDLE)
        self.assertEqual(state.step(3, spot.LIKELY, False, 5.5), spot.SUSPECT)

    def test_visibility_guard_precedes_position_and_collision_access(self):
        self.add_vehicle(Vehicle(2, 20, hidden=True), 2)
        self.add_vehicle(Vehicle(3, 20), 1)
        dead = Vehicle(4, 20)
        dead.alive = False
        self.add_vehicle(dead, 2)
        stale = Vehicle(5, 20)
        self.add_vehicle(stale, 2)
        del self.entities[5]
        for vehicle in self.avatar.vehicles - {self.shooter}:
            del vehicle.position
        WORLD.wg_collideSegment = lambda *args: self.fail('Hidden or allied vehicle reached collision')
        self.assertEqual(self.best(), (None, spot.IDLE, False))

    def test_clear_soft_and_blocked_rays(self):
        self.add_vehicle(Vehicle(2, 150), 2)
        WORLD.wg_collideSegment = lambda *args: None
        self.assertEqual(self.best(), (2, spot.LIKELY, True))
        WORLD.wg_collideSegment = lambda space, start, end, flags: object() if flags == 128 else None
        self.assertEqual(self.best(), (2, spot.SUSPECT, True))
        WORLD.wg_collideSegment = lambda *args: object()
        self.assertEqual(self.best(), (None, spot.IDLE, True))

    def test_client_camouflage_uses_distinct_moving_and_post_shot_values(self):
        descriptor = Values(
            type=Values(compactDescr=7), makeCompactDescr=lambda: 'vehicle',
            computeBaseInvisibility=lambda crew, paint: (0.1, 0.2),
            miscAttrs={'invisibilityFactorAtShot': 0.25},
        )
        self.assertEqual(spot.camouflage(descriptor), (0.10, 0.20, 0.025, 0.05))
        params, cache = spot.VehicleParams, spot.dependency.instance
        try:
            spot.VehicleParams = lambda item: Values(invisibilityMovingFactor=Values(current=22, atShot=5.5),
                                                     invisibilityStillFactor=Values(current=40, atShot=10))
            spot.dependency.instance = lambda _: Values(items=Values(
                getItemByCD=lambda cd: Values(descriptor=descriptor)))
            self.assertEqual(spot.camouflage(descriptor), (0.22, 0.40, 0.055, 0.10))
        finally:
            spot.VehicleParams, spot.dependency.instance = params, cache
        self.assertGreater(spot.envelope(400, 0.05), spot.envelope(400, 0.20))

    def attach(self):
        mod = spot.EarlySpot()
        self.addCleanup(mod.close)
        mod.vehicle = self.shooter
        mod.captions = []
        for _ in range(3):
            labels = []
            mod.captions.append(Values(show=labels.append, labels=labels, close=lambda: None))
        calls = []
        mod.sound = Values(isPlaying=False, play=lambda: calls.append('sound'))
        mod.log.add = mod.log.rows.append
        mod.log.close = lambda: None
        return mod, calls

    def test_event_order_and_stock_animation_measurement(self):
        mod, calls = self.attach()
        stock = SpottingController()
        stock.lamp = Lamp()
        EVENTS.onObservedByEnemy += lambda kind, active: stock._showSpottingIndicator(kind)
        self.addCleanup(EVENTS.onObservedByEnemy.pop)
        EVENTS.onObservedByEnemy(spot.SCAN, True)
        EVENTS.onObservedByEnemy(spot.ISPS_SPOT, True)
        EVENTS.onObservedByEnemy(spot.SCAN, False)
        self.assertEqual(calls, ['sound', 'sound'])
        self.assertEqual(mod.captions[1].labels[-1], 'ISPS SPOTTED')
        self.assertTrue(mod.observed[spot.ISPS_SPOT]['stock_dispatch_time'] >=
                        mod.observed[spot.ISPS_SPOT]['custom_alert_time'])
        mod.poll_lamps()
        self.assertNotIn('stock_lamp_time', mod.observed[spot.ISPS_SPOT])
        stock.lamp.child.alpha = 1.0
        mod.poll_lamps()
        rows = [row for row in mod.log.rows if row['type'] == spot.ISPS_SPOT]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['stock_measurement'], 'scaleform_alpha')
        self.assertGreaterEqual(rows[0]['delta_stock_ms'], rows[0]['delta_custom_ms'])

    def test_match_expire_and_record_false_negative(self):
        mod, _ = self.attach()
        start_stamp = spot.time.clock() - 0.005
        mod.trial = {'predicted': 'SUSPECT', 'predicted_time': start_stamp}, self.now
        mod.on_observed(spot.Detection.RAYTRACE, True)
        regular = mod.observed[spot.Detection.RAYTRACE]
        self.assertEqual(regular['predicted'], 'SUSPECT')
        self.assertGreater(regular['lead_ms'], 0)
        self.assertEqual(regular['false_negative'], 0)
        self.assertEqual(mod.captions[0].labels[-1], 'SPOTTED')
        mod.on_observed(spot.Detection.UNSPOTTED, False)
        self.assertNotIn(spot.Detection.UNSPOTTED, mod.observed)
        mod.trial = {'predicted': 'LIKELY', 'predicted_time': start_stamp}, self.now
        self.now += 5.001
        mod.on_observed(spot.Detection.SPECIAL_RECON, True)
        self.assertEqual(mod.log.rows[-1]['false_positive'], 1)
        self.assertEqual(mod.observed[spot.Detection.SPECIAL_RECON]['false_negative'], 1)
        self.assertNotIn('custom_alert_time', mod.observed[spot.Detection.SPECIAL_RECON])

    def test_close_restores_stock_hooks_and_event_subscriptions(self):
        show = Lamp.__dict__['as_showS']
        tracer = Avatar.__dict__['showTracer']
        mod = spot.EarlySpot()
        self.assertIn(mod.on_observed, EVENTS.onObservedByEnemy)
        self.assertIsNot(Lamp.__dict__['as_showS'], show)
        mod.close()
        self.assertNotIn(mod.on_observed, EVENTS.onObservedByEnemy)
        self.assertIs(Lamp.__dict__['as_showS'], show)
        self.assertIs(Avatar.__dict__['showTracer'], tracer)

    def test_csv_writes_one_header_across_flushes(self):
        fd, path = tempfile.mkstemp()
        os.close(fd)
        self.addCleanup(os.unlink, path)
        original = spot.LOG_PATH
        try:
            spot.LOG_PATH = path
            log = spot.CsvLog()
            for event in ('observed', 'prediction'):
                log.add(log.row(event))
                log.close()
            with open(path, 'rb') as stream:
                names = [line.split(',')[0] for line in stream.read().splitlines()]
            self.assertEqual(names, ['event', 'observed', 'prediction'])
        finally:
            spot.LOG_PATH = original

    def test_own_death_cancels_sampling_and_censors_pending_forecast(self):
        mod, _ = self.attach()
        mod.prediction.level = spot.SUSPECT
        mod.trial = {'predicted': 'SUSPECT', 'predicted_time': spot.time.clock()}, self.now
        handle = mod.tick_id = WORLD.callback(spot.TICK, mod.tick)
        mod.on_killed(99)
        self.assertIn(handle, self.callbacks)
        mod.on_killed(self.shooter.id)
        self.assertNotIn(handle, self.callbacks)
        self.assertIsNone(mod.vehicle)
        self.assertEqual(mod.prediction.level, spot.IDLE)
        self.assertEqual(mod.log.rows[-1]['event'], 'prediction_censored')
        self.assertNotIn('false_positive', mod.log.rows[-1])


if __name__ == '__main__':
    unittest.main()
