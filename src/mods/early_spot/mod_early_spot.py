from __future__ import division

import csv
import json
import math
import os
import time
from functools import wraps

import BattleReplay
import BigWorld
import GUI
import Math
import SoundGroups
from Avatar import PlayerAvatar
from PlayerEvents import g_playerEvents
from ReplayEvents import g_replayEvents
from constants import ARENA_PERIOD, DIRECT_DETECTION_TYPE as Detection
from gui.Scaleform.daapi.view.meta.SixthSenseMeta import SixthSenseMeta
from gui.battle_control.controllers.spotting_indicators_ctrl import SpottingIndicatorsController
from gui.shared.gui_items.Vehicle import Vehicle as VehicleItem
from gui.shared.items_parameters.params import VehicleParams
from helpers import dependency
from skeletons.gui.shared import IItemsCache


VERSION = '1.0.1'
GAME_VERSION = '2.4.2.0'
REGULAR = (Detection.RAYTRACE, Detection.RECON, Detection.FORCED, Detection.STEALTH_RADAR)
SCAN = Detection.SIGHT_POINTER_IN_SECTOR
ISPS_SPOT = Detection.SIGHT_POINTER_DETECTION
SPOTTED = REGULAR + (ISPS_SPOT, Detection.SPECIAL_RECON, Detection.ILLUMINATION_FLARE)
TICK = 0.2
CONFIRM_SECONDS = 5.0
TICK_BUDGET = 0.00040
IDLE, SUSPECT, LIKELY = range(3)
STATIC_COLLISION = 128
GROUND_COLLISION = 18
CAPTIONS = (
    ('confirmed', (255, 106, 101, 255)),
    ('isps', (255, 155, 85, 255)),
    ('prediction', (255, 220, 134, 255)),
)
LOG_PATH = os.path.join('res_mods', GAME_VERSION, 'early_spot.csv')
CONFIG_PATH = os.path.join('mods', 'configs', 'early_spot', 'config.json')
DEFAULTS = {'enabled': True, 'show_spotted': True, 'show_isps': True, 'isps_sound': True,
            'show_prediction': True, 'csv_log': False}
_CONFIG = dict(DEFAULTS)
COLUMNS = (
    'event', 'type', 'is_observed', 'server_time', 'local_clock', 'custom_alert_time',
    'stock_lamp_time', 'delta_custom_ms', 'delta_stock_ms', 'predicted', 'predicted_time',
    'lead_ms', 'false_positive', 'false_negative', 'stock_dispatch_time', 'delta_dispatch_ms',
    'stock_measurement', 'session', 'battle', 'replay_time', 'tick_ms', 'detail',
)


def read_config():
    config = dict(DEFAULTS)
    try:
        with open(CONFIG_PATH, 'rb') as stream:
            data = json.load(stream)
    except (IOError, OSError, ValueError):
        return config
    if isinstance(data, dict):
        for key in DEFAULTS:
            if isinstance(data.get(key), bool):
                config[key] = data[key]
    return config


def battle_time():
    replay = BattleReplay.g_replayCtrl
    return replay.currentTime if replay and replay.isPlaying else BigWorld.time()


def replay_time():
    replay = BattleReplay.g_replayCtrl
    return replay.currentTime if replay and replay.isPlaying else ''


def live_vehicle(vehicle):
    return (vehicle is not None and not vehicle.isDestroyed and vehicle.inWorld and
            vehicle.isStarted and not vehicle.isHidden and vehicle.isAlive())


def camouflage(descriptor):
    try:
        inventory = dependency.instance(IItemsCache).items
        item = inventory.getItemByCD(descriptor.type.compactDescr)
        compact = descriptor.makeCompactDescr()
        if item is None or item.descriptor.makeCompactDescr() != compact:
            item = VehicleItem(strCompactDescr=compact)
        params = VehicleParams(item)
        moving = params.invisibilityMovingFactor
        still = params.invisibilityStillFactor
        return tuple(value / 100.0 for value in (moving.current, still.current, moving.atShot, still.atShot))
    except (AttributeError, KeyError, ValueError, TypeError):
        moving, still = descriptor.computeBaseInvisibility(1.0, None)
        shot = descriptor.miscAttrs['invisibilityFactorAtShot']
        return moving, still, moving * shot, still * shot


