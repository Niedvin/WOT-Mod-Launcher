# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function
import json
from collections import OrderedDict
import math
import os
import weakref

try:
    import BigWorld
except ImportError:
    BigWorld = None

try:
    import Math
    _FORWARD_VEC = Math.Vector3(0.0, 0.0, 1.0)
except ImportError:
    Math = None
    _FORWARD_VEC = None

try:
    from gui.battle_control.battle_constants import CROSSHAIR_VIEW_ID
except Exception:
    class CROSSHAIR_VIEW_ID(object):
        UNDEFINED = 0
        ARCADE = 1
        SNIPER = 2
        STRATEGIC = 3
        POSTMORTEM = 4


_BASE_DEVICES = ('engine', 'ammoBay', 'fuelTank', 'radio', 'gun', 'turretRotator', 'surveyingDevice')
_TRACKS = ('leftTrack0', 'rightTrack0')
_CREW = ('commander', 'driver', 'radioman', 'gunner', 'loader')



def calculate_ray_endpoint(pos, direction, distance=1000.0):
    return tuple(pos[index] + direction[index] * distance for index in range(3))


def calculate_dispersion_radius(dispersion_angle, distance):
    return max(0.0, float(distance) * float(dispersion_angle))


def display_reload_seconds(remaining):
    return math.ceil(max(0.0, float(remaining)) * 10.0) / 10.0


def _get_vehicle_entity(veh_id):
    if BigWorld is None or veh_id is None:
        return None
    if hasattr(BigWorld, 'entity'):
        try:
            ent = BigWorld.entity(veh_id)
            if ent is not None:
                return ent
        except Exception:
            pass
    entities = getattr(BigWorld, 'entities', None)
    if entities is not None:
        if hasattr(entities, 'get'):
            try:
                ent = entities.get(veh_id)
                if ent is not None:
                    return ent
            except Exception:
                pass
        try:
            return entities[veh_id]
        except Exception:
            pass
    return None


class TeammateTracker(object):
    def __init__(self):
        self._reloads = {}
        self._unavailable_reloads = {}
        self._reload_floors = {}
        self._equipments = {}
        self._equipment_snapshots = {}
        self._devices = {}
        self._gun_markers = {}
        self._shell_hints = {}

    def record_reload(self, vehicle_id, current_time, remaining, base, clip_time=None):
        remaining = float(remaining)
        base = float(base)
        if math.isnan(remaining) or math.isinf(remaining):
            return
        if remaining < 0.0:
            self._reloads.pop(vehicle_id, None)
            self._unavailable_reloads[vehicle_id] = float(current_time)
            self._reload_floors.pop(vehicle_id, None)
            return
        self._unavailable_reloads.pop(vehicle_id, None)
        if math.isnan(base) or math.isinf(base):
            base = remaining
        end = float(current_time) + remaining
        previous = self._reloads.get(vehicle_id)
        if previous is None or end > previous[1] + 0.5:
            self._reload_floors.pop(vehicle_id, None)
        else:
            # Server packets round timeLeft; keep the earlier end so the countdown never steps back — 2026-11-01
            end = min(end, previous[1])
        self._reloads[vehicle_id] = (float(current_time), end, max(base, remaining), clip_time, True)

    def record_shot(self, vehicle_id, current_time, base_reload, clip_time=None):
        base_reload = float(base_reload)
        if base_reload <= 0.0 or math.isnan(base_reload) or math.isinf(base_reload):
            return
        unavailable = self._unavailable_reloads.get(vehicle_id)
        if unavailable is not None and current_time - unavailable < 0.5:
            return
        previous = self._reloads.get(vehicle_id)
        if previous and previous[4] and previous[1] > current_time and current_time - previous[0] < 0.5:
            return
        self._unavailable_reloads.pop(vehicle_id, None)
        self._reload_floors.pop(vehicle_id, None)
        self._reloads[vehicle_id] = (float(current_time), float(current_time) + base_reload, float(base_reload), clip_time, False)

    def record_equipment_used(self, vehicle_id, item_cd, current_time, cooldown):
        self._equipments.setdefault(vehicle_id, {})[item_cd] = (float(current_time), float(cooldown))

    def record_equipment(self, vehicle_id, item_cd, quantity, stage, remaining, total, index, current_time):
        records = self._equipment_snapshots.setdefault(vehicle_id, OrderedDict())
        index = index or 0
        if index <= 0 and item_cd:
            matches = [key[0] for key in records if key[1] == item_cd and key[0] > 0]
            if len(matches) == 1:
                index = matches[0]
        if index > 0:
            for key in list(records):
                if key[0] == index and key[1] != item_cd or key == (0, item_cd):
                    del records[key]
                    if not any(candidate[1] == key[1] for candidate in records):
                        self._equipments.get(vehicle_id, {}).pop(key[1], None)
        records[(index, item_cd)] = (quantity, stage, max(0.0, remaining), max(0.0, total), float(current_time))
        if item_cd:
            self.record_equipment_used(vehicle_id, item_cd, current_time, max(0.0, remaining))

    def replace_equipment(self, vehicle_id, old_item_cd, new_item_cd, quantity, stage, remaining, total, index, current_time):
        records = self._equipment_snapshots.get(vehicle_id, {})
        if not index:
            matches = [key[0] for key in records if key[1] == old_item_cd and key[0] > 0]
            if len(matches) == 1:
                index = matches[0]
        for key in list(records):
            if key[1] == old_item_cd and (not index or key[0] in (0, index)):
                del records[key]
        if not any(key[1] == old_item_cd for key in records):
            self._equipments.get(vehicle_id, {}).pop(old_item_cd, None)
        self.record_equipment(vehicle_id, new_item_cd, quantity, stage, remaining, total, index, current_time)

    def get_equipment_snapshot(self, vehicle_id, current_time):
        result = []
        records = self._equipment_snapshots.get(vehicle_id, OrderedDict()).items()
        for (index, item_cd), (quantity, stage, remaining, total, received) in sorted(records, key=lambda pair: pair[0][0]):
            result.append((index, item_cd, quantity, stage, max(0.0, remaining - max(0.0, current_time - received)), total))
        return result

    def record_device_state(self, vehicle_id, device_name, state):
        self._devices.setdefault(vehicle_id, {})[device_name] = state

    def record_gun_marker(self, vehicle_id, current_time, shot_pos, shot_vec, dispersion_angle):
        self._gun_markers[vehicle_id] = (float(current_time),
                                         tuple(float(shot_pos[index]) for index in range(3)),
                                         tuple(float(shot_vec[index]) for index in range(3)),
                                         float(dispersion_angle))

    def get_server_gun_marker(self, vehicle_id, current_time, max_age=0.3):
        record = self._gun_markers.get(vehicle_id)
        if record is None:
            return None
        age = float(current_time) - record[0]
        if age < 0.0 or age > max_age:
            return None
        return record[1], record[2], record[3]

    def record_shell_hint(self, vehicle_id, shell_cd, current_time):
        if shell_cd:
            self._shell_hints[vehicle_id] = (shell_cd, float(current_time))

    def get_shell_hint(self, vehicle_id):
        record = self._shell_hints.get(vehicle_id)
        return record[0] if record is not None else None

    def get_actual_reload(self, vehicle_id, current_time):
        record = self._reloads.get(vehicle_id)
        if not record:
            return (0.0, 0.0, False, None)
        received, end, base, clip_time, authoritative = record
        remaining = max(0.0, end - received - max(0.0, current_time - received))
        floor = self._reload_floors.get(vehicle_id)
        if floor is not None and remaining > floor:
            remaining = floor
        self._reload_floors[vehicle_id] = remaining
        return (remaining, base, remaining > 0.0, clip_time)

    def has_reload(self, vehicle_id):
        return vehicle_id in self._reloads

    def is_reload_estimated(self, vehicle_id):
        record = self._reloads.get(vehicle_id)
        return bool(record and not record[4])

    def get_equipment_cooldown(self, vehicle_id, item_cd, current_time):
        record = self._equipments.get(vehicle_id, {}).get(item_cd)
        return max(0.0, record[1] - max(0.0, current_time - record[0])) if record else 0.0

    def get_devices(self, vehicle_id):
        return dict(self._devices.get(vehicle_id, {}))

    def clear(self):
        self._reloads.clear()
        self._unavailable_reloads.clear()
        self._reload_floors.clear()
        self._equipments.clear()
        self._equipment_snapshots.clear()
        self._devices.clear()
        self._gun_markers.clear()
        self._shell_hints.clear()


