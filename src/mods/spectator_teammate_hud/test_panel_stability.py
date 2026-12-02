import imp
import os
import unittest


class Obj(object):
    def __init__(self, **values):
        self.__dict__.update(values)


class EquipmentClip(Obj):
    def __init__(self):
        Obj.__init__(self, x=1050.0, y=1022.0, basePanelWidth=114, pending=None,
                     stage=Obj(stageWidth=1920, stageHeight=1080), calls=[])

    def getRendererBySlotIdx(self, index):
        if index == 0:
            return Obj(visible=True, hit=Obj(getBounds=lambda clip: Obj(x=0, y=0, width=40, height=40)))

    def updateStage(self, width, height):
        self.pending = (width, height)
        self.calls.append((width, height))

    def frame(self):
        if self.pending is not None:
            width, height = self.pending
            self.x, self.y = (width - self.basePanelWidth) / 2.0, height - 58.0
            self.pending = None


class PanelStabilityTest(unittest.TestCase):
    def setUp(self):
        subject = os.environ.get('SPECTATOR_SUBJECT') or os.path.join(os.path.dirname(__file__),
                                                                   'mod_spectator_teammate_hud.py')
        loader = imp.load_compiled if subject.endswith('.pyc') else imp.load_source
        self.mod = loader('spectator_test_subject', subject)
        self.clip = EquipmentClip()
        self.panel = Obj(flashObject=self.clip)
        self.damage = Obj(flashObject=Obj(x=500.0, y=980.0, initedHeight=100.0))
        self.adapter = self.mod._hud_adapter

    def test_damage_panel_move_does_not_change_equipment_vertical_anchor(self):
        children = {'consumablesPanel': self.clip, 'damagePanel': self.damage.flashObject,
                    'hitTestFix': Obj(width=1920, height=1080)}
        root = Obj(getChildByName=children.get)
        self.adapter.shift_consumables_left(self.panel, self.damage, root)
        self.clip.frame()
        self.damage.flashObject.y += 150
        self.adapter.shift_consumables_left(self.panel, self.damage, root)
        self.clip.frame()
        self.assertEqual((742, 1036), (self.clip.x, self.clip.y))
        self.assertEqual(1, len(self.clip.calls))

    def test_switching_allies_does_not_restore_native_position_between_targets(self):
        player = Obj(isVehicleAlive=False, playerVehicleID=1, arena=Obj(vehicles={}))
        self.mod.BigWorld = Obj(player=lambda: player)
        self.mod._is_supported_battle = lambda: True
        self.mod._active_battle_page = None
        self.mod._start_aim_ticker = lambda: None
        self.mod._refresh_crosshair_view = lambda player: None
        self.mod._update_spectator_hud = lambda vehicle_id: self.adapter.shift_consumables_left(self.panel, self.damage)
        self.mod._on_spectate_vehicle(7)
        self.clip.frame()
        self.clip.calls[:] = []
        self.clip.basePanelWidth = 171
        self.mod._on_spectate_vehicle(8)
        self.clip.frame()
        self.assertNotIn((1920, 1080), self.clip.calls)
        self.assertEqual((742, 1036), (self.clip.x, self.clip.y))
        self.mod._on_spectate_stop()
        self.assertEqual((1920, 1080), self.clip.calls[-1])


if __name__ == '__main__':
    unittest.main()
