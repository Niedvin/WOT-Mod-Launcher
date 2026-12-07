from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from struct import pack, unpack_from
from zipfile import ZipFile


PREFIX = "rtpc_ua_advanced_audio_"
ACTOR_TYPES = {2, 5, 6, 7, 9}
MUSIC_TYPES = {10, 11, 12, 13}
SFX_GROUPS = (
    ("vehicles", "vehiclesVolumeValue", "Техніка", (
        ("engine", "Двигуни", ("engines",)),
        ("tracks", "Гусениці", ("treads_pc", "treads_npc")),
        ("turret", "Обертання башти", ("turret",)),
        ("mechanisms", "Механізми", ("mechanisms",)),
    )),
    ("effects", "effectsVolumeValue", "Ефекти", (
        ("shots", "Постріли", ("fast_guns", "wpn")),
        ("reload", "Перезаряджання", ("gun_reload",)),
        ("impacts", "Влучання та пошкодження", ("impacts_full", "damage", "damaged_modules")),
        ("explosions", "Вибухи", ("expl", "explosive_objects")),
        ("collisions", "Зіткнення", ("phys_coll",)),
    )),
    ("interface", "guiVolumeValue", "Інтерфейс", (
        ("interface", "Кнопки та сповіщення", ("gui",)),
        ("garage_ui", "Інтерфейс гаража", ("gui_hangar",)),
    )),
    ("ambient", "ambientVolumeValue", "Оточення", (
        ("landscape", "Фон карти", ("ambient", "ambient_2D")),
        ("destruction", "Руйнування об’єктів", ("destructible_objects",)),
    )),
)
MUSIC_PHASES = {
    "wwmusicLoading": "Завантаження",
    "wwmusicIntensive": "Бій",
    "wwmusicRelaxed": "Затишшя",
    "wwmusicResultWin": "Перемога",
    "wwmusicResultDrawn": "Нічия",
    "wwmusicResultDefeat": "Поразка",
}


def hash_name(name):
    value = 2166136261
    for byte in name.lower().encode("ascii"):
        value = ((value * 16777619) ^ byte) & 0xFFFFFFFF
    return value


def descendants(node):
    yield node
    for child in node.get_children() or ():
        yield from descendants(child)


def members(node, name):
    return (child for child in descendants(node) if child.get_name() == name)


def field(node, name):
    return next(members(node, name))


def scalar(node, name, fallback=0):
    child = next(members(node, name), None)
    return fallback if child is None else child.get_attr("value")


def position(node, name):
    return field(node, name).get_attr("offset")


@dataclass(frozen=True)
class Edit:
    offset: int
    length: int
    value: bytes


def edit_bytes(payload, edits):
    end = len(payload)
    parts = []
    for edit in sorted(edits, key=lambda item: item.offset, reverse=True):
        stop = edit.offset + edit.length
        if edit.offset < 0 or stop > end:
            raise ValueError(f"Overlapping or out-of-range edit at {edit.offset}")
        parts.extend((payload[stop:end], edit.value))
        end = edit.offset
    parts.append(payload[:end])
    return b"".join(reversed(parts))