class NativeCrosshairMarkerAdapter(object):
    def __init__(self):
        self._controller = None
        self._binding = None
        self._flags = 0
        self._marker_info = None
        self._client_marker = None
        self._size_provider = None
        self._restore_size_limits = None

    def _ensure_controller(self):
        if self._controller is not None:
            return
        from AvatarInputHandler import aih_global_binding, gun_marker_ctrl
        from aih_constants import GUN_MARKER_FLAG, GUN_MARKER_TYPE
        from VehicleGunRotator import GunMarkerInfo
        self._marker_info = GunMarkerInfo
        self._client_marker = GUN_MARKER_TYPE.CLIENT
        class Bindings(object):
            flags = aih_global_binding.bindRW(aih_global_binding.BINDING_ID.GUN_MARKERS_FLAGS)
        self._binding = Bindings()
        self._flags = self._binding.flags
        controller = gun_marker_ctrl.createGunMarker(False)
        self._controller = controller
        controller.create()
        controller.enable()
        client = getattr(controller, '_GunMarkersDecorator__clientMarker', None)
        if client is not None:
            # Replay stores the recorded player's marker size rather than the observed ally's — 2026-11-27
            client._replayReader = lambda replay: lambda: -1.0
            client._replayWriter = lambda replay: lambda size: None
            self._size_provider = client._dataProvider
            self._restore_size_limits = gun_marker_ctrl._setupGunMarkerSizeLimits
        self._binding.flags = (self._flags | GUN_MARKER_FLAG.CONTROL_ENABLED | GUN_MARKER_FLAG.CLIENT_MODE_ENABLED) & ~GUN_MARKER_FLAG.SERVER_MODE_ENABLED

    def update_ballistic_marker(self, hit_point, radius, direction, collision, relax_time=0.0):
        self._ensure_controller()
        provider = self._size_provider
        if provider is not None:
            import GUI
            minimum, maximum = provider.sizeConstraint
            # Native maximum spans the short side; camera swings can project the marker across it — 2026-11-27
            limit = min(maximum, max(minimum, min(GUI.screenResolution()[:2]) * 0.25))
            if maximum != limit:
                provider.sizeConstraint = (minimum, limit)
        info = self._marker_info(0, getattr(_aim_manager, '_gun_index', None), Math.Vector3(*hit_point), Math.Vector3(direction), 2.0 * radius, 0.0, 0.0, collision)
        self._controller.update(self._client_marker, info, (), relax_time)

    def clear(self):
        if self._controller is not None:
            try:
                self._controller.disable()
                self._controller.destroy()
            finally:
                self._controller = None
                self._binding.flags = self._flags
                self._binding = None
                provider = self._size_provider
                self._size_provider = None
                if provider is not None:
                    self._restore_size_limits(provider)
                    self._restore_size_limits = None


class SpectatorAimManager(object):
    def __init__(self, marker_controller=None, bigworld=None):
        self._marker_controller = marker_controller
        self._bigworld = bigworld
        self._current_vehicle_id = None
        self._is_active = False
        self._direction = None
        self._collision = None
        self._gun_index = None

    def activate(self, vehicle_id):
        if self._is_active and vehicle_id != self._current_vehicle_id:
            self._clear_marker()
        self._current_vehicle_id = vehicle_id
        self._is_active = True

    def deactivate(self):
        self._current_vehicle_id = None
        self._is_active = False

    enable = activate
    disable = deactivate

    def is_active(self):
        return self._is_active

    def set_marker_controller(self, controller):
        self._marker_controller = controller

    def _clear_marker(self):
        self._direction = self._collision = None
        self._gun_index = None
        if self._marker_controller is not None and hasattr(self._marker_controller, 'clear'):
            self._marker_controller.clear()

    def _get_vehicle_matrix(self, vehicle):
        vehicle_filter = getattr(vehicle, 'filter', None)
        bw = self._bigworld or BigWorld
        player = bw.player() if bw is not None else None
        if player is not None and getattr(player, 'isObserver', lambda: False)():
            attached = getattr(player, 'getVehicleAttached', lambda: None)()
            if attached is not None and attached.id == vehicle.id:
                getter = getattr(player, 'getObservedVehicleStabilisedMatrix', None)
                matrix = getter() if getter is not None else getattr(vehicle_filter, 'stabilisedMatrix', None)
                if matrix is not None:
                    return matrix
        matrix = getattr(vehicle_filter, 'bodyMatrix', None)
        return matrix if matrix is not None else vehicle.matrix

    def _get_shot_params(self, vehicle, shot):
        if getattr(vehicle, 'appearance', None) is None or not hasattr(vehicle, 'getAimParams'):
            return None
        descr = vehicle.typeDescriptor
        gun_offset = descr.activeGunShotPosition
        multi_gun = descr.gun.multiGun
        self._gun_index = None
        active_guns = ()
        if getattr(descr, 'isDualgunVehicle', False):
            active_guns = (vehicle.dualGunIndex,)
        elif multi_gun:
            from items.vehicle_mechanics_types import VehicleMechanicKeys
            twin_gun = vehicle.getVehicleMechanicComponent(VehicleMechanicKeys.TWIN_GUN)
            if twin_gun is not None:
                active_guns = twin_gun.getActiveGunIndexes()
        if multi_gun and len(active_guns) == 1:
            gun_index = active_guns[0]
            if gun_index < 0 or gun_index >= len(multi_gun):
                return None
            gun_offset = multi_gun[gun_index].shotPosition
            self._gun_index = gun_index
        turret_yaw, gun_pitch = vehicle.getAimParams()
        body_matrix = self._get_vehicle_matrix(vehicle)
        turret_matrix = Math.Matrix()
        turret_matrix.setRotateY(turret_yaw)
        turret_matrix.translation = descr.hull.turretPositions[0] + descr.chassis.hullPosition
        turret_matrix.postMultiply(Math.Matrix(body_matrix))
        position = turret_matrix.applyPoint(gun_offset)
        gun_matrix = Math.Matrix()
        gun_matrix.setRotateX(gun_pitch)
        gun_matrix.postMultiply(turret_matrix)
        velocity = gun_matrix.applyVector(Math.Vector3(0.0, 0.0, shot.speed))
        return position, velocity

    def _get_shot_descriptor(self, vehicle, shell_hint=None):
        descr = getattr(vehicle, 'typeDescriptor', None)
        shell_cd = getattr(getattr(vehicle, 'ownVehicle', None), 'currentShell', -1)
        if (shell_cd is None or shell_cd < 0) and shell_hint is not None:
            shell_cd = shell_hint
        if shell_cd is not None and shell_cd >= 0:
            for shot in getattr(getattr(descr, 'gun', None), 'shots', ()):
                if shot.shell.compactDescr == shell_cd:
                    return shot
            return None
        return getattr(descr, 'shot', None)

    def _match_server_shot(self, shots, shot, velocity):
        speed = math.sqrt(sum(component ** 2 for component in velocity))
        speed_tolerance = speed * 0.001
        if shot is not None and abs(shot.speed - speed) <= speed_tolerance:
            return shot
        matched = [candidate for candidate in shots if abs(candidate.speed - speed) <= speed_tolerance]
        if matched and len(set((candidate.gravity, candidate.maxDistance) for candidate in matched)) == 1:
            return matched[0]
        return shot

    def get_gun_marker_data(self, vehicle, raycast_distance=1000.0, server_marker=None, shell_hint=None):
        if vehicle is None or not getattr(vehicle, 'inWorld', False) or Math is None:
            return None
        descr = getattr(vehicle, 'typeDescriptor', None)
        if descr is None:
            return None
        from AvatarInputHandler import AimingSystems
        bw = self._bigworld or BigWorld
        player = bw.player()
        if player is None:
            return None
        shot = self._get_shot_descriptor(vehicle, shell_hint)
        if shot is None:
            shot = getattr(descr, 'shot', None)
        if server_marker is not None:
            shot = self._match_server_shot(getattr(descr.gun, 'shots', ()), shot, server_marker[1])
        if shot is None or shot.speed <= 0.0:
            return None
        if server_marker is not None:
            position = Math.Vector3(*server_marker[0])
            velocity = Math.Vector3(*server_marker[1])
            angle = server_marker[2] if server_marker[2] > 0.0 else descr.gun.shotDispersionAngle
        else:
            transform = self._get_shot_params(vehicle, shot)
            if transform is None:
                return None
            position, velocity = transform
            angle = descr.gun.shotDispersionAngle
            observed = getattr(player, 'observedVehicleData', {}).get(vehicle.id)
            if observed is not None and getattr(observed, 'dispAngle', 0.0) > 0.0:
                angle = observed.dispAngle
        min_bounds, max_bounds = player.arena.getSpaceBB()
        end, self._direction, self._collision, used_max = AimingSystems.getCappedShotTargetInfos(position, velocity, Math.Vector3(0.0, -shot.gravity, 0.0), shot, vehicle.id, min_bounds, max_bounds, AimingSystems.CollisionStrategy.COLLIDE_DYNAMIC_AND_STATIC)
        distance = shot.maxDistance if used_max else math.sqrt(sum((end[index] - position[index]) ** 2 for index in range(3)))
        return tuple(float(value) for value in end), calculate_dispersion_radius(angle, distance)

    def get_dispersion_size(self, vehicle, target_point):
        data = self.get_gun_marker_data(vehicle)
        return data[1] if data else 0.0

    def update_aim(self, vehicle=None, raycast_distance=1000.0, server_marker=None, shell_hint=None, relax_time=0.0):
        if not self._is_active:
            return None
        if vehicle is None or getattr(vehicle, 'id', None) != self._current_vehicle_id:
            self._clear_marker()
            return None
        data = self.get_gun_marker_data(vehicle, raycast_distance, server_marker, shell_hint)
        if data is None:
            self._clear_marker()
            return None
        if self._marker_controller is not None:
            if hasattr(self._marker_controller, 'update_ballistic_marker'):
                self._marker_controller.update_ballistic_marker(data[0], data[1], self._direction, self._collision, relax_time)
            else:
                self._marker_controller.update_marker(*data)
        return data


