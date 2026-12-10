"""PulseTape JSON command-line interface."""
import argparse
import json
import sqlite3
import sys

from pulsetape import runbook
from pulsetape.ledger.service import Database
from pulsetape.workbench import service as flow
from pulsetape.workbench.contracts import DEFAULT_PROFILE, input_json


def args(argv):
    parser = argparse.ArgumentParser(prog='pulsetape')
    parser.add_argument('--db',default='pulsetape.sqlite')
    commands = parser.add_subparsers(dest='verb',required=True)

    def install(verb, handler, *fields):
        command = commands.add_parser(verb)
        command.set_defaults(handler=handler)
        for field in fields:
            if isinstance(field,tuple):
                command.add_argument(field[0],type=field[1])
            else:
                command.add_argument(field)
        return command

    install('capture',lambda db,x: flow.capture(db,x.name,x.ticks,x.width,input_json(x.file)),
            'name',('ticks',int),('width',int),'file')
    install('coverage',lambda db,x: flow.coverage(db,x.name),'name')
    install('capture-range',lambda db,x: flow.coverage(db,x.name,(x.start,x.stop)),
            'name',('start',int),('stop',int))
    install('capture-sources',lambda db,x: flow.capture_sources(db,x.name),'name')
    install('compare-captures',lambda db,x: flow.compare_captures(db,x.first,x.second),'first','second')
    command = install('trace',lambda db,x: flow.number_trace(db,x.name,x.profile),'name')
    command.add_argument('--profile',default=DEFAULT_PROFILE)
    command = install('prefix-range',lambda db,x: flow.prefix_view(db,x.name,x.profile,x.start,x.stop),
                      'name',('start',int),('stop',int))
    command.add_argument('--profile',default=DEFAULT_PROFILE)
    command = install('compile',lambda db,x: flow.compile_card(db,x.name,x.alias,x.profile),'name','alias')
    command.add_argument('--profile',default=DEFAULT_PROFILE)
    install('card',lambda db,x: flow.manifest(db,x.alias),'alias')
    install('compare-cards',lambda db,x: flow.compare_cards(db,x.first,x.second),'first','second')
    install('page',lambda db,x: flow.one_page(db,x.alias,x.page),'alias',('page',int))
    install('pages',lambda db,x: flow.page_list(db,x.alias,x.start,x.count),'alias',('start',int),('count',int))
    install('wire',lambda db,x: flow.portable(db,x.alias,x.start,x.count),'alias',('start',int),('count',int))
    command = install('stage-device',lambda db,x: flow.stage_device(db,x.device,x.initial),'device')
    command.add_argument('--initial',type=int,default=0)
    install('apply',lambda db,x: flow.apply_page(db,x.device,x.alias,x.page),'device','alias',('page',int))
    install('apply-wire',lambda db,x: flow.apply_delivery(db,x.device,input_json(x.file)['wire'],x.page),
            'device','file',('page',int))
    install('readiness',lambda db,x: flow.inspect_readiness(db,x.device,x.alias,x.start,x.count),
            'device','alias',('start',int),('count',int))
    install('device',lambda db,x: flow.device_status(db,x.device),'device')
    install('receipt',lambda db,x: flow.receipt(db,x.device,x.page),'device',('page',int))
    install('history',lambda db,x: flow.history(db,x.device),'device')
    install('export',lambda db,x: flow.export(db,x.device),'device')
    install('audit-device',lambda db,x: flow.card_audit(db,x.device,x.alias),'device','alias')
    install('applied-range',lambda db,x: flow.observation_window(db,x.device,x.start,x.stop),
            'device',('start',int),('stop',int))
    install('activity',lambda db,x: flow.activity(db,x.device),'device')
    install('device-trace',lambda db,x: flow.device_trace(db,x.device,x.first,x.stop),
            'device',('first',int),('stop',int))
    install('compare-devices',lambda db,x: flow.compare_devices(db,x.first,x.second),'first','second')
    install('inventory',lambda db,x: flow.inventory(db))
    install('check',lambda db,x: db.inspect())
    install('snapshot',lambda db,x: db.clone(x.target),'target')
    install('demo',lambda db,x: runbook.demo(db))
    command = install('bench',None)
    command.add_argument('--count',type=int,default=40)
    command = install('fuzz',None)
    command.add_argument('--seed',type=int,default=22)
    command.add_argument('--cases',type=int,default=40)
    command = install('serve',None)
    command.add_argument('--host',default='127.0.0.1')
    command.add_argument('--port',type=int,default=8080)
    return parser.parse_args(argv)


def dispatch(config):
    if config.verb == 'bench':
        return runbook.bench(config.count)
    if config.verb == 'fuzz':
        return runbook.fuzz(config.seed,config.cases)
    if config.verb == 'serve':
        from pulsetape.http import serve
        serve(config.db,config.host,config.port)
        return None
    with Database(config.db) as db:
        return config.handler(db,config)


def main(argv=None):
    try:
        result = dispatch(args(argv))
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        print(json.dumps({'error': str(exc)}),file=sys.stderr)
        return 2
    if result is not None:
        print(json.dumps(result,sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
