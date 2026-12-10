from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase

from pulsetape.ledger.service import Database
from pulsetape.pages.service import seal
from pulsetape.replay.service import apply, cold


class TestLedger(TestCase):
    def setUp(self):
        self.ledger = self.enterContext(Database(':memory:'))
        self.bundle = seal({'profile':'continuous','ticks':4,'width':2,'logical_id':'c'*64,'pulses':[1,2,3,4]})
        self.card = self.bundle['card']

    def test_capture_identity_and_checksum_are_frozen(self):
        with self.ledger.batch(mutate=True) as rows:
            self.assertTrue(rows.save_capture('original',{'status':'stored'}))
            self.assertFalse(rows.save_capture('original',{'status':'stored'}))
        with self.assertRaisesRegex(ValueError,'frozen'), self.ledger.batch(mutate=True) as rows:
            rows.save_capture('original',{'status':'changed'})
        self.ledger.conn.execute('UPDATE captures SET checksum=?',('invalid',))
        with self.assertRaisesRegex(ValueError,'checksum'), self.ledger.batch() as rows:
            rows.capture('original')

    def test_card_aliases_share_physical_rows_and_frozen_contents(self):
        with self.ledger.batch(mutate=True) as rows:
            self.assertTrue(rows.save_card('u',self.bundle))
            self.assertTrue(rows.save_card('v',self.bundle))
            self.assertFalse(rows.save_card('v',self.bundle))
            self.assertEqual(rows.card('v'),self.card)
            self.assertEqual(rows.card_by_id(self.card['card_id']),self.card)
            self.assertEqual(rows.card_inventory(self.card['card_id']),{'aliases':['u','v'],'wire_records':2})
        self.assertEqual(self.ledger.inspect()['counts']['cards'],1)
        self.assertEqual(self.ledger.inspect()['counts']['wires'],2)

    def test_wire_query_rejects_missing_internal_page(self):
        with self.ledger.batch(mutate=True) as rows:
            rows.save_card('test',self.bundle)
            self.assertEqual(rows.wire_window(self.card['card_id'],0,2),self.bundle['pages'])
        self.ledger.conn.execute('DELETE FROM wires WHERE page=0')
        with self.assertRaisesRegex(ValueError,'incomplete'),self.ledger.batch() as rows:
            rows.wire_window(self.card['card_id'],0,2)
        with self.ledger.batch() as rows:
            self.assertEqual(rows.wire_window(self.card['card_id'],1,2),self.bundle['pages'][1:])

    def test_transaction_rolls_back_device_and_receipt_together(self):
        state,evidence = apply(cold('test'),self.card,self.bundle['pages'][0],0)
        with self.assertRaisesRegex(RuntimeError,'abort'),self.ledger.batch(mutate=True) as rows:
            rows.apply(state,evidence)
            raise RuntimeError('abort')
        with self.ledger.batch() as rows:
            self.assertIsNone(rows.board('test'))
            self.assertIsNone(rows.receipt('test',0))
            self.assertEqual(rows.history('test'),[])
        self.assertEqual(self.ledger.inspect()['counts']['applications'],0)

    def test_open_snapshot_has_independent_writes(self):
        with self.ledger.batch(mutate=True) as rows:
            rows.save_card('test',self.bundle)
        with TemporaryDirectory() as folder:
            path = Path(folder,'snapshot.sqlite')
            self.assertEqual(self.ledger.clone(path)['snapshot'],str(path))
            with Database(path) as replica:
                with replica.batch(mutate=True) as rows:
                    self.assertEqual(rows.card('test'),self.card)
                    rows.save_card('replica',self.bundle)
                self.assertEqual(replica.inspect()['counts']['aliases'],2)
        self.assertEqual(self.ledger.inspect()['counts']['aliases'],1)

    def test_cannot_open_future_schema_or_clone_active_journal(self):
        with self.ledger.batch() as _:
            with self.assertRaisesRegex(ValueError,'active transaction'):
                self.ledger.clone(':memory:')
        with TemporaryDirectory() as folder:
            path = Path(folder,'future.sqlite')
            with Database(path) as data:
                with self.assertRaisesRegex(ValueError,'overwrite'):
                    data.clone(path)
            with closing(sqlite3.connect(path)) as connection:
                connection.execute('PRAGMA user_version=800')
            with self.assertRaisesRegex(ValueError,'version'):
                Database(path)

    def test_receipt_sequence_has_unique_device_page_keys(self):
        state,evidence = apply(cold('test'),self.card,self.bundle['pages'][0],0)
        with self.ledger.batch(mutate=True) as rows:
            rows.apply(state,evidence)
            self.assertEqual(rows.receipt('test',0),evidence)
            self.assertEqual(rows.history('test'),[evidence])
            self.assertEqual(rows.names(),['test'])
        with self.assertRaises(sqlite3.IntegrityError),self.ledger.batch(mutate=True) as rows:
            rows.apply({**state,'parameter':-10},{**evidence,'serial':2})
        with self.ledger.batch() as rows:
            self.assertEqual(rows.board('test')['parameter'],3)
