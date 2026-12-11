from copy import deepcopy
from unittest import TestCase

from pulsetape.pages.service import seal
from pulsetape.replay.contracts import MAXIMUM
from pulsetape.replay.pulses import advance, remaining_capacity, verify_transition
from pulsetape.replay import service as device


class TestReplay(TestCase):
    def setUp(self):
        self.state = device.cold('station',10)
        trace = {'ticks':4,'width':2,'pulses':[1,-2,2,1],'logical_id':'d'*64,'profile':'continuous'}
        self.product = seal(trace)
        self.card = self.product['card']
        self.pages = self.product['pages']

    def test_execution_updates_parameter_and_receipt_atomically(self):
        state, receipt = device.apply(self.state,self.card,self.pages[0],0)
        self.assertEqual((receipt['before'],receipt['after'],receipt['delta']),(10,9,-1))
        self.assertEqual((receipt['min'],receipt['max']),(9,11))
        self.assertEqual(receipt['pulses'],[1,-2])
        self.assertEqual((state['pages'],state['ticks'],state['serial']),([0],2,1))
        self.assertEqual(self.state['parameter'],10)
        self.assertEqual(self.state['pages'],[])

    def test_device_rejects_mixed_cards_even_with_same_page_id(self):
        active,_ = device.apply(self.state,self.card,self.pages[0],0)
        alternate = seal({'ticks':4,'width':2,'pulses':[1,-2,2,1],'logical_id':'d'*64,'profile':'seekable'})
        self.assertEqual(alternate['pages'][1]['page_id'],self.pages[1]['page_id'])
        with self.assertRaisesRegex(ValueError,'another card'):
            device.apply(active,alternate['card'],alternate['pages'][1],1)

    def test_overflow_cannot_cancel_out_inside_page(self):
        with self.assertRaisesRegex(ValueError,'updated device parameter'):
            advance(MAXIMUM,[1,-1])
        report = remaining_capacity(MAXIMUM,[1,-1])
        self.assertEqual(report['whole_page_delta'],0)
        self.assertFalse(report['fits'])
        self.assertEqual(report['max_start'],MAXIMUM-1)
        self.assertEqual(advance(MAXIMUM-1,[1,-1])['max'],MAXIMUM)

    def test_preview_never_changes_the_staged_device(self):
        initial = deepcopy(self.state)
        forecast = device.preview_sequence(self.state,self.card,self.pages)
        self.assertEqual(forecast['end']['value'],12)
        self.assertEqual(self.state,initial)
        self.assertTrue(all(page['ready'] for page in forecast['decisions']))
        self.assertEqual(forecast['decisions'][1]['would_apply']['ticks'],2)

    def test_continuous_readiness_reports_required_page(self):
        report = device.readiness(self.state,self.card,self.pages[1],1)
        self.assertEqual((report['state'],report['blocking_page']),('missing_predecessor',0))
        self.assertFalse(report['ready'])
        self.assertEqual(device.progress(self.state,self.card)['eligible_to_inspect'],[0])
        active,_ = device.apply(self.state,self.card,self.pages[0],0)
        self.assertTrue(device.readiness(active,self.card,self.pages[1],1)['ready'])
        self.assertEqual(device.readiness(active,self.card,self.pages[0],0)['state'],'receipt_exists')

    def test_completed_page_cannot_be_reexecuted_in_replay_service(self):
        state,_ = device.apply(self.state,self.card,self.pages[0],0)
        before = device.health(state,self.card)
        self.assertEqual(before['waiting_pages'],[1])
        self.assertEqual(device.first_gap(state),1)
        with self.assertRaisesRegex(ValueError,'original application receipt'):
            device.apply(state,self.card,self.pages[0],0)
        self.assertEqual(device.progress_window(state,0,2),[{'page':0,'applied':True},{'page':1,'applied':False}])

    def test_redundant_transition_fields_are_cross_checked(self):
        state,receipt = device.apply(self.state,self.card,self.pages[0],0)
        self.assertEqual(verify_transition(self.state,state,receipt),state)
        with self.assertRaisesRegex(ValueError,'parameter'):
            verify_transition(self.state,{**state,'parameter':0},receipt)
        with self.assertRaisesRegex(ValueError,'card'):
            verify_transition(self.state,{**state,'card_id':'wrong'},receipt)

    def test_seekable_page_updates_without_prior_receipt(self):
        other = seal({'ticks':4,'width':2,'pulses':[0,0,4,2],'logical_id':'d'*64,'profile':'seekable'})
        card = other['card']
        state,proof = device.apply(self.state,card,other['pages'][1],1)
        self.assertEqual(state['pages'],[1])
        self.assertEqual(state['parameter'],16)
        self.assertEqual(proof['start'],2)
        self.assertEqual(device.first_gap(state),0)

    def test_continuous_mid_card_is_rejected_without_applied_predecessor(self):
        with self.assertRaisesRegex(ValueError,'awaits predecessor page 0'):
            device.apply(self.state,self.card,self.pages[1],1)
        self.assertEqual((self.state['parameter'],self.state['pages'],self.state['serial']),(10,[],0))
        active,_ = device.apply(self.state,self.card,self.pages[0],0)
        state,receipt = device.apply(active,self.card,self.pages[1],1)
        self.assertEqual((receipt['before'],receipt['after']),(9,12))
        self.assertEqual(state['pages'],[0,1])