class Bank:
    def __init__(self, parser_type, path):
        self.path = path
        self.raw = path.read_bytes()
        parser = parser_type()
        if not parser.parse_bank(str(path)):
            raise ValueError(f"Unrecognized bank: {path.name}")
        self.root = parser.get_banks()[0]
        if self.root.get_version() != 150 or self.root.get_error_count():
            raise ValueError(f"Unsupported bank structure: {path.name}")
        self.hirc = field(self.root, "HircChunk")
        self.objects = {
            unpack_from("<I", self.raw, position(item, "dwSectionSize") + 4)[0]: item
            for item in field(self.hirc, "listLoadedItem").get_children()
        }

    def roots(self, types):
        return {
            key for key, item in self.objects.items()
            if scalar(item, "eHircType") in types and scalar(item, "DirectParentID") not in self.objects
        }

    def play_targets(self, event):
        bank_event = self.objects.get(hash_name(event))
        if bank_event is None or bank_event.get_name() != "CAkEvent":
            return ()
        targets = set()
        for action_id in members(bank_event, "ulActionID"):
            action = self.objects.get(action_id.get_attr("value"))
            if action is None or action.get_name() != "CAkActionPlay":
                continue
            target = scalar(action, "idExt")
            node = self.objects.get(target)
            if node is not None and scalar(node, "eHircType") in MUSIC_TYPES:
                targets.add(target)
        return targets

    def related_targets(self, targets):
        parents = {key: scalar(item, "DirectParentID") for key, item in self.objects.items()
                   if scalar(item, "eHircType") in MUSIC_TYPES}
        related = set(targets)
        for item in parents:
            seen = {item}
            ancestor = parents[item]
            while ancestor in parents and ancestor not in seen:
                seen.add(ancestor)
                ancestor = parents[ancestor]
            if item in targets:
                related.update(seen)
            if not targets.isdisjoint(seen):
                related.add(item)
        return related

    def native_volume_curves(self, limits):
        buses = {key: node for key, node in self.objects.items() if node.get_name() in ("CAkBus", "CAkAuxBus")}
        parents = {key: scalar(node, "OverrideBusId") for key, node in buses.items()}
        curves = {
            key: {scalar(curve, "RTPCID"): curve for curve in members(node, "RTPC")
                  if scalar(curve, "RTPCID") in limits and scalar(curve, "ParamID") == 4}
            for key, node in buses.items()
        }
        result = {}
        for key, active in curves.items():
            if not active:
                continue
            ancestor_params = set()
            seen = {key}
            parent = parents[key]
            while parent in buses and parent not in seen:
                seen.add(parent)
                ancestor_params.update(curves[parent])
                parent = parents[parent]
            # Effects use the same RTPC on parent and child buses; extend only the parent to avoid double boost — 2026-12-07
            result[key] = {param: curve for param, curve in active.items() if param not in ancestor_params}
        return result

    def patch(self, routing, game_parameters=()):
        edits = []
        added = 0
        native_limits = {
            hash_name(f"rtpc_ext_menu_volume_{name}"): maximum
            for name, maximum in (("gui", 125), ("vehicles", 125), ("voice", 125), ("effects", 125),
                                  ("ambient", 125), ("music", 150), ("music_hangar", 150))
        } if game_parameters else {}
        native_curves = self.native_volume_curves(native_limits) if native_limits else {}
        covered = set()
        for key, node in self.objects.items():
            growth = 0
            if key in routing:
                param = routing[key]
                rtpc = field(field(node, "InitialRTPC"), "uNumCurves")
                # Voice-volume RTPCs are additive dB, so stock mix and spatial attenuation stay intact — 2026-12-07
                curve = pack("<IBBBIBHffIffI", param, 0, 2, 0, hash_name(f"ua_curve_{key}_{param}"),
                             0, 2, -200.0, -200.0, 4, 6.0, 6.0, 4)
                edits.append(Edit(rtpc.get_attr("offset"), 2, pack("<H", rtpc.get_attr("value") + 1) + curve))
                growth += len(curve)
            for param, rtpc in native_curves.get(key, {}).items():
                growth += extend_native_curve(rtpc, native_limits[param], edits)
                covered.add(param)
            if growth:
                size = field(node, "dwSectionSize")
                edits.append(Edit(size.get_attr("offset"), 4, pack("<I", size.get_attr("value") + growth)))
                added += growth
        if covered != native_limits.keys():
            raise ValueError("A stock sound category has no volume curve")
        if added:
            size = next(child for child in self.hirc.get_children() if child.get_name() == "dwChunkSize")
            edits.append(Edit(size.get_attr("offset"), 4, pack("<I", size.get_attr("value") + added)))
        if game_parameters:
            count = field(self.root, "ulNumParams")
            stock_params = list(members(field(self.root, "pRTPCMgr"), "RTPC_ID"))
            stock_params = [p for p in stock_params if count.get_attr("offset") < p.get_attr("offset")
                            < count.get_attr("offset") + 4 + 21 * count.get_attr("value")]
            if len(stock_params) != count.get_attr("value"):
                raise ValueError("Unexpected game parameter layout")
            params = {entry.get_attr("value"): self.raw[entry.get_attr("offset"):entry.get_attr("offset") + 21]
                      for entry in stock_params}
            if params.keys() & game_parameters:
                raise ValueError("Mixer RTPC collides with a stock game parameter")
            params.update({key: pack("<IfIffB", key, 0.0, 0, 0.0, 0.0, 0) for key in game_parameters})
            inserted = pack("<I", len(params)) + b"".join(params[key] for key in sorted(params))
            replaced = 4 + 21 * len(stock_params)
            edits.append(Edit(count.get_attr("offset"), replaced, inserted))
            parent = count.get_parent()
            size = next(child for child in parent.get_children() if child.get_name() == "dwChunkSize")
            growth = len(inserted) - replaced
            edits.append(Edit(size.get_attr("offset"), 4, pack("<I", size.get_attr("value") + growth)))
        return edit_bytes(self.raw, edits)


