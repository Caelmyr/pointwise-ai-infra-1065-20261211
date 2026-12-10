"""Repeatable operator exercises for the standard-library replay service."""
from math import ceil
from random import Random
from time import perf_counter_ns
import tracemalloc

from pulsetape.ledger.service import Database
from pulsetape.workbench import service as flow


def demo(db, number=0):
    key = f'run-{number}'
    flow.capture(db,key,4,2,[{'id':'rank-a','start':0,'values':[3,-2]},
                             {'id':'rank-b','start':2,'values':[1,1,None]}])
    card = flow.compile_card(db,key,key)
    flow.stage_device(db,key)
    first = flow.apply_page(db,key,key,0)
    delivery = flow.portable(db,key,1,1)
    second = flow.apply_delivery(db,key,delivery['wire'],1)
    return {'card': card['card'], 'first': first['receipt'], 'second': second['receipt'], 'export': flow.export(db,key)}


def bench(count):
    if not 1 <= count <= 2000:
        raise ValueError('bench rounds outside limit')
    samples = []
    tracemalloc.start()
    try:
        with Database(':memory:') as db:
            for iteration in range(count):
                start = perf_counter_ns()
                demo(db,iteration)
                samples.append((perf_counter_ns()-start)/1000000)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    return {'rounds': count, 'p95_ms': sorted(samples)[ceil(count*.95)-1], 'peak_bytes': peak}


def fuzz(seed, cases):
    if not 1 <= cases <= 3000:
        raise ValueError('fuzz cases outside limit')
    rng = Random(seed)
    with Database(':memory:') as db:
        for iteration in range(cases):
            ticks, size = rng.randrange(1,25), rng.randrange(1,8)
            data = [rng.randrange(-9,10) for _ in range(ticks)]
            fragments = [{'id':f't{i}','start':i,'values':data[i:i+size]} for i in range(0,ticks,size)]
            rng.shuffle(fragments)
            label = f'fuzz-{iteration}'
            flow.capture(db,label,ticks,min(ticks,size),fragments)
            verified = flow.number_trace(db,label)
            if verified['pulses'] != data or verified['audit']['failure_count']:
                raise ValueError('integer replay changed after transport partitioning')
    return {'cases': cases, 'seed': seed}
