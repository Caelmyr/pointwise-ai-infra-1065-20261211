from unittest import TestCase

from pulsetape.fragments.contracts import Geometry, residual
from pulsetape.fragments import service as frames


class TestFragments(TestCase):
    def setup_rows(self, *rows, width=2):
        return frames.source('run', 5, width, list(rows))

    def test_incomplete_last_physical_page(self):
        geometry = Geometry(5, 2)
        self.assertEqual(geometry.page_count, 3)
        self.assertEqual([geometry.limits(i) for i in range(3)], [(0,2),(2,4),(4,5)])
        with self.assertRaisesRegex(ValueError, 'page'):
            geometry.limits(True)
        with self.assertRaises(ValueError):
            Geometry(5, 6)

    def test_rational_lexemes_normalize_without_float(self):
        for raw in ('1/4', '0.25', '+2/8'):
            self.assertEqual(str(residual(raw)), '1/4')
        self.assertEqual(str(residual('-000.00')), '0')
        for raw in (True, 0.25, '1/0', '1e-3', '1/1000001', '4097'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                residual(raw)

    def test_padding_and_known_zero_are_distinct(self):
        capture = self.setup_rows({'id':'a','start':0,'values':[0,None,4,None,None,None]})
        report = frames.coverage(capture)
        self.assertEqual(report['observed'], 2)
        self.assertEqual(report['missing'], [1,3,4])
        self.assertEqual(report['padding'], 4)
        view = frames.audit_range(capture, 0, 2)
        self.assertEqual([row['residual'] for row in view['rows']], ['0',None])
        self.assertEqual(view['valid_ticks'], 1)
        with self.assertRaisesRegex(ValueError, 'missing tick 1'):
            frames.ordered(capture)

    def test_out_of_geometry_nonpadding_rejected(self):
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.setup_rows({'id':'a','start':4,'values':[4,0]})
        padded = self.setup_rows({'id':'a','start':4,'values':[4,None]})
        self.assertEqual(frames.audit_range(padded, 4, 5)['rows'][0]['tick'], 4)
        with self.assertRaisesRegex(ValueError, 'range'):
            frames.audit_range(padded, 3, 6)

    def test_retry_different_transport_id_preserves_logical_vector(self):
        original = {'id':'a','start':0,'values':[1,'1/2',3,4,5]}
        retry = {'id':'retry','start':1,'values':['0.50',3]}
        combined = self.setup_rows(retry,original)
        separate = self.setup_rows(original)
        self.assertEqual(frames.logical_id(combined,frames.ordered(combined)),
                         frames.logical_id(separate,frames.ordered(separate)))
        self.assertEqual(frames.coverage(combined)['dedup_hits'], 2)
        result = frames.transport_inventory(combined)
        self.assertEqual(result['fragments'][1]['retry_slots'], 2)
        self.assertEqual(result['spans'][0]['retries'], 2)

    def test_conflicting_replayed_id_and_tick(self):
        original = {'id':'repeat','start':0,'values':[1,2]}
        with self.assertRaisesRegex(ValueError, 'transport fragment'):
            self.setup_rows(original, {**original,'values':[1,3]})
        capture = self.setup_rows(original, {**original,'id':'other','values':[1,3]})
        with self.assertRaisesRegex(ValueError, 'tick 1'):
            frames.coverage(capture)
        identical = self.setup_rows(original, original)
        self.assertEqual(len(identical['fragments']), 1)

    def test_original_partition_order_cannot_change_provenance(self):
        rows = [{'id':'z','start':0,'values':[1,3]},{'id':'x','start':0,'values':[1]},
                {'id':'later','start':3,'values':[2]}]
        original = self.setup_rows(*rows)
        reversed_input = self.setup_rows(*reversed(rows))
        self.assertEqual(original, reversed_input)
        self.assertEqual(frames.transport_inventory(original),frames.transport_inventory(reversed_input))
        self.assertEqual([(r['start'],r['stop'],r['present']) for r in frames.support_spans(original)],
                         [(0,2,True),(2,3,False),(3,4,True),(4,5,False)])

    def test_compare_reports_missing_and_changed_values_separately(self):
        first = self.setup_rows({'id':'row','start':0,'values':[1,None,2]})
        second = self.setup_rows({'id':'row','start':0,'values':[0,3]},width=3)
        self.assertEqual(frames.contrast(first,second), {'same_shape':False,'residual_changes':[0],
                                                        'first_only':[2],'second_only':[1]})