def extend_native_curve(rtpc, maximum, edits):
    points = list(members(rtpc, "AkRTPCGraphPoint"))
    if not points or scalar(rtpc, "eScaling") != 2 or scalar(points[-1], "From") != 100:
        raise ValueError("Unexpected stock volume graph")
    last = points[-1]
    # Wwise dB graphs encode amplitude as gain−1, with +1 = +6 dB max — 2026-12-07
    endpoint = min(1.0, (1.0 + scalar(last, "To")) * maximum / 100.0 - 1.0)
    point = pack("<ffI", maximum, endpoint, 4)
    offset = position(last, "Interp")
    edits.append(Edit(offset, 4, pack("<I", 4) + point))
    count = field(rtpc, "ulSize")
    edits.append(Edit(count.get_attr("offset"), 2, pack("<H", len(points) + 1)))
    return len(point)


def packed_values(data):
    if not data.startswith(b"EN\xa1b\0"):
        raise ValueError("Expected packed arena definitions")
    end = data.index(b"\0\0", 5)
    names = data[5:end].split(b"\0")

    def read_section(start):
        count, meta = unpack_from("<HI", data, start)
        table = start + 6
        base = table + 6 * count
        offset = meta & 0x0FFFFFFF
        for index in range(count):
            key, entry = unpack_from("<HI", data, table + 6 * index)
            stop = entry & 0x0FFFFFFF
            kind = entry >> 28
            name = names[key].decode("ascii")
            if kind == 0:
                yield from read_section(base + offset)
            elif kind == 1:
                yield name, data[base + offset:base + stop].decode("utf-8", "replace")
            offset = stop

    return list(read_section(end + 2))


def arena_music(script_package):
    with ZipFile(script_package) as package:
        for path in sorted(package.namelist()):
            if not path.startswith("scripts/arena_defs/") or not path.endswith(".xml"):
                continue
            map_id = Path(path).stem
            map_name = map_id.split("_", 1)[-1].replace("_", " ").title()
            entries = packed_values(package.read(path))
            map_key = next((value for name, value in entries if name == "name" and value.startswith("#arenas:")), "")
            for name, event in entries:
                if name not in MUSIC_PHASES or not event:
                    continue
                yield map_id, map_name, map_key, MUSIC_PHASES[name], event


def extract_banks(game_root, work, names):
    result = {}
    for path in sorted((game_root / "res/packages").glob("audioww*.pkg")):
        with ZipFile(path) as package:
            for name in names:
                member = f"audioww/{name}.bnk"
                if member not in package.namelist():
                    continue
                result[name] = work / f"{name}.bnk"
                with package.open(member) as source, result[name].open("wb") as dest:
                    while chunk := source.read(1024 * 1024):
                        dest.write(chunk)
    if set(result) != set(names):
        raise ValueError(f"Missing banks: {', '.join(sorted(set(names) - set(result)))}")
    return result