def visible_enemy(avatar, enemy, own_team):
    if not live_vehicle(enemy) or BigWorld.entity(enemy.id) is not enemy:
        return False
    info = avatar.arena.vehicles.get(enemy.id)
    return info is not None and info.get('team', 0) not in (0, own_team)


def envelope(vision, camo):
    return min(445.0, max(50.0, vision - (vision - 50.0) * camo))


def ray_evidence(space_id, origin, points, deadline, rays_left):
    clear = 0
    soft_cover = False
    for point in points:
        if not rays_left or time.clock() >= deadline:
            break
        rays_left -= 1
        if BigWorld.wg_collideSegment(space_id, origin, point, STATIC_COLLISION) is None:
            clear += 1
        elif rays_left and not soft_cover and time.clock() < deadline:
            rays_left -= 1
            soft_cover = BigWorld.wg_collideSegment(space_id, origin, point, GROUND_COLLISION) is None
    return clear, soft_cover, rays_left


def danger(avatar, vehicle, position, camo, deadline, previous_id):
    team = avatar.team
    candidates = []
    previous_visible = False
    for enemy in avatar.vehicles:
        if time.clock() >= deadline:
            break
        if enemy is vehicle or not visible_enemy(avatar, enemy, team):
            continue
        previous_visible |= enemy.id == previous_id
        enemy_pos = enemy.position
        vision = enemy.typeDescriptor.turret.circularVisionRadius
        outer = envelope(vision * 1.10, camo)
        distance_sq = (enemy_pos - position).lengthSquared
        if distance_sq <= outer * outer:
            candidates.append((distance_sq / (outer * outer), enemy.id, enemy_pos, vision, outer))
    if not candidates or time.clock() >= deadline:
        return None, IDLE, previous_visible

    side_x, side_z = math.cos(vehicle.yaw) * 0.85, -math.sin(vehicle.yaw) * 0.85
    points = (position + Math.Vector3(0, 2.0, 0), position + Math.Vector3(0, 1.0, 0),
              position + Math.Vector3(side_x, 1.1, side_z))
    rays_left = 8
    best_id, best_level = None, IDLE
    for fraction, enemy_id, enemy_pos, vision, outer in sorted(candidates)[:3]:
        if not rays_left or time.clock() >= deadline:
            break
        origin = enemy_pos + Math.Vector3(0, 2.0, 0)
        clear, soft_cover, rays_left = ray_evidence(avatar.spaceID, origin, points, deadline, rays_left)
        inside = max(50.0, envelope(vision, camo) - 24.0)
        if clear >= 2 and not soft_cover and fraction * outer * outer <= inside * inside:
            return enemy_id, LIKELY, previous_visible
        if best_level == IDLE and (clear or (soft_cover and fraction <= 0.8 ** 2)):
            best_id, best_level = enemy_id, SUSPECT
    return best_id, best_level, previous_visible


class Prediction(object):
    def __init__(self):
        self.level = IDLE
        self.target = None
        self.candidate = None
        self.positive = 0
        self.strong = 0
        self.weak = 0
        self.cooldown = 0.0

    def step(self, target, evidence, previous_visible, now):
        if not previous_visible:
            self.level = IDLE
            self.target = None
            self.weak = 0

        if target != self.candidate:
            self.candidate, self.positive, self.strong = target, 0, 0
        self.positive = self.positive + 1 if evidence else 0
        self.strong = self.strong + 1 if evidence == LIKELY else 0

        if self.level == IDLE:
            if self.positive >= 2 and now >= self.cooldown:
                self.level, self.target = SUSPECT, target
                self.cooldown = now + CONFIRM_SECONDS
            return self.level

        if target == self.target and evidence >= self.level:
            self.weak = 0
            if self.strong >= 3:
                self.level = LIKELY
            return self.level

        self.weak += 1
        if self.weak >= 2:
            self.level = SUSPECT if target == self.target and evidence else IDLE
            self.weak = 0
        return self.level

    def confirmed(self, now):
        self.level, self.target, self.candidate = IDLE, None, None
        self.positive = self.strong = self.weak = 0
        self.cooldown = now + CONFIRM_SECONDS


