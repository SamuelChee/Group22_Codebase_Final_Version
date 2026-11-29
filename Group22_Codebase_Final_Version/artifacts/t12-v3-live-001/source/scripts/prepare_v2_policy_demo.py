"""Create only the approved fictional VPN profile update, preserving original v1."""
import json
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import ingest_synthetic_corpus as corpus
from support import dense_v1, store

OLD = 'Confirm that the employee selected the intended company connection. Do not invent a server address.'
NEW = ('For this fictional v2 policy demonstration, select the connection profile named Contoso-Demo-VPN-v2. '
       'This synthetic profile name is not real vendor guidance. Do not invent a server address.')


def main():
    source = store.ROOT / 'corpus' / 'v1'
    database_v1 = store.ROOT / 'data' / 't03-corpus-v1.sqlite3'
    target = store.ROOT / 'corpus' / 'v2'
    database_v2 = store.ROOT / 'data' / 't08-corpus-v2.sqlite3'
    before = dense_v1._load_snapshot(source, database_v1)
    if target.exists() or database_v2.exists():
        raise FileExistsError('Refusing to overwrite an existing v2 corpus or database.')
    original = (source / 'documents' / 'vpn_connect.md').read_bytes()
    if original.count(OLD.encode('utf-8')) != 1:
        raise ValueError('The approved original VPN sentence is not uniquely present.')
    shutil.copytree(source / 'documents', target / 'documents')
    (target / 'documents' / 'vpn_connect.md').write_bytes(original.replace(OLD.encode('utf-8'), NEW.encode('utf-8')))
    manifest = corpus.ingest(target / 'documents', database_v2, target / 'manifest.json',
                             target / 'chunks.jsonl', version='v2')
    for document in manifest['documents']:
        if document['doc_id'] == 'SYN-vpn_connect':
            document['document_version'] = '2'
    (target / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n',
                                         encoding='utf-8')
    if dense_v1._load_snapshot(source, database_v1) != before:
        raise ValueError('Original v1 changed during preparation.')
    changed = [path.name for path in (source / 'documents').glob('*.md')
               if path.read_bytes() != (target / 'documents' / path.name).read_bytes()]
    if changed != ['vpn_connect.md']:
        raise ValueError('The v2 update changed more than the approved document.')
    print(json.dumps({'version': 'v2', 'changed_documents': changed,
                      'document_count': manifest['document_count'], 'chunk_count': manifest['chunk_count'],
                      'corpus_hash': manifest['corpus_hash']}, indent=2))


if __name__ == '__main__':
    main()