def build(game_root, work, parser_type):
    catalog = []
    routes = defaultdict(dict)
    parameters = set()
    names = {bank for _, _, _, groups in SFX_GROUPS for _, _, banks in groups for bank in banks}
    names.update(("Init", "music_interactive", "hangar_v4", "onboarding_music", "ev_battle_royale_2019_music"))
    work.mkdir()
    originals = extract_banks(game_root, work, names)
    tag, = unpack_from("<I", originals["Init"].read_bytes(), 8)
    if tag != 0xD2F5B201:
        raise ValueError("Unexpected audio bank revision")
    (work / "xorpad.bin").write_bytes(pack("<III", 0, 0, tag ^ 150))
    out = work / "out"
    out.mkdir()

    def add(section, key, title, limit, bank_routes):
        param = PREFIX + key
        hashed = hash_name(param)
        if hashed in parameters:
            raise ValueError(f"Duplicate mixer parameter: {key}")
        for bank, targets in bank_routes.items():
            if not targets:
                raise ValueError(f"{bank}: no targets for {key}")
            if routes[bank].keys() & targets:
                raise ValueError(f"{bank}: overlapping targets for {key}")
            routes[bank].update(dict.fromkeys(targets, hashed))
        parameters.add(hashed)
        section.append({"id": key, "label": title, "max": limit, "param": param})

    for key, control, title, groups in SFX_GROUPS:
        section = []
        for group, label, banks in groups:
            add(section, group, label, 125, {
                bank: Bank(parser_type, originals[bank]).roots(ACTOR_TYPES) for bank in banks
            })
        catalog.append({"id": key, "control": control, "label": title, "rows": section})

    init = Bank(parser_type, originals["Init"])
    voice_rtpc = hash_name("RTPC_ext_menu_volume_voice")
    voice = []
    for item_id, item in init.objects.items():
        if scalar(item, "eHircType") == 8 and any(p.get_attr("value") == voice_rtpc for p in members(item, "RTPCID")):
            voice.append((item_id, item))
    voice_routes = {item_id for item_id, item in voice if scalar(item, "OverrideBusId") not in dict(voice)}
    section = []
    add(section, "voices", "Сповіщення екіпажу", 125, {"Init": voice_routes})
    catalog.append({"id": "voice", "control": "voiceNotificationVolumeValue", "label": "Голос", "rows": section})

    name = "music_interactive"
    music = Bank(parser_type, originals[name])
    steel_name = "ev_battle_royale_2019_music"
    steel = Bank(parser_type, originals[steel_name])
    section = []
    maps = {}
    tracks_by_target = defaultdict(dict)
    for map_id, map_name, map_key, phase, event in arena_music(game_root / "res/packages/scripts.pkg"):
        bank = name
        targets = set(music.play_targets(event))
        if not targets:
            bank = steel_name
            targets = set(steel.play_targets(event))
        if not targets:
            continue
        known = tracks_by_target[bank]
        new_targets = targets - known.keys()
        if new_targets:
            track_id = f"track_{hash_name(event):08x}" if bank == name else f"steel_music_{min(new_targets):08x}"
            add(section, track_id, f"{map_name} · {phase}", 150, {bank: new_targets})
            known.update(dict.fromkeys(new_targets, track_id))
        else:
            track_id = known[min(targets)]
        arena = maps.setdefault(map_id, {"id": map_id, "label": map_name, "mapKey": map_key, "tracks": []})
        entry = next((track for track in arena["tracks"] if track["id"] == track_id), None)
        if entry is None:
            arena["tracks"].append({"id": track_id, "label": phase})
        elif phase not in entry["label"].split(" / "):
            entry["label"] += f" / {phase}"
    other_tracks = music.roots(MUSIC_TYPES) - music.related_targets(set(routes[name]))
    maps["other"] = {"id": "other", "label": "Інші треки", "tracks": []}
    for index, target in enumerate(sorted(other_tracks), 1):
        add(section, f"track_id_{target:08x}", f"Інший трек {index}", 150, {name: {target}})
        maps["other"]["tracks"].append({"id": section[-1]["id"], "label": section[-1]["label"]})
    catalog.append({"id": "battle_music", "control": "musicVolumeValue", "label": "Музика бою",
                    "rows": section, "maps": [arena for arena in maps.values() if arena["tracks"]]})

    section = []
    for bank, key, label in (
        ("hangar_v4", "hangar_music", "Гараж"),
        ("onboarding_music", "training_music", "Навчання"),
        ("ev_battle_royale_2019_music", "steel_music", "Сталевий мисливець"),
    ):
        source = steel if bank == steel_name else Bank(parser_type, originals[bank])
        targets = source.roots(MUSIC_TYPES) - routes[bank].keys()
        for index, target in enumerate(sorted(targets), 1):
            text = label if len(targets) == 1 else f"{label} · трек {index}"
            add(section, f"{key}_{target:08x}", text, 150, {bank: {target}})
    if section:
        catalog.append({"id": "other_music", "control": "musicHangarValue", "label": "Музика гаража й режимів", "rows": section})

    for name, routing in routes.items():
        bank = init if name == "Init" else Bank(parser_type, originals[name])
        replacement = out / bank.path.name
        replacement.write_bytes(bank.patch(routing, parameters if name == "Init" else ()))
    return catalog, sorted(out.glob("*.bnk"))
