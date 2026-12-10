"""Connect the capture, compiler, physical card, and device transactions."""
from pulsetape.fixedpoint import service as fixedpoint
from pulsetape.fragments import service as fragments
from pulsetape.pages import service as pages
from pulsetape.receipts import service as receipts
from pulsetape.replay import service as replay

from .contracts import DEFAULT_PROFILE, names


def capture(db, name, ticks, width, fragments_input):
    record = fragments.source(name, ticks, width, fragments_input)
    summary = fragments.coverage(record)
    with db.batch(mutate=True) as records:
        created = records.save_capture(name, record)
    return {**summary, 'repeated': not created}


def coverage(db, name, window=None):
    names(('capture',name))
    with db.batch() as records:
        source = records.capture(name)
        return fragments.coverage(source) if window is None else fragments.audit_range(source, *window)


def compile_card(db, name, alias, profile=DEFAULT_PROFILE):
    names(('capture',name),('card alias',alias))
    with db.batch(mutate=True) as records:
        source = records.capture(name)
        traced = fixedpoint.trace(source, profile)
        bundle = pages.seal(traced)
        created = records.save_card(alias, bundle)
    return {'alias': alias, 'card': bundle['card'], 'stats': traced['stats'], 'repeated': not created}


def number_trace(db, name, profile=DEFAULT_PROFILE):
    names(('capture',name))
    with db.batch() as records:
        source = records.capture(name)
        traced = fixedpoint.trace(source, profile)
        return {**traced, 'audit': fixedpoint.trace_audit(source, profile, traced['pulses'])}


def manifest(db, alias):
    names(('card alias',alias))
    with db.batch() as records:
        card = records.card(alias)
        return {'card': card, 'layout': pages.wire_size(card)}


def one_page(db, alias, number):
    names(('card alias',alias))
    with db.batch() as records:
        card = records.card(alias)
        item = records.wire(card['card_id'], number)
        return pages.read(card, item, number)


def page_list(db, alias, start, count):
    names(('card alias',alias))
    with db.batch() as records:
        return pages.page_index(records.card(alias), start, count)


def stage_device(db, device, initial=0):
    board = replay.cold(device, initial)
    with db.batch(mutate=True) as records:
        current = records.board(device)
        if current is not None and current['initial'] != initial:
            raise ValueError('device already configured with a different initial value')
        if current is None:
            records.save_board(device, board)
        return {**replay.health(current or board), 'repeated': current is not None}


def commit_page(records, device, card, item, number):
    board = records.board(device) or replay.cold(device)
    replay.check_assignment(board, card, number)
    existing = records.receipt(device, number)
    if existing is not None:
        receipts.verify_row(existing)
        if existing['page_id'] != item['page_id']:
            raise ValueError('receipt references a different physical page')
        return {'receipt': existing, 'device': replay.health(board, card), 'repeated': True}
    next_state, receipt = replay.apply(board, card, item, number)
    records.apply(next_state, receipt)
    return {'receipt': receipt, 'device': replay.health(next_state, card), 'repeated': False}


def apply_page(db, device, alias, number):
    names(('device',device),('card alias',alias))
    with db.batch(mutate=True) as records:
        card = records.card(alias)
        item = records.wire(card['card_id'], number)
        return commit_page(records, device, card, item, number)


def apply_delivery(db, device, bundle, number):
    names(('device',device))
    card, item = pages.receive(bundle, number)
    with db.batch(mutate=True) as records:
        supported = records.card_by_id(card['card_id'])
        if supported != card:
            raise ValueError('wire delivery does not match installed card metadata')
        return commit_page(records, device, card, item, number)


def device_status(db, name):
    names(('device',name))
    with db.batch() as records:
        board = records.board(name) or replay.cold(name)
        card = records.card_by_id(board['card_id']) if board['card_id'] else None
        return replay.progress(board, card)


def export(db, name):
    names(('device',name))
    with db.batch() as records:
        return receipts.export(records.board(name) or replay.cold(name), records.history(name))


def receipt(db, name, page):
    names(('device',name))
    with db.batch() as records:
        entry = records.receipt(name, page)
        if entry is None:
            raise ValueError('device has no receipt for this page')
        return receipts.verify_row(entry)


def observation_window(db, name, start, end):
    names(('device',name))
    with db.batch() as records:
        board = records.board(name) or replay.cold(name)
        return receipts.audit_ticks(board, records.history(name), start, end)


def history(db, name):
    names(('device',name))
    with db.batch() as records:
        board = records.board(name) or replay.cold(name)
        entries = records.history(name)
        return {'totals': receipts.reconcile(board, entries), 'receipts': entries}


def compare_captures(db, first, second):
    names(('capture',first),('capture',second))
    with db.batch() as records:
        return fragments.contrast(records.capture(first), records.capture(second))


def compare_cards(db, first, second):
    names(('card alias',first),('card alias',second))
    with db.batch() as records:
        return pages.compare_indexes(records.card(first), records.card(second))


def inventory(db):
    with db.batch() as records:
        return {'aliases': records.aliases(), 'devices': records.names(), 'counts': records.counts()}


def portable(db, alias, start, count):
    names(('card alias',alias))
    with db.batch() as records:
        card = records.card(alias)
        selected = pages.page_index(card,start,count)
        stop = selected[-1]['page']+1
        bundle = pages.delivery(card,records.wire_window(card['card_id'],start,stop),start,count)
        return {'wire': bundle, 'measurement': pages.window_measurement(bundle)}


def capture_sources(db, name):
    names(('capture',name))
    with db.batch() as records:
        return fragments.transport_inventory(records.capture(name))


def prefix_view(db, name, profile, first, stop):
    names(('capture',name))
    with db.batch() as records:
        source = records.capture(name)
        traced = fixedpoint.trace(source,profile)
        return {'range': fixedpoint.report_window(traced,first,stop), 'domains': fixedpoint.explain_domains(source,traced)}


def card_audit(db, name, alias):
    names(('device',name),('card alias',alias))
    with db.batch() as records:
        card = records.card(alias)
        board = records.board(name) or replay.cold(name)
        return receipts.check_card_history(card,board,records.history(name))


def inspect_readiness(db, name, alias, first, count):
    names(('device',name),('card alias',alias))
    with db.batch() as records:
        card = records.card(alias)
        index = pages.page_index(card,first,count)
        board = records.board(name) or replay.cold(name)
        wires = records.wire_window(card['card_id'],first,index[-1]['page']+1)
        return replay.preview_sequence(board,card,wires)


def activity(db, name):
    names(('device',name))
    with db.batch() as records:
        board = records.board(name) or replay.cold(name)
        return receipts.receipt_activity(board,records.history(name))


def device_trace(db, name, first, stop):
    names(('device',name))
    with db.batch() as records:
        board = records.board(name) or replay.cold(name)
        return receipts.parameter_trace(board,records.history(name),first,stop)


def compare_devices(db, left, right):
    names(('device',left),('device',right))
    with db.batch() as records:
        a = records.board(left) or replay.cold(left)
        b = records.board(right) or replay.cold(right)
        return receipts.compare_devices(a,records.history(left),b,records.history(right))
