"""Recheck the report's saved results without packages, models, keys or writes."""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from dataclasses import asdict, dataclass
import hashlib
import json
from pathlib import Path, PureWindowsPath
import re
import sys
from types import ModuleType


ROOT = Path(__file__).resolve().parents[1]
PROFILES = ('deepseek-inline', 'deepseek-sources_only', 'gemma-inline', 'gemma-sources_only')
CONDITIONS = ('no_rag', 'dense', 'hybrid')


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def read_json(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines() if line.strip()]


def unique_rows(rows: list[dict], field: str, label: str) -> dict:
    result = {row[field]: row for row in rows}
    require(len(result) == len(rows), f'Duplicate {field} in {label}.')
    return result


def checked_path(root: Path, relative: str) -> Path:
    path = root.joinpath(*PureWindowsPath(relative).parts).resolve()
    require(path.is_relative_to(root.resolve()), f'Path outside project: {relative}')
    return path


def verify_hash(path: Path, expected: str) -> None:
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    require(actual == expected, f'SHA256 mismatch: {path}')


def archived_validator(path: Path, module_name: str) -> ModuleType:
    # Execute only the archived validator's pure definitions, not application imports.
    classes = {'AnswerValidationError', 'Passage', 'EvidenceBundle', 'ValidatedAnswer'}
    functions = {'check_citation_style', '_unique_object', '_invalid_constant', 'validate'}
    constants = {'STATUSES', 'ID_PATTERN', 'REFERENCE_PATTERN'}
    selected, found = [], set()
    for node in ast.parse(path.read_text(encoding='utf-8'), filename=str(path)).body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef)) and node.name in classes | functions:
            selected.append(node)
            found.add(node.name)
        elif isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in constants:
                selected.append(node)
                found.add(target.id)
    require(found == classes | functions | constants, f'Incomplete archived validator: {path}')
    module = ModuleType(module_name)
    module.__dict__.update(json=json, re=re, dataclass=dataclass, asdict=asdict)
    sys.modules[module_name] = module
    try:
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(path), 'exec'), module.__dict__)
    finally:
        del sys.modules[module_name]
    return module


def evidence_covered(evidence: list[dict], groups: list[list[str]], requirements: list[dict]) -> bool:
    require(len(groups) == len(requirements), 'Evidence groups and text requirements do not align.')
    return all(
        any(item['chunk_id'] in group and requirement['contains'] in item['text'] for item in evidence)
        for group, requirement in zip(groups, requirements))


