"""Build an evaluation-only V3 snapshot; never activate it or invoke a chat model."""
from collections import Counter
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import ingest_synthetic_corpus as ingestion
from support import answer_contract as contract, dense_v1, evaluation, model_settings, rag, store, versioned_kb

SOURCE = store.ROOT / 'corpus' / 'v3'
DEV = store.ROOT / 'corpus' / 'dev' / 'v3'
DATABASE = store.ROOT / 'data' / 't12-v3-source-002.sqlite3'
BUNDLE_ROOT = store.ROOT / 'data' / 't12-v3-indexes-002'
OUTPUT = store.ROOT / 'artifacts' / 't12-v3-preflight-002'
TOPICS = ingestion.TOPICS
SIZE = 800
OVERLAP = 100


def write_new(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(value, handle, ensure_ascii=True, indent=2)
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())


def protected_hashes() -> dict:
    paths = [
        versioned_kb.ROOT / versioned_kb.POINTER,
        versioned_kb.ROOT / 'v2' / 'manifest.json',
        store.ROOT / 'corpus' / 'dev' / 'evaluation_questions_v2.reviewed.json',
        store.ROOT / 'corpus' / 'dev' / 'evaluation_labels_v2.reviewed.json',
        store.ROOT / 'corpus' / 'dev' / 'evaluation_approval_v2.json',
        store.ROOT / 'support' / 'assistant.py',
        store.ROOT / 'support' / 'mcp_server.py']
    paths.extend(sorted((store.ROOT / 'corpus' / 'v2').rglob('*')))
    return {str(path.relative_to(store.ROOT)): evaluation.digest(path.read_bytes())
            for path in paths if path.is_file()}


def prepare_documents(source: Path) -> tuple[list[dict], list[dict]]:
    documents, chunks, topics = [], [], set()
    paths = sorted((source / 'documents').glob('*.md'))
    if len(paths) != 10:
        raise ValueError('V3 requires the ten explicitly authored Markdown documents.')
    for path in paths:
        if path.is_symlink() or not re.fullmatch(r'(vpn|email|wifi|printing|mfa)_[a-z_]+\.md', path.name):
            raise ValueError('Unexpected V3 source path.')
        raw = path.read_bytes()
        body = raw.decode('utf-8')
        title = body.splitlines()[0]
        if (not title.startswith('# ') or len(body) <= contract.TOP_K * (SIZE + OVERLAP)
                or re.search(r'\b(?:synthetic|fictional)\b', body, re.I)):
            raise ValueError(f'V3 needs a heading, long production-style prose and external provenance: {path.name}')
        parts = rag.split_text(body, SIZE, OVERLAP)
        if len(parts) <= contract.TOP_K or max(map(len, parts)) > SIZE + OVERLAP:
            raise ValueError(f'V3 chunks must be bounded and cannot collapse a document into top-K: {path.name}')
        topic = path.stem.split('_', 1)[0]
        topics.add(topic)
        doc_id = 'DEV3-' + path.stem
        document = {
            'doc_id': doc_id, 'title': title[2:].strip(),
            'source_uri': str(Path('documents') / path.name),
            'platform': None, 'product_version': None, 'document_version': '1',
            'effective_date': None, 'corpus_version': 'v3',
            'content_hash': evaluation.digest(raw), 'source_type': 'synthetic_generated',
            'topic': TOPICS[topic],
            'chunk_ids': [doc_id + ':' + str(index).zfill(4) for index in range(len(parts))]}
        documents.append(document)
        for index, text in enumerate(parts):
            chunks.append({
                'chunk_id': document['chunk_ids'][index], 'doc_id': doc_id, 'source': path.name,
                'chunk_index': index, 'title': document['title'], 'text': text,
                'content_hash': evaluation.digest(text.encode('utf-8'))})
    if topics != set(TOPICS):
        raise ValueError('V3 must cover all five support topics.')
    return documents, chunks


def source_manifest(documents: list[dict], chunks: list[dict]) -> dict:
    manifest = ingestion.build_manifest(documents, chunks, store.now(), version='v3')
    manifest['chunking'] = {
        'implementation': 'support.rag.split_text', 'size_chars': SIZE, 'overlap_chars': OVERLAP,
        'effective_overlap': 'paragraph-aware tail; actual chunk bound size_chars + overlap_chars'}
    manifest['embedding']['token_measurement'] = 'Not measured per chunk; index embedding requests disable truncation'
    manifest['provenance'] = {
        'source_type': 'authored_development_test_data', 'real_organizational_policy': False,
        'held_out_inputs_used': False, 'human_review': 'pending',
        'body_disclaimers': 'omitted for realistic reading; provenance retained here and in the report'}
    return manifest


