import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from pulsetape.http import get, post
from pulsetape.ledger.service import Database
from pulsetape.workbench import service as desk
from pulsetape.workbench.contracts import input_json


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

    def test_continuous_wire_mid_card_waits_then_restart_resumes(self):
        samples = Path(__file__).resolve().parent.parent/'samples'
        with TemporaryDirectory() as folder:
            archive = Path(folder,'replay.sqlite')
            with Database(archive) as db:
                desk.capture(db,'ints',4,2,input_json(samples/'capture-integer.json'))
                desk.compile_card(db,'ints','card','continuous')
                wire = desk.portable(db,'card',1,1)['wire']
                with self.assertRaisesRegex(ValueError,'awaits predecessor page 0'):
                    desk.apply_delivery(db,'blank',wire,1)
                report = desk.export(db,'blank')
                self.assertEqual((report['applications'],report['parameter']),(0,0))
                with self.assertRaisesRegex(ValueError,'no receipt'):
                    desk.receipt(db,'blank',1)
                desk.apply_page(db,'station','card',0)
            with Database(archive) as db:
                second = desk.apply_page(db,'station','card',1)['receipt']
                report = desk.export(db,'station')
                self.assertEqual((report['applications'],report['net_delta']),(2,4))
                retry = desk.apply_page(db,'station','card',1)
                self.assertTrue(retry['repeated'])
                self.assertEqual(retry['receipt'],second)
                self.assertEqual(desk.export(db,'station')['applications'],2)
                with self.assertRaisesRegex(ValueError,'awaits predecessor page 0'):
                    desk.apply_delivery(db,'other',desk.portable(db,'card',1,1)['wire'],1)

    def test_cli_default_card_flow_checks_both_devices(self):
        samples = Path(__file__).resolve().parent.parent/'samples'
        with TemporaryDirectory() as folder:
            cli = [sys.executable,'-m','pulsetape','--db',str(Path(folder,'replay.sqlite'))]
            def run(*argv):
                return subprocess.run([*cli,*argv],capture_output=True,text=True)
            self.assertEqual(run('capture','round','4','2',str(samples/'capture-whole.json')).returncode,0)
            self.assertEqual(run('compile','round','card').returncode,0)
            self.assertEqual(run('apply','console','card','0').returncode,0)
            self.assertEqual(run('apply','console','card','1').returncode,0)
            console = json.loads(run('export','console').stdout)
            self.assertEqual((console['applications'],console['net_delta']),(2,5))
            wire = json.loads(run('wire','card','1','1').stdout)
            delivery = Path(folder,'page-delivery.json')
            delivery.write_text(json.dumps(wire))
            rejected = run('apply-wire','temp',str(delivery),'1')
            self.assertEqual(rejected.returncode,2)
            self.assertIn('awaits predecessor page 0',rejected.stderr)
            temp = json.loads(run('export','temp').stdout)
            self.assertEqual((temp['applications'],temp['net_delta'],temp['parameter']),(0,0,0))