def verify(root: Path) -> dict:
    primary = root / 'artifacts' / 't12-v3-live-001'
    supplement = root / 'artifacts' / 't12-v3-bm25-supplement-001'
    semantic = root / 'artifacts' / 't12-v3-semantic-review-001'
    corpus = root / 'data' / 't12-v3-indexes-002' / 'v3' / 'corpus'

    historical = read_json(root / 'artifacts' / 't14-final-report-001' / 'manifest.json')
    prefixes = ('artifacts\\t12-v3-live-001\\', 'artifacts\\t12-v3-semantic-review-001\\',
                'corpus\\dev\\v3\\stress_spec.json')
    hashes_checked = 0
    for relative, expected in historical['inputs_sha256'].items():
        if relative.startswith(prefixes):
            verify_hash(checked_path(root, relative), expected)
            hashes_checked += 1
    for relative, expected in read_json(supplement / 'semantic-review' / 'provenance.json')['input_hashes'].items():
        verify_hash(checked_path(root, relative), expected)
        hashes_checked += 1
    require(hashes_checked > 0, 'No original input hashes were checked.')

    validators = {}
    for name, directory in (('primary', primary), ('bm25', supplement)):
        manifest = read_json(directory / 'deepseek-inline' / 'manifest.json')
        path = directory / 'source' / 'support' / 'answer_contract.py'
        verify_hash(path, manifest['code_sha256']['answer_contract.py'])
        validators[name] = archived_validator(path, f'_smartit_{name}_saved_validator')

    question_rows = read_json(primary / 'deepseek-inline' / 'questions.json')['questions']
    questions = unique_rows(question_rows, 'question_id', 'questions')
    labels = unique_rows(read_json(primary / 'deepseek-inline' / 'labels.json')['labels'],
                         'question_id', 'labels')
    cases = unique_rows(read_json(root / 'corpus' / 'dev' / 'v3' / 'stress_spec.json')['cases'],
                        'question_id', 'stress specification')
    require(len(questions) == 24 and questions.keys() == labels.keys() == cases.keys(),
            'Expected the same 24 questions in questions, labels and specification.')
    gold_ids = {key for key, label in labels.items() if label['acceptable_evidence_groups']}
    require(len(gold_ids) == 16, 'Expected 16 questions with required evidence groups.')

    chunks = unique_rows(read_rows(corpus / 'chunks.jsonl'), 'chunk_id', 'corpus chunks')
    corpus_manifest = read_json(corpus / 'manifest.json')
    require(len(chunks) == corpus_manifest['chunk_count'] == 128, 'Expected 128 corpus chunks.')
    require(len(corpus_manifest['documents']) == 10, 'Expected ten source guides.')
    for document in corpus_manifest['documents']:
        verify_hash(checked_path(corpus, document['source_uri']), document['content_hash'])

    peer_rows = read_json(semantic / 'independent-semantic-assessment.json')['questions']
    peer_questions = unique_rows(peer_rows, 'id', 'primary peer grades')
    require(peer_questions.keys() == questions.keys(), 'Primary peer grades do not cover the 24 questions.')
    scores = {}
    for question in peer_rows:
        require(len(question['scores']) == 12, f'Expected 12 primary scores for {question["id"]}.')
        for column, score in enumerate(question['scores']):
            require(type(score) is int and score in (0, 1, 2), 'Invalid peer content score.')
            scores[(PROFILES[column // 3], CONDITIONS[column % 3], question['id'])] = score

    parent_rows = read_json(semantic / 'ai-semantic-grades.json')['grades']
    parent = {(row['profile'], row['condition'], row['question_id']): row['ai_content_score']
              for row in parent_rows}
    require(len(parent_rows) == len(parent) == 288 and parent.keys() == scores.keys(),
            'Primary parent scores do not cover the same 288 outputs.')
    main_agreement = sum(parent[key] == score for key, score in scores.items())

    mapping = read_json(supplement / 'semantic-review' / 'reviewer-mapping.json')
    mapping_by_id = unique_rows(mapping, 'review_id', 'BM25 reviewer mapping')
    peer_bm25 = unique_rows(read_json(supplement / 'semantic-review' / 'peer-grades.json')['grades'],
                            'review_id', 'BM25 peer grades')
    parent_bm25 = read_json(supplement / 'semantic-review' / 'parent-assessment.json')
    parent_questions = unique_rows(parent_bm25['questions'], 'question_id', 'BM25 parent grades')
    require(len(mapping_by_id) == 48 and mapping_by_id.keys() == peer_bm25.keys(),
            'Expected 48 matched BM25 peer grades.')
    require(parent_questions.keys() == questions.keys(), 'BM25 parent question coverage differs.')
    bm25_agreement = 0
    for review_id, item in mapping_by_id.items():
        require(item['profile'] in PROFILES[:2] and item['question_id'] in questions,
                f'Unknown BM25 review mapping: {review_id}')
        key = (item['profile'], 'bm25', item['question_id'])
        require(key not in scores, f'Duplicate BM25 mapping: {key}')
        score = peer_bm25[review_id]['score']
        require(type(score) is int and score in (0, 1, 2), f'Invalid BM25 score: {review_id}')
        scores[key] = score
        index = parent_bm25['order'].index(item['profile'])
        bm25_agreement += score == parent_questions[item['question_id']]['scores'][index]

    cells, coverage, seen = [], {}, set()
    for profile in PROFILES:
        directories = [(primary / profile, CONDITIONS)]
        if profile in PROFILES[:2]:
            directories.append((supplement / profile, ('bm25',)))
        for directory, expected_conditions in directories:
            rows = read_rows(directory / 'attempts.jsonl')
            manifest = read_json(directory / 'manifest.json')
            require(manifest['conditions'] == list(expected_conditions), f'Unexpected conditions: {directory}')
            require(len(rows) == 24 * len(expected_conditions), f'Unexpected attempt count: {directory}')
            require([{'question_id': row['question_id'], 'condition': row['condition']} for row in rows]
                    == manifest['schedule'], f'Attempt schedule mismatch: {directory}')
            for condition in expected_conditions:
                subset = [row for row in rows if row['condition'] == condition]
                require(len(subset) == 24 and {row['question_id'] for row in subset} == questions.keys(),
                        f'Missing or repeated question: {profile}/{condition}')
                counts = Counter()
                for row in subset:
                    qid = row['question_id']
                    key = (profile, condition, qid)
                    require(key not in seen, f'Duplicate attempt: {key}')
                    seen.add(key)
                    require(row['query'] == questions[qid]['query'], f'Question wording differs: {key}')
                    require(row['citation_style'] == profile.split('-', 1)[1], f'Citation style differs: {key}')
                    require(row['corpus_hash'] == corpus_manifest['corpus_hash'], f'Corpus differs: {key}')
                    require(len(row['evidence']) == (0 if condition == 'no_rag' else 5),
                            f'Unexpected supplied passage count: {key}')
                    for passage in row['evidence']:
                        require(passage['text'] == chunks[passage['chunk_id']]['text'],
                                f'Changed or truncated supplied text: {key}/{passage["chunk_id"]}')
                    contract = validators['bm25' if condition == 'bm25' else 'primary']
                    bundle = contract.EvidenceBundle(
                        row['corpus_version'], row['corpus_hash'],
                        tuple(contract.Passage(**passage) for passage in row['evidence']))
                    error = None
                    try:
                        result = contract.validate(row['raw_output'], bundle, require_citations=condition != 'no_rag',
                                                   citation_style=row['citation_style'])
                        if result.status == 'runtime_error':
                            error = 'provider_runtime_error'
                    except contract.AnswerValidationError as exception:
                        error = exception.code
                    require(error == row.get('error_code'), f'Validation outcome differs: {key}')
                    counts['complete'] += scores[key] == 2
                    counts['sum'] += scores[key]
                    counts['valid'] += error is None
                    counts['usable'] += scores[key] == 2 and error is None
                    if condition != 'no_rag' and qid in gold_ids:
                        covered = evidence_covered(row['evidence'], labels[qid]['acceptable_evidence_groups'],
                                                   cases[qid]['evidence_requirements'])
                        coverage_key = (condition, qid)
                        if coverage_key in coverage:
                            require(coverage[coverage_key] == covered, f'Coverage differs between profiles: {coverage_key}')
                        coverage[coverage_key] = covered
                cells.append({'profile': profile, 'search': condition, 'n': 24,
                              'complete': counts['complete'], 'valid': counts['valid'],
                              'usable': counts['usable'], 'mean': counts['sum'] / 24})
    require(len(seen) == 336 and seen == scores.keys(), 'Expected 336 attempts matched to peer scores.')
    return {'replies': len(seen), 'hashes_checked': hashes_checked, 'cells': cells,
            'coverage': {condition: sum(value for (search, _), value in coverage.items() if search == condition)
                         for condition in ('dense', 'hybrid', 'bm25')},
            'main_agreement': main_agreement, 'bm25_agreement': bm25_agreement}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT, help='Project folder; defaults to this script\'s parent folder.')
    args = parser.parse_args()
    try:
        result = verify(args.root.resolve())
    except (OSError, ValueError, KeyError, TypeError, SyntaxError) as exception:
        print(f'Verification failed: {exception}', file=sys.stderr)
        return 1
    print(f'PASS: {result["replies"]} saved replies revalidated; {result["hashes_checked"]} original input hashes checked.')
    print(f'{"Model / citation style":27} {"Search":9} {"Complete":>8} {"Valid":>6} {"Usable":>7} {"Mean/2":>7}')
    for cell in result['cells']:
        print(f'{cell["profile"]:27} {cell["search"]:9} {cell["complete"]:>8} '
              f'{cell["valid"]:>6} {cell["usable"]:>7} {cell["mean"]:>7.3f}')
    print('Each result row contains 24 questions; Gemma BM25 was not run.')
    print('All required evidence groups supplied: ' + ', '.join(
        f'{name} {count}/16' for name, count in result['coverage'].items()))
    print(f'AI score agreement: {result["main_agreement"]}/288 primary, {result["bm25_agreement"]}/48 BM25.')
    print('Content scores are recorded AI judgments, not human grades. No new answers were generated.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