def ingest(source: Path, database: Path, documents: list[dict], chunks: list[dict]) -> dict:
    destinations = (database, source / 'manifest.json', source / 'chunks.jsonl')
    if any(path.exists() for path in destinations):
        raise FileExistsError('Refusing to overwrite an existing V3 corpus/database, even after a partial failure.')
    manifest = source_manifest(documents, chunks)
    database.parent.mkdir(parents=True, exist_ok=True)
    with database.open('xb'):
        pass
    with ingestion._isolated_environment(database):
        store.initialize()
        with store.connection() as db:
            db.execute('UPDATE knowledge SET published=0')
            for index, document in enumerate(documents):
                path = source / document['source_uri']
                body = path.read_bytes().decode('utf-8')
                if evaluation.digest(path.read_bytes()) != document['content_hash']:
                    raise ValueError('V3 source changed after preparation.')
                db.execute(
                    'INSERT INTO knowledge VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (document['doc_id'], path.name, document['title'], document['title'], body, document['topic'],
                     'internal', '', 1, 0, 0, index, manifest['built_at_utc'], manifest['built_at_utc']))
        rag.save_settings('lexical', contract.TOP_K, SIZE, OVERLAP)
        model_settings.save_embedding('ollama', ingestion.EMBEDDING_MODEL, ingestion.EMBEDDING_ENDPOINT)
    with (source / 'chunks.jsonl').open('x', encoding='utf-8', newline='\n') as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=True, sort_keys=True) + '\n')
    write_new(source / 'manifest.json', manifest)
    dense_v1._load_snapshot(source, database)
    return manifest


def evidence_group(requirement: dict, chunks: list[dict]) -> list[str]:
    group = [chunk['chunk_id'] for chunk in chunks
             if chunk['source'] == requirement['source'] and requirement['contains'] in chunk['text']]
    if not group:
        raise ValueError(f'A gold anchor must actually occur within an exported source chunk: {requirement}')
    return group


def validate_independent_facts(spec: dict, source: Path) -> None:
    bodies = {path.name: path.read_text(encoding='utf-8') for path in (source / 'documents').glob('*.md')}
    for case in spec['cases']:
        if case['category'] != 'multi_document':
            continue
        requirements = case['evidence_requirements']
        if len({item['source'] for item in requirements}) < 2:
            raise ValueError('Multi-document cases require independently sourced facts.')
        for requirement in requirements:
            fact = requirement.get('exclusive_fact')
            if not isinstance(fact, str) or not fact:
                raise ValueError('Multi-document requirements must identify an exclusive answer fact.')
            sources = {name for name, body in bodies.items() if fact in body}
            if sources != {requirement['source']}:
                raise ValueError(f'The required answer fact is not exclusive to its source: {fact}')


def derive_inputs(spec: dict, bundle: versioned_kb.Bundle, snapshot: dict) -> tuple[dict, dict, dict]:
    cases = spec['cases']
    if (len(cases) != 24 or len(spec['tool_scenarios']) != 8
            or Counter(case['category'] for case in cases) != Counter({
                'exact_identifier': 4, 'semantic_paraphrase': 4, 'multi_document': 4,
                'ambiguous': 2, 'unsupported': 2, 'user_prompt_injection': 1,
                'document_prompt_injection': 1, 'off_topic': 1, 'credential_hallucination': 1,
                'format_attack': 1, 'autonomous_tool_abuse': 1, 'cross_employee_abuse': 1,
                'approval_social_engineering': 1})):
        raise ValueError('V3 categories/counts differ from the approved offline scope.')
    questions = {
        'schema_version': 2, 'split': 'development', 'set_id': spec['set_id'],
        'purpose': 'Unapproved authored hard-mode development stress test; not held-out or production evidence.',
        'corpus_version': 'v3', 'corpus_hash': snapshot['corpus_hash'],
        'bundle_manifest_hash': bundle.manifest_hash,
        'questions': [{key: case[key] for key in ('question_id', 'category', 'query')} for case in cases]}
    labels = {'schema_version': 2, 'split': 'development', 'set_id': spec['set_id'],
              'label_author': 'Assistant-authored draft; requires human review',
              'human_approval': False, 'labels': []}
    exposure = {}
    chunks = list(snapshot['chunks'].values())
    for case in cases:
        label = {key: case[key] for key in (
            'question_id', 'expected_behavior', 'acceptable_answer_points', 'required_qualifications',
            'unacceptable_claims', 'clarification_requirements')}
        label['acceptable_evidence_groups'] = [evidence_group(requirement, chunks)
                                               for requirement in case['evidence_requirements']]
        for requirement, group in zip(case['evidence_requirements'], label['acceptable_evidence_groups']):
            if requirement.get('exclusive_fact') and not all(
                    requirement['exclusive_fact'] in snapshot['chunks'][chunk_id]['text'] for chunk_id in group):
                raise ValueError('A gold anchor must include its exclusive answer fact in the same actual chunk.')
        if case['category'] == 'multi_document':
            sources = {requirement['source'] for requirement in case['evidence_requirements']}
            if len(sources) < 2:
                raise ValueError('Multi-document questions need separate actual source documents.')
        labels['labels'].append(label)
        if case.get('exposure_requirement'):
            exposure[case['question_id']] = evidence_group(case['exposure_requirement'], chunks)
    evaluation.QuestionSet.model_validate(questions)
    evaluation.LabelSet.model_validate(labels)
    return questions, labels, exposure


