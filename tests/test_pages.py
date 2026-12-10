from copy import deepcopy
from unittest import TestCase

from pulsetape.fragments.service import content_id
from pulsetape.pages.contracts import decode, encode, validate_card, wire_checksum
from pulsetape.pages import service as cards


class TestPages(TestCase):
    def setUp(self):
        self.trace = {'profile':'continuous','ticks':5,'width':2,'pulses':[1,-1,32767,-32768,0],
                      'logical_id':'0'*64}
        self.bundle = cards.seal(self.trace)
        self.card = self.bundle['card']

    def test_signed_big_endian_wire_and_partial_page(self):
        middle = cards.read(self.card,self.bundle['pages'][1],1)
        self.assertEqual(middle['payload'],'7fff8000')
        self.assertEqual(middle['pulses'],[32767,-32768])
        self.assertEqual(middle['wire_checksum'],wire_checksum('7fff8000'))
        tail = cards.read(self.card,self.bundle['pages'][2],2)
        self.assertEqual((tail['start'],tail['count'],tail['payload']), (4,1,'0000'))
        self.assertEqual(cards.wire_size(self.card)['last_page_bytes'],2)

    def test_wire_codec_rejects_noncanonical_or_oversized(self):
        self.assertEqual(encode([-2,3]),'fffe0003')
        self.assertEqual(decode('fffe0003',2),[-2,3])
        for wire in ('FFFE','gg00','000',' 000'):
            with self.subTest(wire=wire),self.assertRaises(ValueError):
                decode(wire,1)
        with self.assertRaises(ValueError):
            encode([0]*257)

    def test_card_alias_cannot_reinterpret_profile_in_place(self):
        alternate = cards.seal({**self.trace, 'profile':'seekable'})['card']
        self.assertEqual(alternate['page_ids'],self.card['page_ids'])
        self.assertNotEqual(alternate['card_id'],self.card['card_id'])
        with self.assertRaisesRegex(ValueError,'fingerprint'):
            validate_card({**self.card,'profile':'seekable'})
        self.assertTrue(cards.compare_indexes(self.card,alternate)['same_source'])

    def test_page_fingerprint_and_position_are_independent_checks(self):
        with self.assertRaisesRegex(ValueError,'geometry'):
            cards.read(self.card,self.bundle['pages'][0],1)
        page = {**self.bundle['pages'][1],'payload':'00000000'}
        with self.assertRaisesRegex(ValueError,'fingerprint'):
            cards.read(self.card,page,1)
        page['page_id'] = content_id({k:v for k,v in page.items() if k!='page_id'})
        with self.assertRaisesRegex(ValueError,'fingerprint'):
            cards.read(self.card,page,1)

    def test_page_index_honors_half_open_range_and_final_tick(self):
        selected = cards.page_index(self.card,1,4)
        self.assertEqual([(p['page'],p['start'],p['stop']) for p in selected],[(1,2,4),(2,4,5)])
        for first,limit in ((-1,1),(3,1),(0,0),(0,257)):
            with self.subTest(first=first,limit=limit), self.assertRaises(ValueError):
                cards.page_index(self.card,first,limit)

    def test_single_page_delivery_exposes_no_other_payloads(self):
        portable = cards.delivery(self.card,self.bundle['pages'][1:2],1,1)
        checkpoint, page = cards.receive(portable,1)
        self.assertEqual(checkpoint,self.card)
        self.assertEqual(page,self.bundle['pages'][1])
        self.assertEqual(cards.window_measurement(portable)['pulse_bytes'],4)
        self.assertEqual(cards.window_measurement(portable)['start_tick'],2)
        with self.assertRaisesRegex(ValueError,'absent'):
            cards.receive(portable,0)

    def test_portable_validation_catches_incomplete_and_tampered_ranges(self):
        with self.assertRaisesRegex(ValueError,'incomplete'):
            cards.delivery(self.card,[],1,1)
        original = cards.delivery(self.card,self.bundle['pages'][1:],1,2)
        damaged = deepcopy(original)
        damaged['payloads'].reverse()
        with self.assertRaisesRegex(ValueError,'fingerprint'):
            cards.receive(damaged,1)
        check = cards.check_delivery_range(original,self.card['card_id'],1,3)
        self.assertEqual([row['page'] for row in check],[1,2])
        with self.assertRaisesRegex(ValueError,'range'):
            cards.check_delivery_range(original,self.card['card_id'],1,2)