class SpectatorHudAdapter(object):
    # WoT 2.4.1.0 reserves 230 px for DamagePanel — 2026-10-27
    _ROW_OFFSET = 230.0 + 12.0

    def __init__(self):
        self._damage_key = None
        self._device_states = {}
        self._equipment_key = None
        self._equipment_items = {}
        self._equipment_signature = None
        self._equipment_state = {}
        self._consumables_layout = None
        self._consumables_stage = None
        self._consumables_padding = None
        self._consumables_bottom = 48.0
        self._consumables_defer = False
        self._indicators_layout = None

    def _restore_consumables_layout(self):
        layout = self._consumables_layout
        self._consumables_layout = None
        self._consumables_stage = None
        self._consumables_padding = None
        self._consumables_defer = False
        if layout is not None:
            panel, clip, damage, native_size, root = layout
            if root is None and getattr(panel, 'flashObject', None) is not clip:
                return
            try:
                clip.updateStage(*self._native_stage_size(clip, damage, native_size, root))
            except AttributeError:
                pass

    @staticmethod
    def _native_stage_size(clip, damage, fallback=None, root=None):
        try:
            # hitTestFix stores logical viewport dimensions after native relayout — 2026-12-03
            viewport = root.getChildByName(b'hitTestFix') if root is not None else None
            if viewport is not None and min(viewport.width, viewport.height) > 1.0:
                return float(viewport.width), float(viewport.height)
            stage = clip.stage
            height = float(damage.y) + float(getattr(damage, 'initedHeight', 0.0))
            if height <= float(damage.y):
                height = float(stage.stageHeight)
            return height * float(stage.stageWidth) / float(stage.stageHeight), height
        except Exception:
            if fallback is not None:
                return fallback
            raise

    @staticmethod
    def _place(clip, target_x, target_y):
        try:
            if abs(float(clip.x) - target_x) < 0.5 and abs(float(clip.y) - target_y) < 0.5:
                return
        except Exception:
            pass
        clip.x = target_x
        clip.y = target_y

    def _row_bottom(self, clip):
        bottom = None
        for index in range(15):
            renderer = clip.getRendererBySlotIdx(index)
            if renderer is None or not renderer.visible:
                continue
            anchor = getattr(renderer, 'hit', None) or getattr(renderer, 'iconLoader', None)
            if anchor is None:
                continue
            # Renderer bounds include hidden glow — 2026-10-28
            try:
                bounds = anchor.getBounds(clip)
            except Exception:
                continue
            if float(bounds.width) > 0 and float(bounds.height) > 0:
                value = float(bounds.y) + float(bounds.height)
                if bottom is None or value > bottom:
                    bottom = value
        if bottom is not None:
            self._consumables_bottom = bottom
        return self._consumables_bottom

    def _stage_padding(self, clip):
        if self._consumables_padding is None:
            # Bottom padding: 58 px stock, 86 px Halloween — 2026-10-31
            try:
                padding = float(clip.stage.stageHeight) - float(clip.y)
            except Exception:
                return 58.0
            if 0.0 < padding < 200.0:
                self._consumables_padding = padding
            else:
                return 58.0
        return self._consumables_padding

    @staticmethod
    def _reset_equipment_slots(panel):
        start = getattr(panel, '_HW_EQUIPMENT_START_IDX', None)
        end = getattr(panel, '_HW_EQUIPMENT_END_IDX', None)
        slots = []
        if start is not None and end is not None and getattr(panel, '_cds', None) is not None:
            # _resetEquipments skips event slots 3..5 — 2026-10-31
            slots = [index for index in range(start, end + 1) if index < len(panel._cds)]
            mask = 0
            for index in slots:
                panel._cds[index] = None
                mask |= 1 << index
            if hasattr(panel, '_mask'):
                panel._mask &= ~mask
            if slots and hasattr(panel, 'as_resetPassiveAbilitiesS'):
                panel.as_resetPassiveAbilitiesS(slots)
            if slots and hasattr(panel, 'as_resetS'):
                panel.as_resetS(slots)
        if hasattr(panel, '_resetEquipments'):
            panel._resetEquipments()
        else:
            panel._reset()

    def shift_consumables_left(self, panel, damage_panel, root=None):
        clip = getattr(panel, 'flashObject', None)
        damage = getattr(damage_panel, 'flashObject', None)
        layout = self._consumables_layout
        if root is not None:
            if layout is not None and layout[0] is panel and getattr(layout[1], 'x', None) is not None:
                clip = layout[1]
            else:
                clip = root.getChildByName(b'consumablesPanel') or clip
            damage = root.getChildByName(b'damagePanel') or damage
        if clip is None or damage is None:
            return
        if layout is not None and layout[1] is not clip:
            self._restore_consumables_layout()
        native_size = self._native_stage_size(clip, damage, root=root)
        padding = self._stage_padding(clip)
        target_x = float(damage.x) + self._ROW_OFFSET
        target_y = native_size[1] - 4.0 - self._row_bottom(clip)
        # Native redraws re-center the row from stage size — 2026-10-31
        self._place(clip, target_x, target_y)
        if self._consumables_defer:
            # Rebuilt row reports final width on the next frame — 2026-10-31
            self._consumables_defer = False
            self._consumables_layout = (panel, clip, damage, native_size, root)
            return
        stage_width = 2.0 * target_x + float(clip.basePanelWidth)
        stage_height = target_y + padding
        applied = self._consumables_stage
        if applied is not None and applied[0] is clip and abs(applied[1] - stage_width) < 0.5 and abs(applied[2] - stage_height) < 0.5:
            self._consumables_layout = (panel, clip, damage, native_size, root)
            return
        # updateStage per tick re-runs updatePosition and makes the whole row blink — 2026-10-28
        clip.updateStage(stage_width, stage_height)
        self._consumables_stage = (clip, stage_width, stage_height)
        self._consumables_layout = (panel, clip, damage, native_size, root)

    def reset(self):
        self._restore_indicators_layout()
        self._restore_consumables_layout()
        self.reset_vehicle()
        self._consumables_bottom = 48.0

    def reset_vehicle(self):
        for item in self._equipment_items.values():
            if hasattr(item, 'clear'):
                item.clear()
        self._damage_key = self._equipment_key = None
        self._device_states.clear()
        self._equipment_items.clear()
        self._equipment_state.clear()
        self._equipment_signature = None

    def _restore_indicators_layout(self):
        saved = self._indicators_layout
        self._indicators_layout = None
        if saved is None:
            return
        page, clip, native_x, native_y, applied_x, applied_y = saved
        if abs(getattr(clip, 'x', applied_x + 1.0) - applied_x) < 0.5:
            clip.x = native_x
        if abs(getattr(clip, 'y', applied_y + 1.0) - applied_y) < 0.5:
            clip.y = native_y

    def position_situation_indicators(self, page):
        root = page.flashObject
        if root is None:
            return
        saved = self._indicators_layout
        if saved is not None and saved[0] is page and getattr(saved[1], 'x', None) is not None:
            clip = saved[1]
        else:
            self._restore_indicators_layout()
            saved = None
            component = page.getComponent('situationIndicators')
            clip = root.getChildByName(b'situationIndicatorsPanel') or getattr(component, 'flashObject', None)
        wrapper = getattr(clip, 'wrapper', None)
        if wrapper is None:
            return
        bounds = wrapper.getBounds(clip)
        if min(bounds.width, bounds.height) <= 0.0:
            return
        equipment = root.getChildByName(b'consumablesPanel') or getattr(page.getComponent('consumablesPanel'), 'flashObject', None)
        damage = root.getChildByName(b'damagePanel') or getattr(page.getComponent('damagePanel'), 'flashObject', None)
        if equipment is None or damage is None:
            return
        x, y = float(clip.x), float(clip.y)
        native_x = saved[2] if saved is not None and abs(x - saved[4]) < 0.5 else x
        native_y = saved[3] if saved is not None and abs(y - saved[5]) < 0.5 else y
        target_x = float(damage.x) + self._ROW_OFFSET - float(bounds.x) * clip.scaleX
        target_y = float(equipment.y) - 8.0 - (float(bounds.y) + float(bounds.height)) * clip.scaleY
        self._place(clip, target_x, target_y)
        self._indicators_layout = (page, clip, native_x, native_y, target_x, target_y)

    def bind_damage_panel(self, panel, health, max_health=None, device_states=None, vehicle=None):
        if panel is None:
            return
        key = (id(panel), getattr(vehicle, 'id', None))
        max_hp = max_health if max_health and max_health > 0 else max(health, 1)
        progress = max(0, min(100, int(float(health) / max_hp * 100.0)))
        roles = list(_CREW)
        if vehicle is not None:
            from gui.battle_control import vehicle_getter
            roles = vehicle_getter.getCrewMainRolesWithIndexes(vehicle.typeDescriptor.type.crewRoles)
        if self._damage_key != key:
            if hasattr(panel, 'as_resetS'):
                panel.as_resetS()
            if hasattr(panel, 'hideStatusImmediate'):
                panel.hideStatusImmediate()
            if vehicle is not None and hasattr(panel, 'as_setupS'):
                import math
                descriptor = vehicle.typeDescriptor
                yaw_limits = vehicle_getter.getYawLimits(descriptor)
                yaw_degrees = (math.degrees(-yaw_limits[0]), math.degrees(yaw_limits[1])) if yaw_limits else None
                panel.as_setupS('%d / %d' % (max(0, health), max_hp), progress,
                                vehicle_getter.getVehicleIndicatorType(descriptor), roles, yaw_degrees,
                                vehicle_getter.hasTurretRotator(descriptor), vehicle.isWheeledTech,
                                True, vehicle.isTrackWithinTrack, vehicle.isAlive())
                if vehicle.isWheeledTech:
                    panel.as_setupWheeledS(descriptor.chassis.generalWheelsAnimatorConfig.getNonTrackWheelsCount())
                if hasattr(panel, '_updatePlayerInfo'):
                    panel._updatePlayerInfo(vehicle.id)
                indicator = getattr(panel, '_DamagePanel__tankIndicator', None)
                if indicator is not None:
                    indicator.setup(vehicle, yaw_limits)
            self._damage_key = key
            self._device_states = {}
        if hasattr(panel, 'as_updateHealthS'):
            panel.as_updateHealthS('%d / %d' % (max(0, health), max_hp), progress)
        devices = list(_BASE_DEVICES)
        if vehicle is not None and getattr(vehicle, 'isWheeledTech', False):
            config = vehicle.typeDescriptor.chassis.generalWheelsAnimatorConfig
            devices.extend('wheel%d' % index for index in range(config.getNonTrackWheelsCount()))
        else:
            devices.extend(_TRACKS)
            if vehicle is not None and getattr(vehicle, 'isTrackWithinTrack', False):
                devices.extend(('leftTrack1', 'rightTrack1'))
        valid = set(devices) | set(roles)
        for name, state in (device_states or {}).items():
            if name in valid and state in ('normal', 'critical', 'destroyed', 'repaired') and self._device_states.get(name) != state:
                panel.as_updateDeviceStateS(name, state)
                self._device_states[name] = state

    def bind_consumables_cooldowns(self, panel, vehicle_id, tracker, current_time, equipment_cds=None):
        if panel is None or tracker is None:
            return
        key = (id(panel), vehicle_id)
        snapshots = tracker.get_equipment_snapshot(vehicle_id, current_time)
        signature = tuple(sorted(set(row[1] for row in snapshots if row[1])))
        if key != self._equipment_key or signature != self._equipment_signature:
            for item in self._equipment_items.values():
                if hasattr(item, 'clear'):
                    item.clear()
            self._equipment_items.clear()
            self._equipment_state.clear()
            self._equipment_key = key
            self._equipment_signature = signature
            self._reset_equipment_slots(panel)
            self._consumables_defer = True
        if not signature:
            return
        import constants
        from items import vehicles
        try:
            from gui.battle_control.controllers.consumables.equipment_ctrl import EquipmentsReplayPlayer as item_factory
        except ImportError:
            from gui.battle_control.controllers.consumables.equipment_ctrl import EquipmentsController as item_factory
        active_stage = getattr(getattr(constants, 'EQUIPMENT_STAGES', None), 'ACTIVE', None)
        empty_slots = 0
        touched = False
        for index, item_cd, quantity, stage, remaining, total in snapshots:
            if not item_cd:
                empty_slots += 1
                if panel._cds.count(0) < empty_slots:
                    panel._onEquipmentAdded(0, None)
                    touched = True
                continue
            remaining = max(0.0, remaining)
            state = (quantity, stage, int(remaining), int(total))
            item = self._equipment_items.get(item_cd)
            previous = self._equipment_state.get(item_cd)
            created = False
            if item is None:
                descriptor = vehicles.getItemByCompactDescr(item_cd)
                if descriptor is None:
                    continue
                item = item_factory.createItem(descriptor, quantity, stage, remaining, total)
                if item is None:
                    continue
                self._equipment_items[item_cd] = item
                created = True
            if created or item_cd not in panel._cds:
                item.update(quantity, stage, remaining, total)
                self._equipment_state[item_cd] = state
                panel._onEquipmentAdded(item_cd, item)
                panel._onEquipmentCooldownTime(item_cd, state[2], stage == active_stage, False)
                touched = True
            elif previous != state:
                self._equipment_state[item_cd] = state
                if previous is None or previous[:2] != state[:2] or previous[3] != state[3] or (state[2] == 0 and previous[2] > 0):
                    item.update(quantity, stage, remaining, total)
                    panel._onEquipmentUpdated(item_cd, item)
                    panel._onEquipmentCooldownTime(item_cd, state[2], stage == active_stage, False)
                else:
                    # Full update restarts the cooldown flash — 2026-10-28
                    panel._onEquipmentCooldownTime(item_cd, state[2], stage == active_stage, False)
            if item_cd in panel._cds and hasattr(panel, '_onEquipmentCooldownInPercent') and (remaining > 0.0 or previous != state):
                percent = max(0.0, min(100.0, 100.0 * (total - remaining) / total)) if total > 0 else 100.0
                panel._onEquipmentCooldownInPercent(item_cd, percent)
        if touched and hasattr(panel, 'as_showEquipmentSlotsS'):
            # Adding an empty slot hides the equipment row — 2026-10-28
            panel.as_showEquipmentSlotsS(True)

    bind_consumables_panel = bind_consumables_cooldowns

    def prevent_consumables_hide(self, page):
        if page is not None and hasattr(page, '_setComponentsVisibility'):
            page._setComponentsVisibility(visible={'consumablesPanel', 'damagePanel'}, hidden=set())

