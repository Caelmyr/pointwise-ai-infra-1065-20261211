from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from pulsetape.ledger.service import Database
from pulsetape.replay.contracts import MAXIMUM
from pulsetape.workbench.contracts import input_json
from pulsetape.workbench import service as desk


class TestWorkbench(TestCase):
    def setUp(self):
        self.db = self.enterContext(Database(':memory:'))
        self.rows = [{'id':'d','start':0,'values':[3,-2,-1,4,1,None]}]
        desk.capture(self.db,'source',5,2,self.rows)

    def test_partial_capture_does_not_freeze_card(self):
        desk.capture(self.db,'partial',4,2,[{'id':'x','start':0,'values':[1,None,1]}])
        report = desk.coverage(self.db,'partial')
        self.assertEqual(report['missing'],[1,3])
        with self.assertRaisesRegex(ValueError,'missing tick 1'):
            desk.compile_card(self.db,'partial','invalid')
        self.assertEqual(desk.inventory(self.db)['aliases'],[])

    def test_repeat_capture_and_compile_are_idempotent(self):
        self.assertTrue(desk.capture(self.db,'source',5,2,self.rows)['repeated'])
        self.assertFalse(desk.compile_card(self.db,'source','issued')['repeated'])
        self.assertTrue(desk.compile_card(self.db,'source','issued')['repeated'])
        self.assertEqual(desk.inventory(self.db)['counts']['wires'],3)
        with self.assertRaisesRegex(ValueError,'alias is already frozen'):
            desk.compile_card(self.db,'source','issued','seekable')
        self.assertEqual(desk.manifest(self.db,'issued')['card']['profile'],'continuous')

    def test_preflight_and_portable_page_use_same_physical_identity(self):
        desk.compile_card(self.db,'source','issued')
        proposal = desk.inspect_readiness(self.db,'observer','issued',0,2)
        self.assertEqual(proposal['end']['value'],4)
        self.assertEqual(desk.device_status(self.db,'observer')['applications'],0)
        wire = desk.portable(self.db,'issued',0,1)['wire']
        accepted = desk.apply_delivery(self.db,'observer',wire,0)
        artifact = desk.one_page(self.db,'issued',0)
        self.assertEqual(accepted['receipt']['page_id'],artifact['page_id'])
        self.assertEqual(accepted['receipt']['pulses'],artifact['pulses'])
        self.assertEqual(desk.observation_window(self.db,'observer',0,1)['delta'],3)

    def test_failed_parameter_update_preserves_existing_state(self):
        desk.capture(self.db,'risk',2,2,[{'id':'x','start':0,'values':[1,-1]}])
        desk.compile_card(self.db,'risk','risk')
        desk.stage_device(self.db,'t',MAXIMUM)
        with self.assertRaisesRegex(ValueError,'updated device parameter'):
            desk.apply_page(self.db,'t','risk',0)
        final = desk.export(self.db,'t')
        self.assertEqual((final['applications'],final['parameter']),(0,MAXIMUM))
        with self.assertRaisesRegex(ValueError,'different initial'):
            desk.stage_device(self.db,'t',MAXIMUM-1)

    def test_receipt_retries_can_change_transport_but_not_card(self):
        first = desk.compile_card(self.db,'source','one')['card']
        second = desk.compile_card(self.db,'source','two')['card']
        self.assertEqual(first,second)
        applied = desk.apply_page(self.db,'t','one',0)
        retried = desk.apply_delivery(self.db,'t',desk.portable(self.db,'two',0,1)['wire'],0)
        self.assertTrue(retried['repeated'])
        self.assertEqual(applied['receipt'],retried['receipt'])
        self.assertEqual(desk.device_status(self.db,'t')['applications'],1)
        desk.compile_card(self.db,'source','other','seekable')
        with self.assertRaisesRegex(ValueError,'another card'):
            desk.apply_page(self.db,'t','other',0)
        self.assertEqual(desk.receipt(self.db,'t',0),applied['receipt'])

    def test_tape_geometry_aligned_across_observer_entry_points(self):
        desk.compile_card(self.db,'source','issued')
        window = desk.prefix_view(self.db,'source','continuous',1,4)
        self.assertEqual(window['range']['initial_prefix'],3)
        self.assertEqual(window['domains']['global_target'],5)
        self.assertEqual(desk.capture_sources(self.db,'source')['fragments'][0]['supported'],[0,1,2,3,4])
        self.assertEqual(desk.page_list(self.db,'issued',2,1)[0]['stop'],5)
        self.assertEqual(desk.number_trace(self.db,'source')['audit']['failure_count'],0)

    def test_input_json_rejects_duplicate_keys_and_bad_utf8(self):
        with TemporaryDirectory() as folder:
            path = Path(folder,'source.json')
            path.write_text('[{"id":"r","id":"s"}]')
            with self.assertRaisesRegex(ValueError,'repeated JSON field'):
                input_json(path)
            path.write_bytes(b'\xff')
            with self.assertRaisesRegex(ValueError,'supported JSON'):
                input_json(path)
            path.write_text('[{"id":"r"}]')
            self.assertEqual(input_json(path),[{'id':'r'}])
