import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from pulsetape.http import get, post
from pulsetape.ledger.service import Database
from pulsetape.workbench import service as desk


class TestEntry(TestCase):
    def test_actual_cli_reopen_verifies_persisted_replay(self):
        with TemporaryDirectory() as folder:
            database = Path(folder,'user.sqlite')
            cli = [sys.executable,'-m','pulsetape','--db',str(database)]
            demo = subprocess.run([*cli,'demo'],check=True,capture_output=True,text=True)
            read = subprocess.run([*cli,'export','run-0'],check=True,capture_output=True,text=True)
        source = json.loads(demo.stdout)
        csv = json.loads(read.stdout)
        self.assertEqual(source['export'],csv)
        self.assertEqual(csv['parameter'],3)
        self.assertEqual(csv['applied_ticks'],4)
        self.assertEqual(len(csv['csv'].splitlines()),3)

    def test_resume_device_after_closing_the_handle(self):
        with TemporaryDirectory() as folder:
            archive = Path(folder,'user.sqlite')
            with Database(archive) as db:
                desk.capture(db,'source',4,2,[{'id':'x','start':0,'values':[1,2,3,4]}])
                desk.compile_card(db,'source','card')
                first = desk.apply_page(db,'station','card',0)['receipt']
                self.assertEqual(first['after'],3)
            with Database(archive) as db:
                self.assertEqual(desk.device_status(db,'station')['first_gap'],1)
                self.assertEqual(desk.apply_page(db,'station','card',0)['receipt'],first)
                following = desk.apply_page(db,'station','card',1)['receipt']
                self.assertEqual((following['before'],following['after']),(3,10))
                self.assertEqual(desk.export(db,'station')['applications'],2)

    def test_transport_microbatches_preserve_integer_example(self):
        with Database(':memory:') as db:
            full = [{'id':'batch','start':0,'values':[4,2,-1,0,3]}]
            split = [{'id':'out-of-order','start':2,'values':[-1,0,3,None]},
                     {'id':'retried','start':4,'values':[3]}, {'id':'head','start':0,'values':[4,2]}]
            desk.capture(db,'full',5,2,full)
            desk.capture(db,'split',5,2,split)
            original = desk.compile_card(db,'full','a')['card']
            repartitioned = desk.compile_card(db,'split','b')['card']
            self.assertEqual(original,repartitioned)
            self.assertEqual(desk.one_page(db,'a',2)['pulses'],[3])
            self.assertEqual(desk.number_trace(db,'split')['stats']['sum'],8)

    def test_http_adapter_runs_shared_engine_and_rejects_extra_fields(self):
        with Database(':memory:') as db:
            self.assertTrue(get(db,'/healthz')['ok'])
            self.assertIn('/apply-wire',get(db,'/routes')['POST'])
            values = [{'id':'input','start':0,'values':[1,2]}]
            recorded = post(db,'/capture',{'name':'input','ticks':2,'width':1,'fragments_input':values})
            self.assertEqual(recorded['observed'],2)
            post(db,'/compile',{'name':'input','alias':'card'})
            post(db,'/apply',{'device':'station','alias':'card','number':0})
            self.assertEqual(get(db,'/export/station')['net_delta'],1)
            with self.assertRaisesRegex(ValueError,'fields'):
                post(db,'/compile',{'name':'input','alias':'bad','unexpected':0})
            with self.assertRaises(LookupError):
                get(db,'/missing')