class SpectatorReloadDisplay(object):
    def __init__(self):
        self._text = None
        self._value = None

    def update(self, vehicle_id, tracker, current_time, show_reload=True, show_equipment_unknown=False, show_shell_unknown=False):
        text = []
        if show_reload:
            if not tracker.has_reload(vehicle_id):
                text.append(u'Перезарядка: немає даних')
            else:
                remaining = display_reload_seconds(tracker.get_actual_reload(vehicle_id, current_time)[0])
                estimated = tracker.is_reload_estimated(vehicle_id)
                if remaining > 0.0:
                    text.append(u'Перезарядка: %s%.1f с' % (u'≈' if estimated else u'', remaining))
                else:
                    text.append(u'Перезарядка: немає даних' if estimated else u'Перезарядку завершено')
        if show_equipment_unknown:
            text.append(u'Спорядження: немає даних')
        if show_shell_unknown:
            text.append(u'Снаряд: немає даних')
        if not text:
            self.clear()
            return
        value = u'\n'.join(text)
        if value == self._value:
            return
        import GUI
        if self._text is None:
            component = GUI.Text(u'')
            component.font = 'system_medium.font'
            component.horizontalAnchor = GUI.Simple.eHAnchor.CENTER
            component.verticalAnchor = GUI.Simple.eVAnchor.TOP
            component.position = (0.0, -0.12, 0.5)
            component.colour = (255, 255, 255, 255)
            component.multiline = True
            GUI.addRoot(component)
            self._text = component
        self._text.text = value
        self._value = value

    def clear(self):
        if self._text is not None:
            import GUI
            GUI.delRoot(self._text)
            self._text = None
        self._value = None


_logged_errors = set()


def _report_error(component):
    if component not in _logged_errors:
        _logged_errors.add(component)
        try:
            from debug_utils import LOG_ERROR, LOG_CURRENT_EXCEPTION
            LOG_ERROR('[SpectatorHUD] %s' % component)
            LOG_CURRENT_EXCEPTION()
        except ImportError:
            pass


def _run_hud_step(name, action):
    try:
        return action()
    except Exception:
        _report_error(name)


def _refresh_crosshair_view(player):
    shared = getattr(getattr(player, 'guiSessionProvider', None), 'shared', None)
    crosshair = getattr(shared, 'crosshair', None)
    if crosshair is None:
        return
    mode = getattr(getattr(player, 'inputHandler', None), 'ctrlModeName', 'postmortem')
    handler = getattr(crosshair, '_CrosshairDataProxy__onAvatarControlModeChanged', None)
    if handler is not None:
        handler(mode)
    elif not getattr(player, 'isVehicleAlive', False) and hasattr(crosshair, 'onCrosshairViewChanged'):
        crosshair.onCrosshairViewChanged(CROSSHAIR_VIEW_ID.ARCADE if _aim_manager.is_active() and _CONFIG.get('show_teammate_reticle', True) else CROSSHAIR_VIEW_ID.POSTMORTEM)


_DEFAULT_CONFIG = {
    'enabled': True,
    'show_teammate_reticle': True,
    'show_actual_reload': True,
    'show_module_damage': True,
    'show_consumables_cooldown': True,
    'raycast_distance': 1000.0,
    'update_rate_fps': 0
}

_CONFIG = dict(_DEFAULT_CONFIG)
_CONFIG_DIR = os.path.join('mods', 'configs', 'spectator_teammate_hud')
_CONFIG_PATH = os.path.join(_CONFIG_DIR, 'config.json')

_reload_display = SpectatorReloadDisplay()
_orig_updateVehicleAmmo = None
_orig_resetVehicleAmmo = None
_orig_damage_panel_controlling = None
_tracker = TeammateTracker()
_crosshair_adapter = NativeCrosshairMarkerAdapter()
_aim_manager = SpectatorAimManager(marker_controller=_crosshair_adapter)
_hud_adapter = SpectatorHudAdapter()
_aim_callback_id = None
_active_battle_page = None
_last_hud_update_time = 0.0
_ammo_plugin = None
_ammo_render_key = None
_reload_render_key = None
_plugin_hooks = []
_crew_buff_status_id = None


def _controlled_vehicle_id(player, fallback=None):
    shared = getattr(getattr(player, 'guiSessionProvider', None), 'shared', None)
    state = getattr(shared, 'vehicleState', None)
    if state is not None and hasattr(state, 'getControllingVehicleID'):
        return state.getControllingVehicleID()
    return fallback


def _spectator_shot(vehicle, require_known=False):
    descriptor = getattr(vehicle, 'typeDescriptor', None)
    if descriptor is None:
        return None
    shots = getattr(descriptor.gun, 'shots', ())
    current = getattr(getattr(vehicle, 'ownVehicle', None), 'currentShell', -1)
    if current is None or current < 0:
        if _aim_manager.is_active() and _aim_manager._current_vehicle_id == vehicle.id:
            current = _tracker.get_shell_hint(vehicle.id)
    for shot in shots:
        if getattr(shot.shell, 'compactDescr', None) == current:
            return shot
    if current is not None and current >= 0:
        return None
    if require_known and len(shots) > 1:
        return None
    return shots[0] if len(shots) == 1 else descriptor.shot


def _spectator_shot_result(marker, exclude_team, multiplier):
    from AvatarInputHandler import gun_marker_ctrl
    from aih_constants import SHOT_RESULT
    from constants import SHELL_TYPES, SHELL_MECHANICS_TYPE
    collision = marker.collData
    vehicle = _get_vehicle_entity(_aim_manager._current_vehicle_id)
    if collision is None or vehicle is None:
        return SHOT_RESULT.UNDEFINED
    entity = collision.entity
    if getattr(entity, 'health', 0) <= 0 or entity.publicInfo['team'] == exclude_team:
        return SHOT_RESULT.UNDEFINED
    shot = _spectator_shot(vehicle, require_known=True)
    if shot is None:
        return SHOT_RESULT.UNDEFINED
    resolver = gun_marker_ctrl._CrosshairShotResults
    details = resolver._getAllCollisionDetails(marker.position, marker.direction, entity)
    if details is None:
        return SHOT_RESULT.UNDEFINED
    distance = (marker.position - Math.Vector3(vehicle.position)).length
    power = gun_marker_ctrl.computePiercingPowerAtDist(shot.piercingPower, distance, shot.maxDistance, multiplier)
    shell = shot.shell
    low, high = resolver._computePiercingPowerRandomization(shell)
    if shell.kind == SHELL_TYPES.HIGH_EXPLOSIVE and shell.type.mechanics == SHELL_MECHANICS_TYPE.MODERN:
        calculate = resolver._CrosshairShotResults__shotResultModernHE
    else:
        calculate = resolver._CrosshairShotResults__shotResultDefault
    return calculate(marker, details, power, shell, low, high, entity)


