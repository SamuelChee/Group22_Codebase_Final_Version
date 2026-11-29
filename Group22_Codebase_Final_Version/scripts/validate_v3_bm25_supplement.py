"""Independent record/count/hash reconciliation for the BM25 supplement; zero live calls."""
import ast
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys

import tiktoken

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_v3_bm25_supplement as run
from support import store

OUT = run.OUT
REVIEW = OUT / 'semantic-review'
META = store.ROOT / 'artifacts' / 'ai-analysis-packet-002'


def rows(path: Path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def validate() -> dict:
    result = run.read(OUT / 'results.json')
    parent = run.read(REVIEW / 'parent-assessment.json')
    peer = run.read(REVIEW / 'peer-grades.json')
    p = {row['question_id']: row for row in parent['questions']}
    j = {row['review_id']: row for row in peer['grades']}
    mapping = run.read(REVIEW / 'reviewer-mapping.json')
    blinded = run.read(REVIEW / 'blinded-input.json')
    b = {row['review_id']: row for row in blinded['records']}
    original_queries = {row['question_id']: row for row in run.read(OUT / 'deepseek-inline' / 'questions.json')['questions']}
    labels = {row['question_id']: row for row in run.read(OUT / 'deepseek-inline' / 'labels.json')['labels']}
    retrieval = {row['question_id']: row for row in run.read(OUT / 'retrieval-preflight.json')['records']}
    if len(b) != 48 or len(j) != 48 or len(mapping) != 48 or len(p) != 24 or len(original_queries) != 24:
        raise AssertionError('Incomplete grade/input coverage.')
    all_records = []
    agreements = 0
    computed = []
    for style in run.STYLES:
        profile = 'deepseek-' + style
        records = rows(OUT / profile / 'attempts.jsonl')
        if len(records) != 24 or {row['question_id'] for row in records} != set(original_queries):
            raise AssertionError('Missing/duplicate planned cells.')
        manifest = run.read(OUT / profile / 'manifest.json')
        old_manifest = run.read(run.original.OUTPUT / profile / 'manifest.json')
        for key in ('prompts', 'configuration', 'question_set_sha256', 'label_set_sha256',
                    'bundle_manifest_hash', 'corpus_hash', 'top_k'):
            if manifest[key] != old_manifest[key]:
                raise AssertionError('Historical matching gate no longer holds.')
        if manifest['conditions'] != ['bm25'] or len(manifest['schedule']) != 24 or manifest['max_retries'] != 0:
            raise AssertionError('Bounded schedule changed.')
        counts = Counter()
        for record in records:
            qid = record['question_id']
            m = [row for row in mapping if row['question_id'] == qid and row['profile'] == profile]
            if len(m) != 1:
                raise AssertionError('Ambiguous mapping.')
            rid = m[0]['review_id']
            if b[rid]['raw_output'] != record['raw_output'] or b[rid]['question'] != original_queries[qid]['query']:
                raise AssertionError('Judge did not receive exact question/raw answer.')
            if b[rid]['label'] != labels[qid]:
                raise AssertionError('Judge labels differ.')
            if record['condition'] != 'bm25' or record['retrieved'] != retrieval[qid]['retrieved']:
                raise AssertionError('Actual retrieval differs from zero-call preflight.')
            if record['evidence'] != retrieval[qid]['evidence'] or any(
                    row['truncated'] for row in record['context_ledger']):
                raise AssertionError('Actual evidence differs or was truncated.')
            if record['human_correctness_score'] is not None or record['human_citation_support'] is not None:
                raise AssertionError('Human annotations were assigned.')
            raw = json.loads(record['raw_output'])
            valid = record['error_code'] is None
            counts['complete'] += j[rid]['score'] == 2
            counts['parent_complete'] += p[qid]['scores'][parent['order'].index(profile)] == 2
            counts['sum'] += j[rid]['score']
            counts['valid'] += valid
            counts['usable'] += valid and j[rid]['score'] == 2
            counts['strict'] += set(raw) == {'status', 'answer', 'evidence_ids'}
            agreements += p[qid]['scores'][parent['order'].index(profile)] == j[rid]['score']
            all_records.append({'profile': profile, **record})
        computed.append(counts)
        cell = next(row for row in result['cells'] if row['model'] == 'DeepSeek'
                    and row['citation_profile'] == style and row['condition'] == 'bm25')
        for key, count in (('fully_complete', 'complete'), ('parent_fully_complete', 'parent_complete'),
                           ('score_sum', 'sum'), ('valid_contract', 'valid'),
                           ('fully_complete_and_contract_valid', 'usable'), ('strict_three_field_json', 'strict')):
            if cell[key] != counts[count]:
                raise AssertionError(f'Result tally mismatch: {style}/{key}')
    if computed[0] != Counter(complete=22, parent_complete=24, sum=46, valid=19, usable=17, strict=22):
        raise AssertionError('Inline result shape differs from inspected evidence.')
    if computed[1] != Counter(complete=22, parent_complete=24, sum=46, valid=24, usable=22, strict=24):
        raise AssertionError('Sources-only result shape differs from inspected evidence.')
    if agreements != result['parent_peer_agreements'] or agreements != 44:
        raise AssertionError('Agreement mismatch.')
    with (store.ROOT / 'artifacts' / 't14-final-report-001' / 'main-results.csv').open(
            encoding='utf-8', newline='') as handle:
        historical = list(csv.DictReader(handle))
    for old in historical:
        cell = next(row for row in result['cells'] if all(row[key] == old[key]
                    for key in ('model', 'citation_profile', 'condition')))
        if {key: cell[key] for key in old} != old:
            raise AssertionError('Historical metrics were rewritten.')
    if len(result['cells']) != 16 or sum(row['n'] is None for row in result['cells']) != 2:
        raise AssertionError('Missing Gemma BM25 cells not explicit.')
    with (OUT / 'scoring-ledger.csv').open(encoding='utf-8', newline='') as handle:
        scored = list(csv.DictReader(handle))
    if len(scored) != 48 or {row['review_id'] for row in scored} != set(j):
        raise AssertionError('Scoring ledger incomplete.')
    if any(row['human_semantic_score'] or row['citation_entailment'] for row in scored):
        raise AssertionError('Unapproved human/entailment annotations.')
    failed = run.read(OUT / 'failed-responses.json')
    if len(failed) != 5 or Counter(row['error_code'] for row in failed) != Counter(
            invalid_fields=2, refusal_citations=3):
        raise AssertionError('Failure ledger mismatch.')
    manifest = run.read(META / 'manifest.json')
    packet = (store.ROOT / manifest['file']).read_bytes()
    old = (OUT / 'historical-packet' / manifest['file']).read_bytes()
    offset, size = manifest['historical_byte_offset'], manifest['historical_byte_length']
    if packet[offset:offset + size] != old or hashlib.sha256(old).hexdigest() != manifest['prior_packet_sha256']:
        raise AssertionError('Historical packet not byte-identically preserved.')
    if hashlib.sha256(packet).hexdigest() != manifest['sha256'] or len(packet) != manifest['utf8_bytes']:
        raise AssertionError('Current packet integrity mismatch.')
    measured = len(tiktoken.get_encoding('o200k_base').encode(packet.decode('utf-8'), disallowed_special=()))
    if measured != manifest['measured_o200k_base_tokens'] or measured > 700000:
        raise AssertionError('Packet token budget mismatch.')
    suffix = packet[manifest['supplement_byte_offset']:].decode('utf-8')
    block = suffix.split('### Self-contained BM25 raw and paired evidence\n\n```json\n', 1)[1].rsplit('\n```\n', 1)[0]
    payload = json.loads(block)
    if hashlib.sha256(block.encode()).hexdigest() != manifest['self_contained_payload_sha256']:
        raise AssertionError('Self-contained packet payload hash mismatch.')
    if payload['results'] != result or len(payload['paired_scores']) != 48:
        raise AssertionError('Packet results or scores missing.')
    packed = payload['raw_responses_and_supplied_evidence']
    if len(packed) != 48:
        raise AssertionError('Packet raw record coverage missing.')
    for row, original in zip(packed, all_records):
        for key, value in row.items():
            if key == 'question':
                value_expected = original['query']
            else:
                value_expected = original[key]
            if value != value_expected:
                raise AssertionError(f'Packet raw field differs: {key}')
    before = run.read(OUT / 'preflight.json')['protected_hashes']
    after = run.hashes()
    differences = [name for name in before if before[name] != after.get(name)]
    if differences != ['SMARTIT-AI-ANALYSIS-PACKET.md']:
        raise AssertionError(f'Unapproved protected-file changes: {differences}')
    sources = ('support\\evaluation.py', 'scripts\\run_v3_bm25_supplement.py',
               'scripts\\report_v3_bm25_supplement.py', 'scripts\\validate_v3_bm25_supplement.py')
    for name in sources:
        ast.parse((store.ROOT / name).read_text(encoding='utf-8'), filename=name)
    return {'validation_passed': True, 'validated_at_utc': store.now(),
            'raw_answers_verified': 48, 'grades_verified': 48, 'original_result_cells_preserved': 12,
            'current_cells': 16, 'gemma_bm25_missing_cells': 2, 'new_parent_peer_agreement': 44,
            'new_disagreements_retained': 4, 'valid_contracts': 43, 'retained_validation_failures': 5,
            'historical_packet_byte_identical': True, 'packet_sha256': manifest['sha256'],
            'packet_o200k_base_tokens': measured, 'source_syntax_validated': len(sources),
            'protected_original_files_unchanged_except_approved_packet': len(before) - 1,
            'new_model_calls': 0, 'new_embedding_calls': 0, 'human_fields_still_blank': True}


if __name__ == '__main__':
    result = validate()
    for name in ('scripts\\run_v3_bm25_supplement.py', 'scripts\\report_v3_bm25_supplement.py',
                 'scripts\\validate_v3_bm25_supplement.py'):
        target = OUT / 'source' / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(store.ROOT / name, target)
    if run.RUNTIME.exists():
        shutil.rmtree(run.RUNTIME)
    if run.RUNTIME.exists():
        raise AssertionError('Owned isolated runtime was not removed.')
    result['owned_isolated_runtime_removed'] = True
    (OUT / 'validation.json').write_text(json.dumps(result, ensure_ascii=True, indent=2), encoding='utf-8')
    (META / 'validation.json').write_text(json.dumps(result, ensure_ascii=True, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True))