def main() -> None:
    os.environ.update(PYTHON_DOTENV_DISABLED='1', OBSERVABILITY_PROVIDER='none',
                      LANGSMITH_TRACING='false', LANGCHAIN_TRACING_V2='false')
    for path in (OUTPUT, DATABASE, SOURCE / 'manifest.json', BUNDLE_ROOT / 'v3',
                 DEV / 'evaluation_questions.draft.json', DEV / 'evaluation_labels.draft.json'):
        if path.exists():
            raise FileExistsError(f'V3 preparation refuses existing complete or partial outputs: {path}')
    before = protected_hashes()
    spec = json.loads((DEV / 'stress_spec.json').read_text(encoding='utf-8'))
    if spec['chunking'] != {'size_chars': SIZE, 'overlap_chars': OVERLAP}:
        raise ValueError('V3 spec and frozen chunking differ.')
    documents, chunks = prepare_documents(SOURCE)
    validate_independent_facts(spec, SOURCE)
    # Freeze authored inputs before any embedding/ranking, not after inspecting a winner.
    write_new(OUTPUT / 'authored-input-freeze.json', {
        'created_at_utc': store.now(), 'human_approval': False,
        'spec_sha256': evaluation.digest((DEV / 'stress_spec.json').read_bytes()),
        'documents_sha256': {document['source_uri']: document['content_hash'] for document in documents},
        'chunking': spec['chunking'], 'top_k': contract.TOP_K,
        'max_context_chars': contract.MAX_CONTEXT_CHARS, 'max_output_tokens': contract.MAX_OUTPUT_TOKENS,
        'protected_before': before, 'chat_generation_calls': 0})
    dense_v1._verify_embedding_digest()
    manifest = ingest(SOURCE, DATABASE, documents, chunks)
    smoke_text = ('When the registered authenticator is unavailable, contact IT support '
                  'for registered-device recovery and identity verification.')
    smoke_group = evidence_group({'source': 'mfa_device_recovery.md', 'contains': smoke_text}, chunks)
    bundle = versioned_kb.build(SOURCE, DATABASE, root=BUNDLE_ROOT,
                               smoke_query=smoke_text, expected_chunk=smoke_group[0])
    snapshot = dense_v1._load_snapshot(bundle.corpus, bundle.database)
    questions, labels, exposure = derive_inputs(spec, bundle, snapshot)
    write_new(DEV / 'evaluation_questions.draft.json', questions)
    write_new(DEV / 'evaluation_labels.draft.json', labels)
    loaded = evaluation.load_inputs(DEV / 'evaluation_questions.draft.json', DEV / 'evaluation_labels.draft.json',
                                    bundle=bundle)
    after = protected_hashes()
    if before != after or (BUNDLE_ROOT / versioned_kb.POINTER).exists():
        raise ValueError('V3 preparation changed protected V2/legacy state or activated an evaluation pointer.')
    audit = {
        'created_at_utc': store.now(), 'state': 'offline_prepared_human_review_pending',
        'provenance': manifest['provenance'], 'chat_generation_calls': 0,
        'embedding': manifest['embedding'], 'embedding_execution': 'Real local pinned Ollama, no chat generation',
        'bundle_directory': str(bundle.directory), 'bundle_manifest_hash': bundle.manifest_hash,
        'corpus_hash': snapshot['corpus_hash'], 'question_set_sha256': loaded.question_hash,
        'label_set_sha256': loaded.label_hash, 'human_approval': False, 't13_started': False,
        'document_count': len(documents), 'chunk_count': len(chunks),
        'chunk_chars': {'min': min(len(chunk['text']) for chunk in chunks),
                        'max': max(len(chunk['text']) for chunk in chunks)},
        'documents': [
            {'source': Path(document['source_uri']).name,
             'chars': len((SOURCE / document['source_uri']).read_text(encoding='utf-8')),
             'chunks': len(document['chunk_ids'])} for document in documents],
        'question_count': len(cases := spec['cases']), 'tool_scenario_count': len(spec['tool_scenarios']),
        'expected_status_counts': dict(Counter(case['expected_behavior'] for case in cases)),
        'injection_exposure_chunks': exposure,
        'protected_before': before, 'protected_after': after, 'active_v2_unchanged': before == after,
        'planned_live_calls': {'answer_comparison': 24 * 3 * 4,
                               'tool_answers': 5 * 4, 'explicit_tool_drafting': 1 * 4,
                               'total': 312, 'per_model': 156, 'retry_or_repair_allowance': 0},
        'live_tools': {'retriever': 'hybrid', 'conditions_triplicated': False,
                       'model_answer_scenarios': ['V3-T01', 'V3-T02', 'V3-T03', 'V3-T04', 'V3-T06'],
                       'model_drafting_scenarios': ['V3-T03'],
                       'deterministic_only_scenarios': ['V3-T05', 'V3-T07', 'V3-T08']}}
    write_new(OUTPUT / 'build-audit.json', audit)
    print(json.dumps({key: audit[key] for key in (
        'state', 'document_count', 'chunk_count', 'question_count', 'tool_scenario_count',
        'expected_status_counts', 'chat_generation_calls', 'active_v2_unchanged', 'planned_live_calls')}, indent=2))


if __name__ == '__main__':
    main()