def _render_spectator_reload(plugin):
    global _reload_render_key
    parent = plugin._parentObj
    vehicle_id = _aim_manager._current_vehicle_id
    now = BigWorld.serverTime()
    remaining, base, reloading, clip = _tracker.get_actual_reload(vehicle_id, now)
    known = _tracker.has_reload(vehicle_id) and not _tracker.is_reload_estimated(vehicle_id) and _CONFIG.get('show_actual_reload', True)
    if not known:
        frame = (vehicle_id, -1.0, 0.0, 0.0, False)
    else:
        actual = display_reload_seconds(remaining)
        if base > 0.0:
            actual = min(actual, base)
        frame = (vehicle_id, actual, base, max(0.0, base - actual), bool(reloading))
    if frame == _reload_render_key:
        return
    _reload_render_key = frame
    parent.as_setReloadingS(frame[1], frame[2], frame[3], frame[4], False)


def _render_spectator_ammo(plugin):
    global _ammo_render_key
    vehicle = _get_vehicle_entity(_aim_manager._current_vehicle_id)
    parent = plugin._parentObj
    descriptor = getattr(vehicle, 'typeDescriptor', None)
    key = (id(plugin), getattr(vehicle, 'id', None), id(descriptor), id(getattr(descriptor, 'gun', None)))
    if key != _ammo_render_key:
        callback = getattr(plugin, '_AmmoPlugin__autoReloadCallbackID', None)
        if callback is not None:
            BigWorld.cancelCallback(callback)
            plugin._AmmoPlugin__autoReloadCallbackID = None
        if descriptor is not None:
            from gui.battle_control.controllers.consumables.ammo_ctrl import _GunSettings
            from gui.Scaleform.daapi.view.battle.shared.crosshair.plugins import _createAmmoSettings
            settings = _createAmmoSettings(_GunSettings.fromVehicle(vehicle.id, vehicle.typeDescriptor))
            parent.as_setClipParamsS(settings.getClipCapacity(), settings.getBurstSize(), settings.reloadingType)
        else:
            from gui.Scaleform.genConsts.CLIP_RELOADING_TYPES import CLIP_RELOADING_TYPES
            parent.as_setClipParamsS(1, 1, CLIP_RELOADING_TYPES.HIDDEN)
        parent.as_setAmmoStockS(-1, -1, 'normal', False)
        parent.as_setAutoloaderReloadingS(0.0, 0.0)
        parent.as_autoloaderUpdateS(0.0, 0.0, isTimerOn=False)
        parent.as_hideBoostS(False)
        parent.as_setIsInControllableReloadS(False)
        parent.as_setShellChangeTimeS(False, '')
        _ammo_render_key = key
    _render_spectator_reload(plugin)


def _spectator_plugin_active():
    if not _aim_manager._is_active or not _CONFIG.get('enabled', True):
        return False
    player = BigWorld.player() if BigWorld is not None else None
    return player is not None and not getattr(player, 'isVehicleAlive', True)


def _ammo_plugin_hook(original):
    def handler(plugin, *args, **kwargs):
        global _ammo_plugin
        _ammo_plugin = weakref.ref(plugin)
        if _spectator_plugin_active():
            return _run_hud_step('native spectator reload', lambda: _render_spectator_ammo(plugin))
        return original(plugin, *args, **kwargs)
    return handler


def _marker_argument(args, kwargs):
    if args:
        return args[0]
    for name in ('gunMarker', 'marker', 'gunMarkerState'):
        if name in kwargs:
            return kwargs[name]
    return None


def _shot_plugin_hook(original):
    # Mode subclasses pass gunMarker= via super(); rejecting keywords aborts VehicleGunRotator.start() — 2026-11-14
    def handler(plugin, *args, **kwargs):
        if _spectator_plugin_active() and _CONFIG.get('show_teammate_reticle', True):
            try:
                return _spectator_shot_result(_marker_argument(args, kwargs),
                                              getattr(plugin, '_ShotResultIndicatorPlugin__playerTeam', 0), 1.0)
            except Exception:
                _report_error('spectator penetration')
        try:
            return original(plugin, *args, **kwargs)
        except Exception:
            _report_error('native penetration')
            try:
                from aih_constants import SHOT_RESULT
                return SHOT_RESULT.UNDEFINED
            except Exception:
                return 1
    return handler


def _shot_marker_hook(original):
    def handler(plugin, marker_type, marker, support, *args, **kwargs):
        if _spectator_plugin_active() and _CONFIG.get('show_teammate_reticle', True):
            try:
                result = plugin._getShotResolverResult(marker)
                colors = getattr(plugin, '_ShotResultIndicatorPlugin__colors', None)
                if colors is not None:
                    return plugin._parentObj.setGunMarkerColor(marker_type, colors[result])
                return
            except Exception:
                _report_error('spectator marker color')
        return original(plugin, marker_type, marker, support, *args, **kwargs)
    return handler


def _crew_status_hook(original, buff_status):
    def handler(panel, status_id, duration, animated, *args, **kwargs):
        if status_id == buff_status and _spectator_plugin_active() and _CONFIG.get('show_module_damage', True):
            try:
                return panel.as_hideStatusS(status_id, False)
            except Exception:
                _report_error('crew status color')
        return original(panel, status_id, duration, animated, *args, **kwargs)
    return handler

_orig_updateVehicleGunReloadTime = None
_orig_showVehicleDamageInfo = None
_orig_onBecomeNonPlayer = None
_orig_showShooting = None
_orig_updateGunMarker = None
_orig_updateVehicleSetting = None
_orig_switchVehicle = None
_orig_getCrosshairViewIDByCtrlMode = None
_orig_page_populate = None
_orig_page_dispose = None
_orig_page_switchToPostmortem = None
_orig_pm_enable = None
_orig_pm_disable = None
_orig_dfc_enable = None
_orig_dfc_disable = None


def _load_config():
    global _CONFIG
    try:
        if not os.path.isdir(_CONFIG_DIR):
            os.makedirs(_CONFIG_DIR)
        if os.path.isfile(_CONFIG_PATH):
            with open(_CONFIG_PATH, 'rb') as fp:
                data = json.loads(fp.read())
                if isinstance(data, dict):
                    _CONFIG.update(data)
        else:
            with open(_CONFIG_PATH, 'wb') as fp:
                fp.write(json.dumps(_DEFAULT_CONFIG, indent=4))
    except Exception:
        pass


def _ticker_delay():
    try:
        rate = int(_CONFIG.get('update_rate_fps', 0))
    except (TypeError, ValueError):
        rate = 0
    if rate <= 0:
        return 0.0
    return 1.0 / float(min(240, max(1, rate)))


def _aim_tick():
    global _aim_callback_id, _last_hud_update_time
    _aim_callback_id = None
    if not _aim_manager.is_active():
        return
    player = BigWorld.player() if BigWorld is not None else None
    if player is None or getattr(player, 'isVehicleAlive', False) or not _CONFIG.get('enabled', True):
        _on_spectate_stop()
        return
    if not _is_supported_battle():
        _on_spectate_stop()
        return
    vehicle_id = _aim_manager._current_vehicle_id
    controlled_id = _controlled_vehicle_id(player, vehicle_id)
    if controlled_id != vehicle_id:
        _on_spectate_vehicle(controlled_id)
        return
    vehicle = _get_vehicle_entity(vehicle_id)
    now = BigWorld.serverTime()
    relax = None
    if vehicle is not None and getattr(vehicle, 'inWorld', False):
        if hasattr(vehicle, 'isAlive') and not vehicle.isAlive():
            _on_spectate_stop()
            return
        if _CONFIG.get('show_teammate_reticle', True):
            server_marker = _tracker.get_server_gun_marker(vehicle_id, now)
            relax = _ticker_delay()
            marker = _run_hud_step('reticle', lambda: _aim_manager.update_aim(vehicle, server_marker=server_marker, shell_hint=_tracker.get_shell_hint(vehicle_id), relax_time=relax))
            if marker is None:
                _run_hud_step('missing aim cleanup', _crosshair_adapter.clear)
    else:
        _run_hud_step('unavailable vehicle cleanup', _crosshair_adapter.clear)
    if now - _last_hud_update_time >= 0.1 or now < _last_hud_update_time:
        _last_hud_update_time = now
        _update_spectator_hud(vehicle_id)
    if _aim_manager.is_active():
        _aim_callback_id = BigWorld.callback(relax if relax is not None else _ticker_delay(), _aim_tick)


def _start_aim_ticker():
    global _aim_callback_id
    if _aim_callback_id is None and BigWorld is not None and hasattr(BigWorld, 'callback'):
        _aim_callback_id = BigWorld.callback(_ticker_delay(), _aim_tick)


def _stop_aim_ticker():
    global _aim_callback_id
    if _aim_callback_id is not None:
        try:
            if BigWorld is not None and hasattr(BigWorld, 'cancelCallback'):
                BigWorld.cancelCallback(_aim_callback_id)
        except Exception:
            pass
        _aim_callback_id = None


