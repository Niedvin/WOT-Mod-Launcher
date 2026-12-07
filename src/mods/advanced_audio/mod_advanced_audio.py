import json
import logging
import math

import BigWorld
import ResMgr
import Settings
import SoundGroups
import WWISE
from gui.Scaleform.daapi.view.common.settings.SettingsWindow import SettingsWindow
from gui.shared.utils import flashObject2Dict
from helpers import i18n


LOG = logging.getLogger('advanced_audio')
CONFIG_PATH = 'advancedAudioMixer'
CATALOG_PATH = 'gui/advanced_audio/catalog.json'
CHANGE = 'uaAudioMixerChange'
DEFAULT = 100
BOOSTED_CATEGORIES = frozenset(('gui', 'vehicles', 'voice', 'effects', 'ambient', 'music', 'music_hangar'))


def read_catalog():
    section = ResMgr.openSection(CATALOG_PATH)
    if section is None:
        raise IOError(CATALOG_PATH)
    catalog = json.loads(section.asBinary)
    for group in catalog:
        maps = group.get('maps', ())
        for arena in maps:
            map_key = arena.get('mapKey')
            if not map_key:
                continue
            localized = i18n.makeString(map_key)
            if isinstance(localized, str):
                localized = localized.decode('utf-8', 'replace')
            if localized and not localized.startswith('#'):
                arena['label'] = localized
        if maps:
            maps.sort(key=lambda arena: (arena['id'] == 'other', arena['label'].lower(), arena['id']))
    return catalog


class Mixer(object):
    def __init__(self, catalog):
        self.catalog = catalog
        self.rows = {row['id']: row for group in catalog for row in group['rows']}
        self.prefs = Settings.g_instance.userPrefs
        self.settings = self.prefs[CONFIG_PATH]
        self.saved = {}
        if self.settings is not None:
            for key, row in self.rows.items():
                value = self.settings.readInt(key, DEFAULT)
                self.saved[key] = min(row['max'], max(0, value))
        self.draft = {}

    def apply_gain(self, key, value):
        if WWISE.enabled:
            gain = 20.0 * math.log10(value / 100.0) if value else -200.0
            WWISE.WW_setRTCPGlobal(self.rows[key]['param'], gain)

    def apply_saved(self):
        for key, value in self.saved.items():
            if value != DEFAULT:
                self.apply_gain(key, value)

    def data(self):
        return [
            dict(group, rows=[
                dict(row, value=self.draft.get(row['id'], self.saved.get(row['id'], DEFAULT)))
                for row in group['rows']
            ])
            for group in self.catalog
        ]

    def preview(self, update):
        if not isinstance(update, dict):
            return
        key = update.get('id')
        if not isinstance(key, basestring) or key not in self.rows:
            return
        value = update.get('value')
        if not isinstance(value, (int, long, float)) or math.isnan(value) or math.isinf(value):
            return
        row = self.rows[key]
        value = int(min(row['max'], max(0, value)))
        self.apply_gain(key, value)
        if value == self.saved.get(key, DEFAULT):
            self.draft.pop(key, None)
        else:
            self.draft[key] = value

    def commit(self):
        if not self.draft:
            return
        if self.settings is None:
            self.settings = self.prefs.createSection(CONFIG_PATH)
        for key, value in self.draft.items():
            self.settings.writeInt(key, value)
        BigWorld.savePreferences()
        self.saved.update(self.draft)
        self.draft.clear()

    def discard(self):
        for key in self.draft:
            self.apply_gain(key, self.saved.get(key, DEFAULT))
        self.draft.clear()


def install(mixer):
    set_data = SettingsWindow.as_setDataS
    change = SettingsWindow.onSettingsChange
    commit = SettingsWindow._SettingsWindow__commitSettings
    dispose = SettingsWindow._dispose
    set_volume = SoundGroups.SoundGroups.setVolume

    def set_volume_with_boost(sound, categoryName, volume, updatePrefs=True):
        result = set_volume(sound, categoryName, volume, updatePrefs)
        if WWISE.enabled and categoryName in BOOSTED_CATEGORIES and volume > 1.0:
            WWISE.WW_setRTCPGlobal('RTPC_ext_menu_volume_{}'.format(categoryName), volume * 100.0)
        return result

    def set_data_with_mixer(window, data):
        result = set_data(window, data)
        if window._isDAAPIInited():
            try:
                window.flashObject.uaAudioMixerData(mixer.data())
            except Exception:
                LOG.exception('Could not update the sound settings')
        return result

    def change_with_mixer(window, name, value):
        if name == CHANGE:
            mixer.preview(flashObject2Dict(value))
            return
        return change(window, name, value)

    def commit_with_mixer(window, *args, **kwargs):
        mixer.commit()
        return commit(window, *args, **kwargs)

    def dispose_with_mixer(window):
        mixer.discard()
        return dispose(window)

    SettingsWindow.as_setDataS = set_data_with_mixer
    SettingsWindow.onSettingsChange = change_with_mixer
    SettingsWindow._SettingsWindow__commitSettings = commit_with_mixer
    SettingsWindow._dispose = dispose_with_mixer
    SoundGroups.SoundGroups.setVolume = set_volume_with_boost
    BigWorld.callback(0.0, mixer.apply_saved)


def init():
    try:
        install(Mixer(read_catalog()))
    except Exception:
        LOG.exception('Could not initialize the sound settings')
