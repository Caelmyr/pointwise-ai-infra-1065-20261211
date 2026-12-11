from fractions import Fraction
from unittest import TestCase

from pulsetape.fixedpoint.contracts import Phase, check_pulse
from pulsetape.fixedpoint import service as numbers
from pulsetape.fixedpoint.reduce import describe_numbers, extreme_points
from pulsetape.fragments.service import source


class TestFixedPoint(TestCase):
    def capture(self, values, width=2):
        return source('run',len(values),width,[{'id':'r','start':0,'values':values}])

    def test_round_to_even_uses_signed_absolute_prefix(self):
        phase = Phase()
        rounding = [phase.feed(value) for value in ('-1/2','-1','-1','1/2')]
        self.assertEqual(rounding, [0,-2,0,0])
        self.assertEqual(phase.close(), {'exact':'-2','pulse_total':-2,'ticks':4,'error':'0'})
        mirror = Phase()
        self.assertEqual([mirror.feed(x) for x in ('1/2','1','1','-1/2')],[0,2,0,0])

    def test_exact_micro_rounding_accumulates_small_residuals(self):
        phase = Phase()
        values = [phase.feed('1/100') for _ in range(100)]
        self.assertEqual(values[:50], [0]*50)
        self.assertEqual(values[50], 1)
        self.assertEqual(sum(values), 1)
        self.assertEqual(phase.exact, Fraction(1))

    def test_audit_flags_wrong_distribution_even_if_total_is_correct(self):
        capture = self.capture(['1/4']*4)
        report = numbers.trace_audit(capture, 'continuous', [1,0,0,0])
        self.assertEqual(report['pulse_statistics']['sum'], 1)
        self.assertGreater(report['failure_count'], 0)
        self.assertEqual(report['first_failure'], {'tick':0,'actual':1,'wanted':0,'exact':'1/4'})
        self.assertEqual(report['maximum_absolute_error'], '3/4')

    def test_audit_reports_page_local_target_and_whole_round_target(self):
        capture = self.capture(['1/4']*4)
        traced = {'profile':'seekable','logical_id':'n','pulses':[0,0,0,0]}
        result = numbers.explain_domains(capture,traced)
        self.assertEqual(result['domain_sizes'], [2,2])
        self.assertEqual(result['global_target'], 1)
        self.assertEqual(result['scoped_target'], 0)
        self.assertEqual(result['unexplained_gap'], 0)
        self.assertEqual(result['prefix_failures'], 0)

    def test_signed_trace_reports_extrema_and_window_offsets(self):
        captured = self.capture([3,-5,4,1])
        trace = numbers.trace(captured,'continuous')
        view = numbers.report_window(trace,1,4)
        self.assertEqual(view['initial_prefix'], 3)
        self.assertEqual([row['prefix'] for row in view['rows']], [-2,2,3])
        self.assertEqual(view['local_extrema']['minimum']['prefix'], -5)
        self.assertEqual(extreme_points(trace['pulses'])['maximum']['tick'], 0)
        with self.assertRaises(ValueError):
            numbers.report_window(trace,4,4)

    def test_wire_boundaries_and_pulse_activity(self):
        values = [32767, -32768, 0]
        self.assertEqual(describe_numbers(values), {'count':3,'sum':-1,'activity':65535,
                                                   'positive':1,'negative':1,'zero':1})
        for invalid in (True,32768,-32769,0.5):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                check_pulse(invalid)

    def test_profile_and_audit_length_are_validated(self):
        capture = self.capture([0,1])
        with self.assertRaisesRegex(ValueError,'profile'):
            numbers.trace(capture,'auto')
        with self.assertRaisesRegex(ValueError,'pulse count'):
            numbers.trace_audit(capture,'seekable',[1])
        self.assertEqual(numbers.trace(capture,'seekable')['pulses'],[0,1])

    def test_trace_comparison_exposes_prefix_difference(self):
        before = {'pulses':[0,1,3], 'logical_id':'same'}
        after = {'pulses':[1,0], 'logical_id':'same'}
        report = numbers.compare(before,after)
        self.assertEqual(report, {'same_input':True,'different_ticks':[0,1],'first_only':[2],
                                  'second_only':[],'max_prefix_difference':1,'sum_difference':3})

    def test_transport_layout_never_moves_integration_boundaries(self):
        whole = source('run',4,2,[{'id':'one','start':0,'values':['5/4','5/4','5/4','5/4',None]}])
        split = source('run',4,2,[{'id':'rank-b','start':2,'values':['5/4','5/4',None]},
                                  {'id':'rank-a','start':0,'values':['1.25','5/4']},
                                  {'id':'late-retry','start':3,'values':['10/8',None]}])
        for profile in ('continuous','seekable'):
            with self.subTest(profile=profile):
                self.assertEqual(numbers.trace(whole,profile), numbers.trace(split,profile))

    def test_profile_alone_selects_the_integration_domain(self):
        capture = self.capture(['5/4']*4)
        continuous = numbers.trace(capture,'continuous')
        seekable = numbers.trace(capture,'seekable')
        self.assertEqual(continuous['pulses'],[1,1,2,1])
        self.assertEqual(seekable['pulses'],[1,1,1,1])
        for traced in (continuous,seekable):
            audit = numbers.trace_audit(capture,traced['profile'],traced['pulses'])
            self.assertEqual(audit['failure_count'],0)
        self.assertEqual(numbers.trace_audit(capture,'continuous',continuous['pulses'])['global_rounding_target'],5)

    def test_signed_domains_and_partial_tail_page(self):
        capture = self.capture(['-5/4','-5/4','-5/4','-5/4','1/2'])
        continuous = numbers.trace(capture,'continuous')
        self.assertEqual(continuous['pulses'],[-1,-1,-2,-1,1])
        self.assertEqual(sum(continuous['pulses']),-4)
        seekable = numbers.trace(capture,'seekable')
        self.assertEqual(seekable['pulses'],[-1,-1,-1,-1,0])
        self.assertEqual(sum(seekable['pulses']),-4)
        audit = numbers.trace_audit(capture,'seekable',seekable['pulses'])
        self.assertEqual([domain['ticks'] for domain in audit['domains']],[2,2,1])
        self.assertEqual(audit['failure_count'],0)