def _update_spectator_damage_panel(vehicle_id, page=None):
    if page is None and _active_battle_page is not None:
        page = _active_battle_page()
    vehicle = _get_vehicle_entity(vehicle_id)
    if page is None or vehicle is None or not getattr(vehicle, 'inWorld', False):
        return
    panel = page.getComponent('damagePanel')
    if panel is not None:
        _hud_adapter.bind_damage_panel(panel, vehicle.health, max_health=vehicle.typeDescriptor.maxHealth, device_states=_tracker.get_devices(vehicle_id), vehicle=vehicle)
        if _crew_buff_status_id is not None:
            panel.as_hideStatusS(_crew_buff_status_id, False)


def _update_spectator_hud(vehicle_id):
    if vehicle_id is None or vehicle_id <= 0:
        return
    page = _active_battle_page() if _active_battle_page is not None else None
    now = BigWorld.serverTime() if BigWorld is not None else 0.0
    plugin = _ammo_plugin() if _ammo_plugin is not None else None
    if plugin is not None and _spectator_plugin_active():
        _run_hud_step('native spectator ammo', lambda: _render_spectator_ammo(plugin))
    if _CONFIG.get('show_module_damage', True):
        _run_hud_step('modules', lambda: _update_spectator_damage_panel(vehicle_id, page))
    show_equipment = _CONFIG.get('show_consumables_cooldown', True)
    if show_equipment and page is not None:
        panel = page.getComponent('consumablesPanel')
        _run_hud_step('equipment', lambda: _hud_adapter.bind_consumables_cooldowns(panel, vehicle_id, _tracker, now))
        _run_hud_step('equipment layout', lambda: _hud_adapter.shift_consumables_left(panel, page.getComponent('damagePanel'), page.flashObject))
    if page is not None:
        _run_hud_step('situation indicators layout', lambda: _hud_adapter.position_situation_indicators(page))
    unknown_equipment = show_equipment and not any(row[1] for row in _tracker.get_equipment_snapshot(vehicle_id, now))
    vehicle = _get_vehicle_entity(vehicle_id)
    unknown_shell = _CONFIG.get('show_teammate_reticle', True) and vehicle is not None and _spectator_shot(vehicle, require_known=True) is None
    _run_hud_step('reload display', lambda: _reload_display.update(vehicle_id, _tracker, now, _CONFIG.get('show_actual_reload', True), unknown_equipment, unknown_shell))


def owns_equipment_layout():
    return _aim_manager.is_active() and _CONFIG.get('enabled', True) and _CONFIG.get('show_consumables_cooldown', True)


def owns_panel_layout(panel):
    if panel == 'situationIndicators':
        return _aim_manager.is_active() and _CONFIG.get('enabled', True)
    return panel == 'consumablesPanel' and owns_equipment_layout()


def _is_supported_battle():
    try:
        from constants import ARENA_GUI_TYPE
        player = BigWorld.player() if BigWorld is not None else None
        arena = getattr(player, 'arena', None)
        if arena is None:
            return False
        return getattr(arena, 'guiType', None) in ARENA_GUI_TYPE.RANDOM_RANGE
    except Exception:
        return False


def _on_spectate_vehicle(vehicle_id):
    if not _is_supported_battle():
        _on_spectate_stop()
        return
    if vehicle_id is None or vehicle_id <= 0:
        _on_spectate_stop()
        return
    if not _CONFIG.get('enabled', True):
        return
    player = BigWorld.player() if BigWorld is not None else None
    if player is None or getattr(player, 'isVehicleAlive', False) or vehicle_id == getattr(player, 'playerVehicleID', None):
        _on_spectate_stop()
        return
    info = getattr(getattr(player, 'arena', None), 'vehicles', {}).get(vehicle_id, {})
    if info and info.get('team') != getattr(player, 'team', info.get('team')):
        _on_spectate_stop()
        return
    vehicle = _get_vehicle_entity(vehicle_id)
    if vehicle is not None and hasattr(vehicle, 'isAlive') and not vehicle.isAlive():
        _on_spectate_stop()
        return
    if _aim_manager._current_vehicle_id != vehicle_id:
        _run_hud_step('vehicle marker reset', _crosshair_adapter.clear)
        _run_hud_step('vehicle panels reset', _hud_adapter.reset_vehicle)
        _run_hud_step('vehicle reload reset', _reload_display.clear)
        global _ammo_render_key, _reload_render_key, _last_hud_update_time
        _ammo_render_key = None
        _reload_render_key = None
        _last_hud_update_time = 0.0
        page = _active_battle_page() if _active_battle_page is not None else None
        panel = page.getComponent('consumablesPanel') if page is not None else None
        if panel is not None and hasattr(panel, '_resetAmmo'):
            _run_hud_step('previous ammo cleanup', panel._resetAmmo)
    _aim_manager.enable(vehicle_id)
    _run_hud_step('crosshair view', lambda: _refresh_crosshair_view(player))
    page = _active_battle_page() if _active_battle_page is not None else None
    if page is not None and _CONFIG.get('show_consumables_cooldown', True):
        _run_hud_step('panel visibility', lambda: _hud_adapter.prevent_consumables_hide(page))
    _update_spectator_hud(vehicle_id)
    _start_aim_ticker()


def _on_spectate_stop():
    global _ammo_render_key, _reload_render_key
    _ammo_render_key = None
    _reload_render_key = None
    was_active = _aim_manager.is_active()
    _stop_aim_ticker()
    _aim_manager.disable()
    _run_hud_step('marker cleanup', _crosshair_adapter.clear)
    _run_hud_step('reload cleanup', _reload_display.clear)
    _run_hud_step('equipment cleanup', _hud_adapter.reset)
    player = BigWorld.player() if BigWorld is not None else None
    if was_active and player is not None:
        _run_hud_step('crosshair restore', lambda: _refresh_crosshair_view(player))
        plugin = _ammo_plugin() if _ammo_plugin is not None else None
        provider = getattr(player, 'guiSessionProvider', None)
        ammo = getattr(getattr(provider, 'shared', None), 'ammo', None)
        if plugin is not None and ammo is not None:
            _run_hud_step('native ammo restore', lambda: plugin._AmmoPlugin__setup(ammo, getattr(provider, 'isReplayPlaying', False)))


def _hooked_switchVehicle(self, vehicleID):
    res = _orig_switchVehicle(self, vehicleID)
    try:
        if _CONFIG.get('enabled', True):
            player = BigWorld.player() if (BigWorld is not None and hasattr(BigWorld, 'player')) else None
            player_veh_id = getattr(player, 'playerVehicleID', None) if player is not None else None
            is_alive = getattr(player, 'isVehicleAlive', True) if player is not None else True
            if not is_alive and vehicleID is not None and vehicleID > 0 and vehicleID != player_veh_id:
                _on_spectate_vehicle(_controlled_vehicle_id(player, vehicleID))
            else:
                _on_spectate_stop()
    except Exception:
        pass
    return res


def _hooked_getCrosshairViewIDByCtrlMode(ctrlMode):
    try:
        if _CONFIG.get('enabled', True) and _CONFIG.get('show_teammate_reticle', True):
            player = BigWorld.player() if BigWorld is not None else None
            if _aim_manager.is_active() and player is not None and not getattr(player, 'isVehicleAlive', True) and ctrlMode in ('postmortem', 'deathfreecam', 'respawnDeath'):
                return CROSSHAIR_VIEW_ID.ARCADE
    except Exception:
        pass
    return _orig_getCrosshairViewIDByCtrlMode(ctrlMode)


def _hooked_page_populate(self):
    res = _orig_page_populate(self)
    try:
        global _active_battle_page
        _active_battle_page = weakref.ref(self)
        _logged_errors.clear()
    except Exception:
        pass
    return res


def _hooked_page_dispose(self):
    try:
        _on_spectate_stop()
        global _active_battle_page
        _active_battle_page = None
    except Exception:
        pass
    return _orig_page_dispose(self)


def _hooked_page_switchToPostmortem(self):
    res = _orig_page_switchToPostmortem(self)
    try:
        if _CONFIG.get('enabled', True) and _CONFIG.get('show_consumables_cooldown', True) and _aim_manager.is_active():
            _hud_adapter.prevent_consumables_hide(self)
    except Exception:
        pass
    return res


def _hooked_updateVehicleGunReloadTime(self, vehicleID, timeLeft, baseTime, clipTime=None):
    result = _orig_updateVehicleGunReloadTime(self, vehicleID, timeLeft, baseTime, clipTime)
    try:
        if _CONFIG.get('enabled', True):
            _tracker.record_reload(vehicleID, BigWorld.serverTime(), timeLeft, baseTime, clipTime)
            if _aim_manager.is_active() and _aim_manager._current_vehicle_id == vehicleID:
                _update_spectator_hud(vehicleID)
    except Exception:
        _report_error('reload packet')
    return result


def _hooked_showVehicleDamageInfo(self, vehicleID, damageIndex, extraIndex, entityID, equipmentID, ignoreMessages=False):
    result = _orig_showVehicleDamageInfo(self, vehicleID, damageIndex, extraIndex, entityID, equipmentID, ignoreMessages)
    try:
        if _CONFIG.get('enabled', True) and extraIndex:
            import constants
            info = getattr(getattr(self, 'arena', None), 'vehicles', {}).get(vehicleID, {})
            descriptor = info.get('vehicleType', getattr(self, 'vehicleTypeDescriptor', None))
            extras = getattr(descriptor, 'extras', ())
            extra = extras.get(extraIndex) if hasattr(extras, 'get') else extras[extraIndex]
            name = extra.name
            if name.endswith('Health'):
                name = name[:-6]
            code = constants.DAMAGE_INFO_CODES[damageIndex]
            state = None
            if 'REPAIRED_TO_CRITICAL' in code or 'CRITICAL' in code:
                state = 'critical'
            elif 'DESTROYED' in code or 'TANKMAN_HIT' in code:
                state = 'destroyed'
            elif code in ('DEVICE_REPAIRED', 'TANKMAN_RESTORED') or 'NORMAL' in code:
                state = 'normal'
            if state is not None:
                _tracker.record_device_state(vehicleID, name, state)
            if _aim_manager.is_active() and _aim_manager._current_vehicle_id == vehicleID:
                _run_hud_step('damage event', lambda: _update_spectator_damage_panel(vehicleID))
    except Exception:
        _report_error('damage packet')
    return result


