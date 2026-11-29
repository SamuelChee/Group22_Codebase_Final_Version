"""Validated Enhanced runtime settings, separate from legacy RAG and bundles."""
import os

from support import answer_contract as contract, store
from support import rag

LIMITS = {'top_k': (1, 10), 'max_context_chars': (1000, 12000),
          'max_output_tokens': (128, 4096), 'local_context_tokens': (4096, 131072)}
ENVIRONMENT = {'top_k': 'ENHANCED_TOP_K', 'max_context_chars': 'ENHANCED_MAX_CONTEXT_CHARS',
               'max_output_tokens': 'ENHANCED_MAX_OUTPUT_TOKENS',
               'local_context_tokens': 'ENHANCED_LOCAL_CONTEXT_TOKENS',
               'retriever': 'ENHANCED_RETRIEVER', 'citation_style': 'ENHANCED_CITATION_STYLE'}


def validate(values):
    if set(values) != set(ENVIRONMENT):
        raise ValueError('Enhanced settings require exactly the supported runtime fields.')
    result = dict(values)
    for key, (low, high) in LIMITS.items():
        value = result[key]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f'{key} must be an integer between {low} and {high}.')
    if result['retriever'] not in ('dense', 'hybrid'):
        raise ValueError('Enhanced retriever must be dense or hybrid.')
    contract.check_citation_style(result['citation_style'])
    if result['max_output_tokens'] >= result['local_context_tokens']:
        raise ValueError('Output reserve must be smaller than the local context.')
    return result


def defaults():
    values = {'top_k': contract.TOP_K, 'max_context_chars': contract.MAX_CONTEXT_CHARS,
              'max_output_tokens': contract.MAX_OUTPUT_TOKENS,
              'local_context_tokens': contract.LOCAL_CONTEXT_TOKENS,
              'retriever': 'hybrid', 'citation_style': 'inline'}
    for key, variable in ENVIRONMENT.items():
        if variable in os.environ:
            value = os.environ[variable].strip()
            if key in LIMITS:
                try:
                    value = int(value)
                except ValueError as exc:
                    raise ValueError(f'{variable} must be an integer.') from exc
            values[key] = value
    return validate(values)


def get():
    values = defaults()
    with store.connection() as db:
        db.execute('CREATE TABLE IF NOT EXISTS enhanced_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        rows = db.execute('SELECT key,value FROM enhanced_settings').fetchall()
    for row in rows:
        key, value = row['key'], row['value']
        if key not in ENVIRONMENT:
            raise ValueError('Unknown saved Enhanced setting.')
        if key in LIMITS:
            value = int(value)
        values[key] = value
    return {**validate(values), 'saved': bool(rows)}


def save(values):
    values = validate(values)
    get()
    with store.connection() as db:
        for key, value in values.items():
            db.execute('INSERT INTO enhanced_settings (key,value) VALUES (?,?) '
                       'ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(value)))
    store.record_event('Enhanced', 'save_settings', detail=', '.join(sorted(values)))


def reset():
    defaults()
    with store.connection() as db:
        db.execute('CREATE TABLE IF NOT EXISTS enhanced_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        db.execute('DELETE FROM enhanced_settings')
    store.record_event('Enhanced', 'reset_settings')


def validate_chunking(size, overlap):
    for key, value in (('chunk_size', size), ('chunk_overlap', overlap)):
        low, high = rag.LIMITS[key]
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f'{key} must be an integer between {low} and {high}.')
    if overlap >= size:
        raise ValueError('Chunk overlap must be smaller than chunk size.')
    return {'chunk_size': size, 'chunk_overlap': overlap}


def chunking_defaults():
    try:
        return validate_chunking(int(os.getenv('ENHANCED_CHUNK_SIZE', '800')),
                                 int(os.getenv('ENHANCED_CHUNK_OVERLAP', '100')))
    except ValueError as exc:
        raise ValueError('Invalid Enhanced build chunking defaults: ' + str(exc)) from exc


def chunking():
    values = chunking_defaults()
    with store.connection() as db:
        db.execute('CREATE TABLE IF NOT EXISTS enhanced_build_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        rows = db.execute('SELECT key,value FROM enhanced_build_settings').fetchall()
    for row in rows:
        if row['key'] not in values:
            raise ValueError('Unknown Enhanced build setting.')
        values[row['key']] = int(row['value'])
    return {**validate_chunking(values['chunk_size'], values['chunk_overlap']),
            'saved': bool(rows)}


def save_chunking(size, overlap):
    values = validate_chunking(size, overlap)
    chunking_defaults()
    with store.connection() as db:
        db.execute('CREATE TABLE IF NOT EXISTS enhanced_build_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        for key, value in values.items():
            db.execute('INSERT INTO enhanced_build_settings VALUES (?,?) '
                       'ON CONFLICT(key) DO UPDATE SET value=excluded.value', (key, str(value)))
    store.record_event('Enhanced', 'save_build_settings', detail=f'{size}/{overlap}')


def reset_chunking():
    chunking_defaults()
    with store.connection() as db:
        db.execute('CREATE TABLE IF NOT EXISTS enhanced_build_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)')
        db.execute('DELETE FROM enhanced_build_settings')
    store.record_event('Enhanced', 'reset_build_settings')
