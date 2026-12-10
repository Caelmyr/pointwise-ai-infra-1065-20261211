"""Replay-specific transactional document queries."""
from .schema import decoded, encoded, optional


class Records:
    def __init__(self, db):
        self.db = db

    def capture(self, name):
        row = self.db.execute('SELECT document,checksum FROM captures WHERE name=?', (name,)).fetchone()
        return decoded(row, 'capture')

    def save_capture(self, name, value):
        row = self.db.execute('SELECT document,checksum FROM captures WHERE name=?', (name,)).fetchone()
        if row is not None:
            if decoded(row, 'capture') != value:
                raise ValueError('capture name is already frozen')
            return False
        self.db.execute('INSERT INTO captures VALUES (?,?,?)', (name, *encoded(value)))
        return True

    def card(self, alias):
        row = self.db.execute('SELECT document,checksum FROM cards JOIN aliases USING (fingerprint) WHERE aliases.name=?', (alias,)).fetchone()
        return decoded(row, 'card')

    def card_by_id(self, fingerprint):
        row = self.db.execute('SELECT document,checksum FROM cards WHERE fingerprint=?', (fingerprint,)).fetchone()
        return decoded(row, 'card')

    def save_card(self, alias, bundle):
        card = bundle['card']
        fingerprint = card['card_id']
        row = self.db.execute('SELECT fingerprint FROM aliases WHERE name=?', (alias,)).fetchone()
        if row is not None:
            if row[0] != fingerprint:
                raise ValueError('card alias is already frozen')
            return False
        inserted = self.db.execute('INSERT OR IGNORE INTO cards VALUES (?,?,?)', (fingerprint, *encoded(card)))
        if inserted.rowcount:
            wires = [(fingerprint, page['page'], *encoded(page)) for page in bundle['pages']]
            self.db.executemany('INSERT INTO wires VALUES (?,?,?,?)', wires)
        self.db.execute('INSERT INTO aliases VALUES (?,?)', (alias, fingerprint))
        return True

    def wire(self, fingerprint, index):
        row = self.db.execute('SELECT document,checksum FROM wires WHERE fingerprint=? AND page=?', (fingerprint,index)).fetchone()
        return decoded(row, 'page')

    def board(self, name):
        row = self.db.execute('SELECT document,checksum FROM boards WHERE name=?', (name,)).fetchone()
        return optional(row, 'device')

    def save_board(self, name, board):
        self.db.execute('INSERT INTO boards VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET document=excluded.document, checksum=excluded.checksum',
                        (name, *encoded(board)))

    def receipt(self, name, page):
        row = self.db.execute('SELECT document,checksum FROM applications WHERE name=? AND page=?', (name,page)).fetchone()
        return optional(row, 'receipt')

    def apply(self, next_state, receipt):
        name = next_state['device']
        self.save_board(name, next_state)
        self.db.execute('INSERT INTO applications VALUES (?,?,?,?,?)',
                        (name,receipt['serial'],receipt['page'],*encoded(receipt)))

    def history(self, name):
        query = self.db.execute('SELECT document,checksum FROM applications WHERE name=? ORDER BY serial', (name,))
        return [decoded(row, 'receipt') for row in query]

    def aliases(self):
        return [{'alias': alias, 'card_id': identity} for alias, identity in self.db.execute('SELECT name,fingerprint FROM aliases ORDER BY name')]

    def names(self):
        return [row[0] for row in self.db.execute('SELECT name FROM boards ORDER BY name')]

    def counts(self):
        tables = ('captures', 'cards', 'aliases', 'wires', 'boards', 'applications')
        return {name: self.db.execute(f'SELECT count(*) FROM {name}').fetchone()[0] for name in tables}

    def wire_window(self, fingerprint, first, stop):
        selected = self.db.execute('SELECT page,document,checksum FROM wires WHERE fingerprint=? AND page>=? AND page<? ORDER BY page',
                                   (fingerprint,first,stop))
        indices = []
        pages = []
        for index, document, checksum in selected:
            indices.append(index)
            pages.append(decoded((document,checksum), 'page'))
        if indices != list(range(first,stop)):
            raise ValueError('physical page range is incomplete')
        return pages

    def card_inventory(self, fingerprint):
        aliases = self.db.execute('SELECT name FROM aliases WHERE fingerprint=? ORDER BY name', (fingerprint,))
        records = self.db.execute('SELECT count(*) FROM wires WHERE fingerprint=?', (fingerprint,))
        return {'aliases': [row[0] for row in aliases], 'wire_records': records.fetchone()[0]}