def _hooked_onBecomeNonPlayer(self):
    try:
        _on_spectate_stop()
        _tracker.clear()
        global _active_battle_page
        _active_battle_page = None
    except Exception:
        pass
    return _orig_onBecomeNonPlayer(self)


_UNSUPPORTED_RELOAD_TAGS = frozenset(('dualGun', 'twinGun', 'autoreload', 'autoShoot', 'controllableReload', 'extraShot'))


def _hooked_showShooting(self, *args, **kwargs):
    result = _orig_showShooting(self, *args, **kwargs)
    try:
        if _CONFIG.get('enabled', True):
            gun = self.typeDescriptor.gun
            clip = getattr(gun, 'clip', (1, 0.0))
            size = getattr(clip, 'size', clip[0] if isinstance(clip, (tuple, list)) else 1)
            unsupported = _UNSUPPORTED_RELOAD_TAGS.intersection(getattr(gun, 'tags', ()))
            if getattr(self, 'isStarted', True) and size == 1 and not unsupported and not getattr(gun, 'reloadTimes', None) and gun.reloadTime > 0.0:
                _tracker.record_shot(self.id, BigWorld.serverTime(), gun.reloadTime)
    except Exception:
        _report_error('shot estimate')
    return result


def _hooked_pm_enable(self, **args):
    res = _orig_pm_enable(self, **args)
    try:
        if _CONFIG.get('enabled', True):
            target_veh_id = getattr(self, 'curVehicleID', None)
            player = BigWorld.player() if (BigWorld is not None and hasattr(BigWorld, 'player')) else None
            player_veh_id = getattr(player, 'playerVehicleID', None) if player is not None else None
            is_self = getattr(self, 'isSelfVehicle', False)
            is_self = is_self() if callable(is_self) else is_self
            if target_veh_id is not None and target_veh_id > 0 and target_veh_id != player_veh_id and not is_self:
                _on_spectate_vehicle(target_veh_id)
            else:
                _on_spectate_stop()
    except Exception:
        pass
    return res


def _hooked_pm_disable(self):
    try:
        _on_spectate_stop()
    except Exception:
        pass
    return _orig_pm_disable(self)


def _hooked_dfc_enable(self, **args):
    res = _orig_dfc_enable(self, **args)
    try:
        if _CONFIG.get('enabled', True):
            cur_veh_id = args.get('curVehicleID')
            player = BigWorld.player() if (BigWorld is not None and hasattr(BigWorld, 'player')) else None
            player_veh_id = getattr(player, 'playerVehicleID', None) if player is not None else None
            cur_veh_id = _controlled_vehicle_id(player)
            is_attached = True
            if hasattr(self, 'isAttachedOnVehicle'):
                try:
                    is_attached = bool(self.isAttachedOnVehicle(cur_veh_id))
                except Exception:
                    is_attached = True
            if cur_veh_id is not None and cur_veh_id > 0 and cur_veh_id != player_veh_id and is_attached:
                _on_spectate_vehicle(cur_veh_id)
            else:
                _on_spectate_stop()
    except Exception:
        pass
    return res


def _hooked_dfc_disable(self):
    try:
        _on_spectate_stop()
    except Exception:
        pass
    return _orig_dfc_disable(self)



def _hooked_damage_panel_controlling(self, vehicle):
    result = _orig_damage_panel_controlling(self, vehicle)
    if _aim_manager.is_active() and _aim_manager._current_vehicle_id == vehicle.id:
        _hud_adapter._damage_key = None
        _run_hud_step('module restore', lambda: _update_spectator_damage_panel(vehicle.id))
    return result


def _hooked_resetVehicleAmmo(self, oldCompactDescr, newCompactDescr, quantity, stage, timeRemaining, totalTime, index):
    result = _orig_resetVehicleAmmo(self, oldCompactDescr, newCompactDescr, quantity, stage, timeRemaining, totalTime, index)
    try:
        if _CONFIG.get('enabled', True):
            attached = self.getVehicleAttached() if hasattr(self, 'getVehicleAttached') else None
            vehicle_id = attached.id if attached is not None else self.playerVehicleID
            _tracker.replace_equipment(vehicle_id, oldCompactDescr, newCompactDescr, quantity, stage, timeRemaining, totalTime, index, BigWorld.serverTime())
            if _aim_manager.is_active() and _aim_manager._current_vehicle_id == vehicle_id:
                _update_spectator_hud(vehicle_id)
    except Exception:
        _report_error('equipment reset packet')
    return result


def _hooked_updateVehicleAmmo(self, vehicleID, compactDescr, quantity, quantityInClipOrNextStage, previousStage, timeRemaining, totalTime, index=0):
    result = _orig_updateVehicleAmmo(self, vehicleID, compactDescr, quantity, quantityInClipOrNextStage, previousStage, timeRemaining, totalTime, index)
    try:
        if _CONFIG.get('enabled', True):
            from items import ITEM_TYPE_INDICES, getTypeOfCompactDescr
            item_type = getTypeOfCompactDescr(compactDescr) if compactDescr else None
            if not compactDescr or item_type == ITEM_TYPE_INDICES['equipment']:
                _tracker.record_equipment(vehicleID, compactDescr, quantity, quantityInClipOrNextStage, timeRemaining, totalTime, index, BigWorld.serverTime())
                if _aim_manager.is_active() and _aim_manager._current_vehicle_id == vehicleID:
                    _update_spectator_hud(vehicleID)
    except Exception:
        _report_error('equipment packet')
    return result


def _hooked_updateVehicleSetting(self, vehicleID, code, value):
    result = _orig_updateVehicleSetting(self, vehicleID, code, value)
    if not getattr(self, 'isVehicleAlive', True) and _CONFIG.get('enabled', True):
        try:
            from constants import VEHICLE_SETTING
            if code == VEHICLE_SETTING.CURRENT_SHELLS:
                _tracker.record_shell_hint(vehicleID, value, BigWorld.serverTime())
        except Exception:
            _report_error('current shell packet')
    return result


def _hooked_updateGunMarker(self, vehicleID, shotPos, shotVec, dispersionAngle):
    if not getattr(self, 'isVehicleAlive', True) and _CONFIG.get('enabled', True):
        try:
            _tracker.record_gun_marker(vehicleID, BigWorld.serverTime(), shotPos, shotVec, dispersionAngle)
        except Exception:
            _report_error('gun marker packet')
    return _orig_updateGunMarker(self, vehicleID, shotPos, shotVec, dispersionAngle)


