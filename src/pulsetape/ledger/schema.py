"""SQL schema and immutable document storage for training replay artifacts."""
import json

from pulsetape.fragments.service import canonical, content_id

VERSION = 1
TABLES = (
    'CREATE TABLE IF NOT EXISTS captures (name TEXT PRIMARY KEY, document TEXT, checksum TEXT) WITHOUT ROWID',
    'CREATE TABLE IF NOT EXISTS cards (fingerprint TEXT PRIMARY KEY, document TEXT, checksum TEXT) WITHOUT ROWID',
    'CREATE TABLE IF NOT EXISTS aliases (name TEXT PRIMARY KEY, fingerprint TEXT REFERENCES cards(fingerprint)) WITHOUT ROWID',
    'CREATE TABLE IF NOT EXISTS wires (fingerprint TEXT REFERENCES cards(fingerprint), page INT, document TEXT, checksum TEXT, PRIMARY KEY(fingerprint,page)) WITHOUT ROWID',
    'CREATE TABLE IF NOT EXISTS boards (name TEXT PRIMARY KEY, document TEXT, checksum TEXT) WITHOUT ROWID',
    'CREATE TABLE IF NOT EXISTS applications (name TEXT REFERENCES boards(name), serial INT, page INT, document TEXT, checksum TEXT, PRIMARY KEY(name,serial), UNIQUE(name,page)) WITHOUT ROWID',
)


def initialize(connection):
    version = connection.execute('PRAGMA user_version').fetchone()[0]
    if version not in (0, VERSION):
        raise ValueError('unsupported replay database version')
    if version == 0:
        for statement in TABLES:
            connection.execute(statement)
        connection.execute(f'PRAGMA user_version={VERSION}')


def encoded(document):
    return canonical(document), content_id(document)


def decoded(row, description):
    if row is None:
        raise ValueError(f'{description} does not exist')
    text, checksum = row
    try:
        data = json.loads(text)
    except (ValueError, TypeError) as exc:
        raise ValueError(f'{description} has unreadable storage') from exc
    if not isinstance(data, dict) or content_id(data) != checksum:
        raise ValueError(f'{description} storage checksum mismatch')
    return data


def optional(row, description):
    return None if row is None else decoded(row, description)