class Caption(object):
    def __init__(self, name, color):
        self.text = ''
        self.background = GUI.Simple('gui/maps/early_spot/%s.png' % name)
        self.label = GUI.Text(u'')
        self.nodes = (self.background, self.label)
        self.label.font = 'default_medium.font'
        self.background.materialFX = GUI.Simple.eMaterialFX.BLEND
        self.label.colour = color
        for node in self.nodes:
            node.horizontalAnchor = GUI.Simple.eHAnchor.LEFT
            node.verticalAnchor = GUI.Simple.eVAnchor.TOP
            node.visible = False
        for node in self.nodes:
            GUI.addRoot(node)

    def place(self, width, height, y):
        x = 2.0 * (0.68 * width - 96) / width - 1.0
        self.background.position = (x, y, 0.10)
        self.background.size = (384.0 / width, 56.0 / height)
        self.label.position = (x + 24.0 / width, y - 12.0 / height, 0.08)

    def show(self, label):
        if label == self.text:
            return
        self.text = label
        if label:
            self.label.text = label
        for node in self.nodes:
            node.visible = bool(label)

    def close(self):
        for node in self.nodes:
            GUI.delRoot(node)
        self.nodes = []


class CsvLog(object):
    def __init__(self):
        self.session = '%d-%d' % (int(time.time() * 1000.0), os.getpid())
        self.battle = 0
        self.rows = []
        self.flush_id = None
        self.errors = set()

    def row(self, event, stamp=None, **fields):
        fields.update(event=event, session=self.session, battle=self.battle,
                      replay_time=replay_time(), local_clock=time.clock() if stamp is None else stamp)
        return fields

    def add(self, row, force=False):
        if not (force or _CONFIG['csv_log']):
            return
        self.rows.append(row)
        if self.flush_id is None:
            self.flush_id = BigWorld.callback(1.0, self.flush)

    def error(self, stage, exception):
        detail = '%s %s' % (stage, type(exception).__name__)
        if detail not in self.errors:
            self.errors.add(detail)
            self.add(self.row('error', detail='%s %s' % (detail, str(exception))), True)

    def flush(self):
        self.flush_id = None
        rows, self.rows = self.rows, []
        if rows:
            try:
                with open(LOG_PATH, 'ab') as stream:
                    stream.seek(0, os.SEEK_END)
                    writer = csv.DictWriter(stream, COLUMNS)
                    if stream.tell() == 0:
                        writer.writeheader()
                    writer.writerows(rows)
            except (IOError, OSError):
                self.rows = (rows + self.rows)[-500:]

    def close(self):
        if self.flush_id is not None:
            BigWorld.cancelCallback(self.flush_id)
        self.flush()