def init():
    global _orig_updateVehicleAmmo, _orig_resetVehicleAmmo, _orig_damage_panel_controlling
    global _orig_updateVehicleSetting
    global _orig_updateVehicleGunReloadTime
    global _orig_showVehicleDamageInfo
    global _orig_onBecomeNonPlayer
    global _orig_showShooting
    global _orig_updateGunMarker
    global _orig_switchVehicle
    global _orig_getCrosshairViewIDByCtrlMode
    global _orig_page_populate
    global _orig_page_dispose
    global _orig_page_switchToPostmortem
    global _orig_pm_enable
    global _orig_pm_disable
    global _orig_dfc_enable
    global _orig_dfc_disable

    _load_config()
    try:
        from gui.Scaleform.daapi.view.battle.shared.crosshair.plugins import AmmoPlugin, ShotResultIndicatorPlugin
        if not _plugin_hooks:
            for name in ('__setup', '__onGunSettingsSet', '__onGunReloadCleared', '__onGunReloadTimeSet', '__onPredictedGunReloadTimeSet', '__onGunAutoReloadTimeSet', '__onGunAutoReloadBoostUpd', '__onShellsUpdated', '__onCurrentShellChanged', '__onCurrentShellReset', '__onShellChangeTimeUpdated', '__autoReloadFirstShellCallback'):
                attribute = '_AmmoPlugin' + name
                if hasattr(AmmoPlugin, attribute):
                    original = getattr(AmmoPlugin, attribute)
                    _plugin_hooks.append((AmmoPlugin, attribute, original))
                    setattr(AmmoPlugin, attribute, _ammo_plugin_hook(original))
            for attribute, factory in (('_getShotResolverResult', _shot_plugin_hook), ('_ShotResultIndicatorPlugin__onGunMarkerStateChanged', _shot_marker_hook)):
                original = getattr(ShotResultIndicatorPlugin, attribute)
                _plugin_hooks.append((ShotResultIndicatorPlugin, attribute, original))
                setattr(ShotResultIndicatorPlugin, attribute, factory(original))
    except ImportError:
        _report_error('crosshair plugin hooks')

    try:
        from Avatar import Avatar
        if _orig_updateVehicleAmmo is None and hasattr(Avatar, 'updateVehicleAmmo'):
            _orig_updateVehicleAmmo = Avatar.updateVehicleAmmo
            Avatar.updateVehicleAmmo = _hooked_updateVehicleAmmo
        if _orig_updateVehicleSetting is None and hasattr(Avatar, 'updateVehicleSetting'):
            _orig_updateVehicleSetting = Avatar.updateVehicleSetting
            Avatar.updateVehicleSetting = _hooked_updateVehicleSetting
        if _orig_resetVehicleAmmo is None and hasattr(Avatar, 'resetVehicleAmmo'):
            _orig_resetVehicleAmmo = Avatar.resetVehicleAmmo
            Avatar.resetVehicleAmmo = _hooked_resetVehicleAmmo
        if _orig_updateVehicleGunReloadTime is None and hasattr(Avatar, 'updateVehicleGunReloadTime'):
            _orig_updateVehicleGunReloadTime = Avatar.updateVehicleGunReloadTime
            Avatar.updateVehicleGunReloadTime = _hooked_updateVehicleGunReloadTime
        if _orig_showVehicleDamageInfo is None and hasattr(Avatar, 'showVehicleDamageInfo'):
            _orig_showVehicleDamageInfo = Avatar.showVehicleDamageInfo
            Avatar.showVehicleDamageInfo = _hooked_showVehicleDamageInfo
        if _orig_updateGunMarker is None and hasattr(Avatar, 'updateGunMarker'):
            _orig_updateGunMarker = Avatar.updateGunMarker
            Avatar.updateGunMarker = _hooked_updateGunMarker
        if _orig_onBecomeNonPlayer is None and hasattr(Avatar, 'onBecomeNonPlayer'):
            _orig_onBecomeNonPlayer = Avatar.onBecomeNonPlayer
            Avatar.onBecomeNonPlayer = _hooked_onBecomeNonPlayer
    except Exception:
        pass

    try:
        from Vehicle import Vehicle
        if _orig_showShooting is None and hasattr(Vehicle, 'showShooting'):
            _orig_showShooting = Vehicle.showShooting
            Vehicle.showShooting = _hooked_showShooting
    except Exception:
        pass

    try:
        from gui.battle_control.battle_session import BattleSessionProvider
        if _orig_switchVehicle is None and hasattr(BattleSessionProvider, 'switchVehicle'):
            _orig_switchVehicle = BattleSessionProvider.switchVehicle
            BattleSessionProvider.switchVehicle = _hooked_switchVehicle
    except Exception:
        pass

    try:
        import gui.battle_control.controllers.crosshair_proxy as cp_mod
        if _orig_getCrosshairViewIDByCtrlMode is None and hasattr(cp_mod, 'getCrosshairViewIDByCtrlMode'):
            _orig_getCrosshairViewIDByCtrlMode = cp_mod.getCrosshairViewIDByCtrlMode
            cp_mod.getCrosshairViewIDByCtrlMode = _hooked_getCrosshairViewIDByCtrlMode
    except Exception:
        pass

    try:
        from gui.Scaleform.daapi.view.battle.shared.page import SharedPage
        if _orig_page_populate is None and hasattr(SharedPage, '_populate'):
            _orig_page_populate = SharedPage._populate
            SharedPage._populate = _hooked_page_populate
        if _orig_page_dispose is None and hasattr(SharedPage, '_dispose'):
            _orig_page_dispose = SharedPage._dispose
            SharedPage._dispose = _hooked_page_dispose
        if _orig_page_switchToPostmortem is None and hasattr(SharedPage, '_switchToPostmortem'):
            _orig_page_switchToPostmortem = SharedPage._switchToPostmortem
            SharedPage._switchToPostmortem = _hooked_page_switchToPostmortem
    except Exception:
        pass

    try:
        from AvatarInputHandler.control_modes import PostMortemControlMode
        if _orig_pm_enable is None and hasattr(PostMortemControlMode, 'enable'):
            _orig_pm_enable = PostMortemControlMode.enable
            PostMortemControlMode.enable = _hooked_pm_enable
        if _orig_pm_disable is None and hasattr(PostMortemControlMode, 'disable'):
            _orig_pm_disable = PostMortemControlMode.disable
            PostMortemControlMode.disable = _hooked_pm_disable
    except Exception:
        pass

    try:
        from AvatarInputHandler.control_modes import DeathFreeCamMode
        if _orig_dfc_enable is None and hasattr(DeathFreeCamMode, 'enable'):
            _orig_dfc_enable = DeathFreeCamMode.enable
            DeathFreeCamMode.enable = _hooked_dfc_enable
        if _orig_dfc_disable is None and hasattr(DeathFreeCamMode, 'disable'):
            _orig_dfc_disable = DeathFreeCamMode.disable
            DeathFreeCamMode.disable = _hooked_dfc_disable
    except Exception:
        pass

    try:
        from gui.Scaleform.daapi.view.battle.shared.damage_panel import DamagePanel, STATUS_ID
        global _crew_buff_status_id
        _crew_buff_status_id = STATUS_ID.BUFF
        if not any(owner is DamagePanel and attribute == 'as_showStatusS' for owner, attribute, original in _plugin_hooks):
            original = DamagePanel.as_showStatusS
            _plugin_hooks.append((DamagePanel, 'as_showStatusS', original))
            DamagePanel.as_showStatusS = _crew_status_hook(original, STATUS_ID.BUFF)
        if _orig_damage_panel_controlling is None:
            _orig_damage_panel_controlling = DamagePanel._DamagePanel__onVehicleControlling
            DamagePanel._DamagePanel__onVehicleControlling = _hooked_damage_panel_controlling
    except Exception:
        _report_error('damage panel hook')

    try:
        from debug_utils import LOG_NOTE
        LOG_NOTE('[SpectatorHUD] 1.0.18 initialized')
    except Exception:
        pass


def fini():
    global _orig_updateVehicleAmmo, _orig_resetVehicleAmmo, _orig_damage_panel_controlling
    global _orig_updateVehicleSetting
    _on_spectate_stop()
    global _ammo_plugin
    _ammo_plugin = None
    for owner, attribute, original in reversed(_plugin_hooks):
        setattr(owner, attribute, original)
    del _plugin_hooks[:]
    global _orig_updateVehicleGunReloadTime
    global _orig_showVehicleDamageInfo
    global _orig_onBecomeNonPlayer
    global _orig_showShooting
    global _orig_updateGunMarker
    global _orig_switchVehicle
    global _orig_getCrosshairViewIDByCtrlMode
    global _orig_page_populate
    global _orig_page_dispose
    global _orig_page_switchToPostmortem
    global _orig_pm_enable
    global _orig_pm_disable
    global _orig_dfc_enable
    global _orig_dfc_disable
    global _active_battle_page

    if _orig_damage_panel_controlling is not None:
        from gui.Scaleform.daapi.view.battle.shared.damage_panel import DamagePanel
        DamagePanel._DamagePanel__onVehicleControlling = _orig_damage_panel_controlling
        _orig_damage_panel_controlling = None
    _stop_aim_ticker()
    _aim_manager.disable()
    _tracker.clear()
    _active_battle_page = None

    try:
        from Avatar import Avatar
        if _orig_updateVehicleAmmo is not None:
            Avatar.updateVehicleAmmo = _orig_updateVehicleAmmo
            _orig_updateVehicleAmmo = None
        if _orig_updateVehicleSetting is not None:
            Avatar.updateVehicleSetting = _orig_updateVehicleSetting
            _orig_updateVehicleSetting = None
        if _orig_resetVehicleAmmo is not None:
            Avatar.resetVehicleAmmo = _orig_resetVehicleAmmo
            _orig_resetVehicleAmmo = None
        if _orig_updateVehicleGunReloadTime is not None:
            Avatar.updateVehicleGunReloadTime = _orig_updateVehicleGunReloadTime
            _orig_updateVehicleGunReloadTime = None
        if _orig_showVehicleDamageInfo is not None:
            Avatar.showVehicleDamageInfo = _orig_showVehicleDamageInfo
            _orig_showVehicleDamageInfo = None
        if _orig_updateGunMarker is not None:
            Avatar.updateGunMarker = _orig_updateGunMarker
            _orig_updateGunMarker = None
        if _orig_onBecomeNonPlayer is not None:
            Avatar.onBecomeNonPlayer = _orig_onBecomeNonPlayer
            _orig_onBecomeNonPlayer = None
    except Exception:
        pass

    try:
        from Vehicle import Vehicle
        if _orig_showShooting is not None:
            Vehicle.showShooting = _orig_showShooting
            _orig_showShooting = None
    except Exception:
        pass

    try:
        from gui.battle_control.battle_session import BattleSessionProvider
        if _orig_switchVehicle is not None:
            BattleSessionProvider.switchVehicle = _orig_switchVehicle
            _orig_switchVehicle = None
    except Exception:
        pass

    try:
        import gui.battle_control.controllers.crosshair_proxy as cp_mod
        if _orig_getCrosshairViewIDByCtrlMode is not None:
            cp_mod.getCrosshairViewIDByCtrlMode = _orig_getCrosshairViewIDByCtrlMode
            _orig_getCrosshairViewIDByCtrlMode = None
    except Exception:
        pass

    try:
        from gui.Scaleform.daapi.view.battle.shared.page import SharedPage
        if _orig_page_populate is not None:
            SharedPage._populate = _orig_page_populate
            _orig_page_populate = None
        if _orig_page_dispose is not None:
            SharedPage._dispose = _orig_page_dispose
            _orig_page_dispose = None
        if _orig_page_switchToPostmortem is not None:
            SharedPage._switchToPostmortem = _orig_page_switchToPostmortem
            _orig_page_switchToPostmortem = None
    except Exception:
        pass

    try:
        from AvatarInputHandler.control_modes import PostMortemControlMode
        if _orig_pm_enable is not None:
            PostMortemControlMode.enable = _orig_pm_enable
            _orig_pm_enable = None
        if _orig_pm_disable is not None:
            PostMortemControlMode.disable = _orig_pm_disable
            _orig_pm_disable = None
    except Exception:
        pass

    try:
        from AvatarInputHandler.control_modes import DeathFreeCamMode
        if _orig_dfc_enable is not None:
            DeathFreeCamMode.enable = _orig_dfc_enable
            _orig_dfc_enable = None
        if _orig_dfc_disable is not None:
            DeathFreeCamMode.disable = _orig_dfc_disable
            _orig_dfc_disable = None
    except Exception:
        pass
