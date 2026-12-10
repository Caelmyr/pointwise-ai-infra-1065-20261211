from copy import deepcopy
from unittest import TestCase

from pulsetape.fragments.service import content_id
from pulsetape.pages.service import seal
from pulsetape.receipts.contracts import verify_row
from pulsetape.receipts import service as reading
from pulsetape.replay.service import apply, cold


def refingerprint(row):
    return {**row,'receipt_id':content_id({key:value for key,value in row.items() if key!='receipt_id'})}


class TestReceipts(TestCase):
    def setUp(self):
        self.initial = cold('check',10)
        self.model = seal({'profile':'continuous','ticks':4,'width':2,'logical_id':'0'*64,'pulses':[3,0,-4,2]})
        self.card = self.model['card']
        self.middle,self.first = apply(self.initial,self.card,self.model['pages'][0],0)
        self.board,self.second = apply(self.middle,self.card,self.model['pages'][1],1)
        self.rows = [self.first,self.second]

    def test_reader_recomputes_actual_payload_trajectory(self):
        self.assertEqual(verify_row(self.second)['min'],9)
        poison = {**self.second,'min':11}
        with self.assertRaisesRegex(ValueError,'fingerprint'):
            verify_row(poison)
        with self.assertRaisesRegex(ValueError,'accounting'):
            verify_row(refingerprint(poison))
        with self.assertRaisesRegex(ValueError,'tick count'):
            verify_row(refingerprint({**self.second,'ticks':3}))

    def test_chronology_is_independent_of_correct_row_checksums(self):
        result = reading.reconcile(self.board,self.rows)
        self.assertEqual(result['parameter'],11)
        self.assertEqual(result['applied_ticks'],4)
        self.assertEqual(result['net_delta'],1)
        with self.assertRaisesRegex(ValueError,'chronology'):
            reading.reconcile(self.board,self.rows[::-1])
        first = refingerprint({**self.first,'device':'other'})
        with self.assertRaisesRegex(ValueError,'different device'):
            reading.reconcile(self.board,[first,self.second])

    def test_csv_preserves_every_actual_application(self):
        view = reading.export(self.board,self.rows)
        lines = view['csv'].splitlines()
        self.assertEqual(lines[0],'serial,page,start,ticks,before,after,delta,receipt_id')
        self.assertTrue(lines[1].startswith('1,0,0,2,10,13,3,'))
        self.assertTrue(lines[2].endswith(self.second['receipt_id']))
        self.assertEqual(view['pages'],[0,1])
        self.assertEqual(view['history_id'],content_id([row['receipt_id'] for row in self.rows]))

    def test_tick_window_indexes_original_timeline(self):
        projected = reading.audit_ticks(self.board,self.rows,1,3)
        self.assertEqual([(row['tick'],row['pulse']) for row in projected['rows']],[(1,0),(2,-4)])
        self.assertEqual((projected['applied'],projected['delta']),(2,-4))
        forecast = reading.parameter_trace(self.board,self.rows,1,2)
        self.assertEqual(forecast['first_value'],13)
        self.assertEqual([row['parameter'] for row in forecast['trace']],[9,11])

    def test_audit_requires_matching_physical_positions(self):
        audit = reading.check_card_history(self.card,self.board,self.rows)
        self.assertEqual(audit['applied_payload_bytes'],8)
        self.assertTrue(audit['all_pages_applied'])
        self.assertEqual(audit['out_of_order'],[])
        copy = deepcopy(self.rows)
        copy[1] = refingerprint({**copy[1],'page_id':copy[0]['page_id']})
        with self.assertRaisesRegex(ValueError,'card page'):
            reading.check_card_history(self.card,self.board,copy)

    def test_cold_receipt_empty_state_and_zero_denominator(self):
        view = reading.export(self.initial,[])
        self.assertEqual(view['net_delta'],0)
        self.assertEqual(view['applications'],0)
        self.assertEqual(view['parameter'],10)
        self.assertIsNone(reading.receipt_activity(self.initial,[])['idle_ratio'])
        self.assertEqual(reading.receipt_activity(self.board,self.rows)['idle_ratio'],'1/4')
        with self.assertRaisesRegex(ValueError,'no receipt'):
            reading.find_receipt([],0)

    def test_compare_devices_compares_coverage_before_deltas(self):
        diff = reading.compare_devices(self.board,self.rows,self.middle,[self.first])
        self.assertTrue(diff['same_card'])
        self.assertEqual(diff['common'],[0])
        self.assertEqual(diff['left_only'],[1])
        self.assertEqual((diff['delta_difference'],diff['tick_difference']),(-2,2))
        empty = reading.compare_devices(self.board,self.rows,self.initial,[])
        self.assertIsNone(empty['left_only'])
