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


SAMPLES = Path(__file__).resolve().parent.parent/'samples'


class TestRoundCards(TestCase):
    """One round transported three ways: 4 ticks, page width 2, residual 5/4."""

    def setUp(self):
        self.db = self.enterContext(Database(':memory:'))
        self.names = ('whole','partitioned','uneven')
        for name in self.names:
            desk.capture(self.db,name,4,2,input_json(SAMPLES/f'capture-{name}.json'))

    def compile_all(self, profile=None):
        cards = {}
        for name in self.names:
            alias = name if profile is None else f'{name}-{profile}'
            cards[name] = desk.compile_card(self.db,name,alias,*(() if profile is None else (profile,)))['card']
        return cards

    def test_repartitioned_transports_seal_identical_cards_per_profile(self):
        for profile in ('continuous','seekable'):
            with self.subTest(profile=profile):
                cards = self.compile_all(profile)
                self.assertEqual(len({card['card_id'] for card in cards.values()}),1)
                for page in (0,1):
                    aliases = [name if profile is None else f'{name}-{profile}' for name in self.names]
                    words = {desk.one_page(self.db,alias,page)['payload'] for alias in aliases}
                    pulses = {tuple(desk.one_page(self.db,alias,page)['pulses']) for alias in aliases}
                    self.assertEqual((len(words),len(pulses)),(1,1))

    def test_default_compile_seals_the_whole_round_integral(self):
        cards = self.compile_all()
        self.assertEqual({card['profile'] for card in cards.values()},{'continuous'})
        self.assertEqual(desk.one_page(self.db,'whole',0)['pulses'],[1,1])
        self.assertEqual(desk.one_page(self.db,'whole',1)['pulses'],[2,1])
        desk.apply_page(self.db,'console','whole',0)
        desk.apply_page(self.db,'console','whole',1)
        self.assertEqual(desk.export(self.db,'console')['net_delta'],5)
        wire = desk.portable(self.db,'whole',1,1)['wire']
        with self.assertRaisesRegex(ValueError,'awaits predecessor page 0'):
            desk.apply_delivery(self.db,'temp',wire,1)
        report = desk.export(self.db,'temp')
        self.assertEqual((report['applications'],report['net_delta'],report['parameter']),(0,0,0))
        with self.assertRaisesRegex(ValueError,'no receipt'):
            desk.receipt(self.db,'temp',1)

    def test_seekable_cards_apply_pages_independently_with_page_local_rounding(self):
        self.compile_all('seekable')
        self.assertEqual(desk.one_page(self.db,'whole-seekable',1)['pulses'],[1,1])
        wire = desk.portable(self.db,'whole-seekable',1,1)['wire']
        applied = desk.apply_delivery(self.db,'temp',wire,1)
        self.assertFalse(applied['repeated'])
        self.assertEqual(desk.export(self.db,'temp')['net_delta'],2)
        desk.apply_page(self.db,'console','whole-seekable',0)
        desk.apply_page(self.db,'console','whole-seekable',1)
        self.assertEqual(desk.export(self.db,'console')['net_delta'],4)
        integral = desk.compile_card(self.db,'whole','integral')['card']
        self.assertNotEqual(desk.manifest(self.db,'whole-seekable')['card']['card_id'],integral['card_id'])
