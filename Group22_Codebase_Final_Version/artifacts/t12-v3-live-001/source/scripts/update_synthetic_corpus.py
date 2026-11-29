"""Expand an unfrozen synthetic corpus without resetting an isolated database."""
import argparse
import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import ingest_synthetic_corpus as corpus
from support import store


def _stage(target, data):
    descriptor, name = tempfile.mkstemp(prefix='.' + target.name + '.', suffix='.tmp', dir=target.parent)
    path = Path(name)
    try:
        with os.fdopen(descriptor, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path


def _validate_snapshot(manifest, old_chunks, documents, chunks, expected_count):
    old_documents = manifest.get('documents', [])
    if (manifest.get('schema_version') != 1 or manifest.get('corpus_version') != corpus.CORPUS_VERSION
            or manifest.get('document_count') != len(old_documents)
            or manifest.get('chunk_count') != len(old_chunks)
            or manifest.get('indexes') != {'dense': 'not built', 'lexical': 'not built'}):
        raise ValueError('The existing manifest is not a compatible, unindexed corpus snapshot.')
    expected_settings = corpus.build_manifest([], [], '')
    if (manifest.get('embedding') != expected_settings['embedding']
            or manifest.get('chunking') != expected_settings['chunking']):
        raise ValueError('The existing manifest model or chunking configuration changed.')
    old_hash = corpus._hash(json.dumps(
        [(item['doc_id'], item['content_hash']) for item in old_documents],
        ensure_ascii=True, separators=(',', ':')).encode('utf-8'))
    if manifest.get('corpus_hash') != old_hash:
        raise ValueError('The existing corpus hash does not match its document metadata.')
    if len(documents) != expected_count or len(documents) <= len(old_documents):
        raise ValueError('The new document count must match the requested expansion.')
    new_documents = {item['doc_id']: item for item in documents}
    new_chunks = {item['chunk_id']: item for item in chunks}
    if (len(new_documents) != len(documents) or len(new_chunks) != len(chunks)
            or len({item['doc_id'] for item in old_documents}) != len(old_documents)
            or len({item['chunk_id'] for item in old_chunks}) != len(old_chunks)):
        raise ValueError('Duplicate document or chunk identifiers are not allowed.')
    if any(new_documents.get(item['doc_id']) != item for item in old_documents):
        raise ValueError('An existing document or its metadata changed; stop for human review.')
    if any(new_chunks.get(item['chunk_id']) != item for item in old_chunks):
        raise ValueError('An existing chunk changed; stop for human review.')
    summaries = [{key: value for key, value in item.items() if key != 'text'} for item in old_chunks]
    if manifest.get('chunks') != summaries:
        raise ValueError('The existing chunk export does not match the manifest.')
    old_ids = {item['doc_id'] for item in old_documents}
    if {item['doc_id'] for item in old_chunks} != old_ids:
        raise ValueError('The existing document and chunk sets do not match.')
    return old_ids


def _validate_database(db, old_manifest, old_ids):
    if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
        raise ValueError('The isolated database failed its integrity check.')
    rows = db.execute(
        'SELECT id,source,title,body,topic,visibility,published FROM knowledge WHERE published=1').fetchall()
    if {row['id'] for row in rows} != old_ids:
        raise ValueError('Published knowledge differs from the existing corpus snapshot.')
    by_id = {row['id']: row for row in rows}
    for item in old_manifest['documents']:
        row = by_id[item['doc_id']]
        if (row['source'] != Path(item['source_uri']).name or row['title'] != item['title']
                or corpus._hash(row['body'].encode('utf-8')) != item['content_hash']
                or row['topic'] != item['topic'] or row['visibility'] != 'internal'):
            raise ValueError('An existing knowledge record changed; stop for human review.')
    settings = dict(db.execute('SELECT key,value FROM rag_settings').fetchall())
    if (settings.get('retrieval_mode') != 'lexical'
            or settings.get('chunk_size') != str(corpus.CHUNK_SIZE)
            or settings.get('chunk_overlap') != str(corpus.CHUNK_OVERLAP)):
        raise ValueError('The isolated database chunking configuration changed.')
    embedding = dict(db.execute("SELECT key,value FROM model_settings WHERE key IN "
                                "('embedding_provider','embedding_model','embedding_base_url')").fetchall())
    if embedding != {'embedding_provider': 'ollama', 'embedding_model': corpus.EMBEDDING_MODEL,
                     'embedding_base_url': corpus.EMBEDDING_ENDPOINT}:
        raise ValueError('The isolated database embedding configuration changed.')


def update(source_dir, database, manifest_path, chunks_path, backup_dir, expected_count):
    source_dir = source_dir.resolve()
    database, manifest_path, chunks_path, backup_dir = (
        path.resolve() for path in (database, manifest_path, chunks_path, backup_dir))
    if database == (store.ROOT / 'data' / 'support.db').resolve():
        raise ValueError('The default application database is not an allowed update target.')
    if len({database, manifest_path, chunks_path, backup_dir}) != 4:
        raise ValueError('Database, manifest, chunks, and backup directory must be distinct.')
    for path in (database, manifest_path, chunks_path):
        if not path.is_file():
            raise FileNotFoundError(f'Existing corpus destination not found: {path}')
    if backup_dir.exists():
        raise FileExistsError(f'Refusing to overwrite an existing backup: {backup_dir}')

    old_manifest_bytes = manifest_path.read_bytes()
    old_chunks_bytes = chunks_path.read_bytes()
    old_manifest = json.loads(old_manifest_bytes)
    old_chunks = [json.loads(line) for line in old_chunks_bytes.splitlines()]
    documents, chunks = corpus.prepare(source_dir)
    old_ids = _validate_snapshot(old_manifest, old_chunks, documents, chunks, expected_count)
    stamp = store.now()
    manifest = corpus.build_manifest(documents, chunks, stamp)
    manifest_bytes = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    chunks_bytes = ''.join(json.dumps(item, ensure_ascii=False, sort_keys=True) + '\n'
                           for item in chunks).encode('utf-8')

    backup_dir.mkdir(parents=True, exist_ok=False)
    (backup_dir / 'manifest.json').write_bytes(old_manifest_bytes)
    (backup_dir / 'chunks.jsonl').write_bytes(old_chunks_bytes)
    staged = []
    replaced = []
    db = None
    try:
        staged_chunks = _stage(chunks_path, chunks_bytes)
        staged.append(staged_chunks)
        staged_manifest = _stage(manifest_path, manifest_bytes)
        staged.append(staged_manifest)
        db = sqlite3.connect(database.as_uri() + '?mode=rw', uri=True, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('BEGIN IMMEDIATE')
        _validate_database(db, old_manifest, old_ids)
        if manifest_path.read_bytes() != old_manifest_bytes or chunks_path.read_bytes() != old_chunks_bytes:
            raise ValueError('The existing manifest or chunks changed during preparation.')
        order = db.execute('SELECT COALESCE(MAX(sort_order), -1) FROM knowledge').fetchone()[0]
        if sorted(path.name for path in source_dir.glob('*.md')) != sorted(chunk['source'] for chunk in chunks):
            raise ValueError('The source document set changed during the update.')
        for document, chunk in zip(documents, chunks):
            path = source_dir / chunk['source']
            if path.is_symlink() or not path.is_file():
                raise ValueError('A source document is no longer a regular, non-symlink file.')
            body = path.read_bytes().decode('utf-8')
            if corpus._hash(body.encode('utf-8')) != document['content_hash']:
                raise ValueError('A source document changed during the update.')
            if document['doc_id'] in old_ids:
                continue
            order += 1
            db.execute(
                'INSERT INTO knowledge VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (document['doc_id'], chunk['source'], document['title'],
                 'Synthetic prototype document: ' + document['title'], body, document['topic'],
                 'internal', '', 1, 0, 0, order, stamp, stamp))
        os.replace(staged_chunks, chunks_path)
        replaced.append((chunks_path, old_chunks_bytes))
        os.replace(staged_manifest, manifest_path)
        replaced.append((manifest_path, old_manifest_bytes))
        db.commit()
    except Exception:
        rollback_error = None
        if db is not None:
            try:
                db.rollback()
            except sqlite3.Error as error:
                rollback_error = error
        try:
            for target, original in reversed(replaced):
                restore = _stage(target, original)
                staged.append(restore)
                os.replace(restore, target)
        except Exception as recovery_error:
            raise RuntimeError(
                f'Update failed and artifact restoration also failed; inspect backups in {backup_dir}.'
            ) from recovery_error
        if rollback_error is not None:
            raise RuntimeError(
                f'Update failed and the database rollback also failed; inspect backups in {backup_dir}.'
            ) from rollback_error
        raise
    finally:
        if db is not None:
            db.close()
        for path in staged:
            path.unlink(missing_ok=True)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--chunks', type=Path, required=True)
    parser.add_argument('--backup-dir', type=Path, required=True)
    parser.add_argument('--expected-count', type=int, required=True)
    args = parser.parse_args()
    manifest = update(args.source_dir, args.database, args.manifest, args.chunks,
                      args.backup_dir, args.expected_count)
    print(f"Updated {manifest['document_count']} synthetic documents and {manifest['chunk_count']} chunks.")
    print(f"Corpus SHA-256: {manifest['corpus_hash']}")
    print('Dense and lexical indexes were not built.')


if __name__ == '__main__':
    main()