class EarlySpot(object):
    def __init__(self):
        self.log = CsvLog()
        self.avatar = None
        self.vehicle = None
        self.avatar_events = []
        self.captions = []
        self.resolution = None
        self.refresh_id = None
        self.tick_id = None
        self.sample_id = None
        self.samples = []
        self.observed = {}
        self.event_rows = []
        self.stock_type = None
        self.sound = None
        self.active = True
        self.prediction = Prediction()
        self.trial = None
        self.camo = None
        self.last_position = None
        self.shot_at = -1000.0
        self.regular_until = 0.0
        self.isps_until = 0.0
        self.scanning = False
        self.isps_detected = False
        self.events = (
            (g_playerEvents.onObservedByEnemy, self.on_observed),
            (g_playerEvents.onAvatarBecomePlayer, self.on_avatar),
            (g_playerEvents.onAvatarReady, self.schedule_refresh),
            (g_playerEvents.onAvatarVehicleLeaveWorld, self.leave_vehicle),
            (g_playerEvents.onAvatarBecomeNonPlayer, self.leave_avatar),
            (g_playerEvents.onRoundFinished, self.leave_vehicle),
            (g_replayEvents.onTimeWarpStart, self.leave_vehicle),
            (g_replayEvents.onTimeWarpFinish, self.schedule_refresh),
        )
        self.hooks = []
        for event, handler in self.events:
            event += handler
        self.hook(SpottingIndicatorsController, '_showSpottingIndicator', self.show_stock)
        self.hook(SixthSenseMeta, 'as_showS', self.stock_lamp)
        self.hook(PlayerAvatar, 'showTracer', self.track_shot)
        if isinstance(BigWorld.player(), PlayerAvatar):
            self.on_avatar()

    def hook(self, owner, name, observe):
        original = owner.__dict__[name]

        @wraps(original)
        def wrapped(obj, *args, **kwargs):
            if self.active:
                return observe(original, obj, *args, **kwargs)
            return original(obj, *args, **kwargs)

        self.hooks.append((owner, name, original, wrapped))
        setattr(owner, name, wrapped)

    def on_avatar(self, *args):
        self.leave_avatar()
        self.avatar = BigWorld.player()
        if not isinstance(self.avatar, PlayerAvatar):
            self.avatar = None
            return
        self.log.battle += 1
        self.avatar_events = [
            (self.avatar.onVehicleEnterWorld, self.on_vehicle_enter),
            (self.avatar.onAvatarVehicleChanged, self.schedule_refresh),
            (self.avatar.arena.onPeriodChange, self.on_period),
            (self.avatar.arena.onVehicleKilled, self.on_killed),
        ]
        for event, handler in self.avatar_events:
            event += handler
        self.schedule_refresh()

    def on_vehicle_enter(self, vehicle):
        if vehicle.id == self.avatar.playerVehicleID:
            self.schedule_refresh()

    def on_period(self, period, *args):
        if period == ARENA_PERIOD.BATTLE:
            self.schedule_refresh()
        elif period == ARENA_PERIOD.AFTERBATTLE:
            self.leave_vehicle()

    def on_killed(self, vehicle_id, *args):
        if self.vehicle is not None and self.vehicle.id == vehicle_id:
            self.leave_vehicle()

    def schedule_refresh(self, *args):
        if self.avatar is not None and self.refresh_id is None:
            self.refresh_id = BigWorld.callback(0.0, self.refresh)

    def refresh(self):
        self.refresh_id = None
        avatar = self.avatar
        if (avatar is None or not _CONFIG['enabled'] or g_replayEvents.isTimeWarp or
                avatar.arena.period != ARENA_PERIOD.BATTLE):
            return
        try:
            vehicle = BigWorld.entity(avatar.playerVehicleID)
            if not live_vehicle(vehicle) or avatar.isObserver():
                self.leave_vehicle()
                return
            if vehicle is self.vehicle:
                return
            self.leave_vehicle()
            self.vehicle = vehicle
            for name, color in CAPTIONS:
                self.captions.append(Caption(name, color))
            self.layout()
            self.sound = SoundGroups.g_instance.getSound2D('lightbulb_02')
            self.camo = camouflage(vehicle.typeDescriptor)
            self.log.add(self.log.row('vehicle_ready'))
            self.tick_id = BigWorld.callback(TICK, self.tick)
        except Exception as error:
            self.log.error('refresh', error)
            self.leave_vehicle()

    def layout(self):
        resolution = GUI.screenResolution()
        if resolution != self.resolution:
            width, height = resolution
            for index, caption in enumerate(self.captions):
                caption.place(width, height, 0.58 - index * 64.0 / height)
            self.resolution = resolution

    def track_shot(self, original, avatar, shooterID, shotID, isRicochet, *args, **kwargs):
        if self.vehicle is not None and avatar is self.avatar and shooterID == self.vehicle.id and not isRicochet:
            self.shot_at = battle_time()
        return original(avatar, shooterID, shotID, isRicochet, *args, **kwargs)

    def show_stock(self, original, controller, detectionType):
        previous, self.stock_type = self.stock_type, detectionType
        try:
            result = original(controller, detectionType)
            row = self.observed.get(detectionType)
            if row is not None and 'stock_dispatch_time' not in row:
                self.note_dispatch(row, time.clock())
                row['stock_measurement'] = 'controller'
            return result
        finally:
            self.stock_type = previous

    def stock_lamp(self, original, indicator):
        stamp = time.clock()
        result = original(indicator)
        row = self.observed.get(self.stock_type)
        if row is not None and indicator._isDAAPIInited():
            self.note_dispatch(row, stamp)
            if _CONFIG['csv_log']:
                self.samples.append((row, indicator, stamp + 0.35))
        return result

    @staticmethod
    def note_dispatch(row, stamp):
        row['stock_dispatch_time'] = stamp
        row['delta_dispatch_ms'] = (stamp - row['local_clock']) * 1000.0

    def on_observed(self, kind, is_observed):
        stamp = time.clock()
        if kind == Detection.UNSPOTTED or self.vehicle is None or g_replayEvents.isTimeWarp:
            return
        try:
            now = battle_time()
            row = self.log.row('observed', stamp, type=kind, is_observed=int(is_observed),
                               server_time=BigWorld.serverTime())
            self.expire_trial(now)
            if is_observed and kind in SPOTTED:
                if self.trial is not None:
                    predicted, _ = self.trial
                    row.update(predicted=predicted['predicted'], predicted_time=predicted['predicted_time'],
                               lead_ms=(stamp - predicted['predicted_time']) * 1000.0,
                               false_positive=0, false_negative=0)
                    self.trial = None
                else:
                    row.update(predicted='IDLE', false_negative=1)
            custom = self.show_alert(kind, is_observed, now)
            if custom is not None:
                row.update(custom_alert_time=custom, delta_custom_ms=(custom - stamp) * 1000.0)
            self.observed[kind] = row
            self.event_rows.append(row)
            if self.sample_id is None:
                self.sample_id = BigWorld.callback(0.0, self.poll_lamps)
            if is_observed and kind in SPOTTED:
                self.prediction.confirmed(now)
                self.captions[2].show('')
        except Exception as error:
            self.log.error('observed', error)

    def show_alert(self, kind, is_observed, now):
        if kind in REGULAR and is_observed:
            if _CONFIG['show_spotted']:
                self.captions[0].show('SPOTTED')
            self.regular_until = now + 2.0
            return time.clock()
        if kind == SCAN:
            self.scanning = is_observed
        if kind == ISPS_SPOT and is_observed:
            self.isps_detected = True
            self.isps_until = now + 2.4
        if kind not in (SCAN, ISPS_SPOT):
            return None
        self.update_isps(now)
        if not is_observed:
            return None
        stamp = time.clock()
        if self.sound is not None and _CONFIG['isps_sound']:
            try:
                if self.sound.isPlaying:
                    self.sound.stop()
                self.sound.play()
            except (RuntimeError, ValueError) as error:
                self.log.error('isps_sound', error)
        return stamp

    def update_isps(self, now):
        self.isps_detected &= now < self.isps_until
        label = 'ISPS SPOTTED' if self.isps_detected else 'ISPS SCAN' if self.scanning else ''
        if not _CONFIG['show_isps']:
            label = ''
        self.captions[1].show(label)

    def poll_lamps(self):
        self.sample_id = None
        stamp = time.clock()
        remaining = []
        for row, indicator, deadline in self.samples:
            if stamp >= deadline or not indicator._isDAAPIInited():
                row['stock_measurement'] = 'dispatch_only'
                continue
            try:
                lamp = indicator.flashObject
                child = lamp.getChildAt(0)
                visible = lamp.visible and child.visible and lamp.alpha * child.alpha >= 0.05
            except (AttributeError, RuntimeError, TypeError, ValueError):
                row['stock_measurement'] = 'dispatch_only'
                continue
            if visible:
                row['stock_lamp_time'] = stamp
                row['delta_stock_ms'] = (stamp - row['local_clock']) * 1000.0
                row['stock_measurement'] = 'scaleform_alpha'
            else:
                remaining.append((row, indicator, deadline))
        self.samples = remaining
        pending = {id(sample[0]) for sample in remaining}
        completed, self.event_rows = self.event_rows, []
        for row in completed:
            if id(row) in pending:
                self.event_rows.append(row)
            else:
                self.log.add(row)
                if self.observed.get(row['type']) is row:
                    del self.observed[row['type']]
        if remaining:
            self.sample_id = BigWorld.callback(0.0, self.poll_lamps)

    def expire_trial(self, now):
        if self.trial is not None:
            predicted, start = self.trial
            if now - start > CONFIRM_SECONDS:
                self.log.add(self.log.row('prediction_expired', predicted=predicted['predicted'],
                                          predicted_time=predicted['predicted_time'], false_positive=1))
                self.trial = None

    def tick(self):
        started = time.clock()
        self.tick_id = None
        if not live_vehicle(self.vehicle) or self.avatar is not BigWorld.player():
            self.leave_vehicle()
            return
        try:
            replay = BattleReplay.g_replayCtrl
            if not (replay and replay.isPlaying and replay.isPaused):
                self.update_prediction(started)
                self.log.add(self.log.row('tick', started, tick_ms=(time.clock() - started) * 1000.0))
            self.tick_id = BigWorld.callback(TICK, self.tick)
        except Exception as error:
            self.log.error('prediction', error)
            self.captions[2].show('')
            self.tick_id = BigWorld.callback(TICK, self.tick)

    def update_prediction(self, started):
        now = battle_time()
        self.layout()
        if now >= self.regular_until or not _CONFIG['show_spotted']:
            self.captions[0].show('')
        self.update_isps(now)
        self.expire_trial(now)
        if not _CONFIG['show_prediction']:
            if self.prediction.level != IDLE or self.captions[2].text:
                self.prediction = Prediction()
                self.captions[2].show('')
            return
        position = self.vehicle.position
        moving = self.last_position is not None and (position - self.last_position).lengthSquared > 0.01
        self.last_position = position
        index = (0 if moving else 1) + (2 if now - self.shot_at <= CONFIRM_SECONDS else 0)
        camo = min(0.95, max(0.0, self.camo[index]))
        target, evidence, previous_visible = danger(self.avatar, self.vehicle, position, camo,
                                                   started + TICK_BUDGET, self.prediction.target)

        previous = self.prediction.level
        level = self.prediction.step(target, evidence, previous_visible, now)
        if level != previous:
            label = ('', 'POSSIBLE SPOT', 'LIKELY SPOT')[level]
            self.captions[2].show(label)
            if level:
                stamp = time.clock()
                kind = 'SUSPECT' if level == SUSPECT else 'LIKELY'
                row = self.log.row('prediction', stamp, predicted=kind, predicted_time=stamp)
                if previous == IDLE:
                    self.trial = row, now
                elif self.trial is not None:
                    self.trial[0]['predicted'] = kind
                self.log.add(dict(row))

    def apply_config(self, updates):
        if _CONFIG['enabled']:
            self.schedule_refresh()
        else:
            self.leave_vehicle()

    def leave_vehicle(self, *args):
        for name in ('refresh_id', 'tick_id', 'sample_id'):
            callback = getattr(self, name)
            if callback is not None:
                BigWorld.cancelCallback(callback)
                setattr(self, name, None)
        for row in self.event_rows:
            self.log.add(row)
        self.event_rows = []
        self.observed.clear()
        self.samples = []
        if self.trial is not None:
            row, _ = self.trial
            self.log.add(self.log.row('prediction_censored', predicted=row['predicted'],
                                      predicted_time=row['predicted_time']))
        for caption in self.captions:
            caption.close()
        if self.sound is not None and self.sound.isPlaying:
            self.sound.stop()
        self.vehicle = self.sound = self.trial = self.camo = self.resolution = self.last_position = None
        self.captions = []
        self.prediction = Prediction()
        self.shot_at = -1000.0
        self.regular_until = self.isps_until = 0.0
        self.scanning = self.isps_detected = False
        self.log.close()

    def leave_avatar(self, *args):
        self.leave_vehicle()
        for event, handler in self.avatar_events:
            if handler in event:
                event -= handler
        self.avatar_events = []
        self.avatar = None

    def close(self):
        self.active = False
        self.leave_avatar()
        for event, handler in self.events:
            if handler in event:
                event -= handler
        for owner, name, original, wrapped in reversed(self.hooks):
            if owner.__dict__.get(name) is wrapped:
                setattr(owner, name, original)


_mod = None


def init():
    global _mod
    if _mod is None:
        _CONFIG.clear()
        _CONFIG.update(read_config())
        _mod = EarlySpot()


def apply_config(updates):
    if _mod is not None:
        _mod.apply_config(updates)


def fini():
    global _mod
    if _mod is not None:
        _mod.close()
        _mod = None
