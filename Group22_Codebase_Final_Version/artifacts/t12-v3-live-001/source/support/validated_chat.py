"""Opt-in text-only chat over the isolated, verified development snapshot."""
import asyncio
import os
from dataclasses import asdict
from pathlib import Path
from time import perf_counter
from typing import Callable

from httpx import AsyncClient

from support import answer_contract as contract, dense_v1, enhanced_workflow, hybrid_v1, model_settings, service_context, store, versioned_kb
from support.enhanced_workflow import TurnState

DATABASE = store.ROOT / 'data' / 't03-corpus-v1.sqlite3'
CORPUS = store.ROOT / 'corpus' / 'v1'
DENSE_INDEX = store.ROOT / 'data' / 't04-corpus-v1-chroma'
BM25_INDEX = store.ROOT / 'data' / 't05-corpus-v1-bm25'
RETRIEVERS = {'dense': 'Dense (version-pinned)', 'hybrid': 'Hybrid RRF (version-pinned)'}


def available() -> bool:
    active = Path(os.getenv('SUPPORT_DB', str(store.ROOT / 'data' / 'support.db'))).resolve()
    return active == DATABASE.resolve()


def retrieve(query: str, retriever: str, *, bundle: versioned_kb.Bundle | None = None) -> contract.EvidenceBundle:
    if not available():
        raise ValueError('Validated v1 chat requires the isolated corpus database.')
    if retriever not in RETRIEVERS:
        raise ValueError('Select an explicit dense or hybrid development retriever.')
    if bundle is not None:
        snapshot, chunks = versioned_kb.search(bundle, query, retriever, top_k=contract.TOP_K)
        return contract.from_snapshot(snapshot, chunks)
    snapshot = dense_v1._load_snapshot(CORPUS, DATABASE)
    if retriever == 'dense':
        chunks = dense_v1.search(query, corpus_dir=CORPUS, database=DATABASE, index_dir=DENSE_INDEX, top_k=contract.TOP_K)
    else:
        chunks = hybrid_v1.search(query, corpus_dir=CORPUS, database=DATABASE,
                                  dense_index_dir=DENSE_INDEX, bm25_index_dir=BM25_INDEX,
                                  top_k=contract.TOP_K)['fused']
    dense_v1._ensure_snapshot_unchanged(snapshot, CORPUS, DATABASE)
    return contract.from_snapshot(snapshot, chunks)


async def _turn(query: str, retriever: str, on_phase: Callable[[str], None], *,
                employee_id: str | None = None, local_context_tokens: int = 8192):
    started = perf_counter()
    bundle = None
    context_ledger = []
    pinned = None
    provider, model_name = None, None
    citation_style = None
    provider_display = 'Unavailable'
    service_snapshot = None
    timings = {'retrieval': None, 'generation': None, 'validation': None}
    phase, phase_started = None, None

    def finish_phase():
        if phase is not None and phase_started is not None:
            timings[phase] = (perf_counter() - phase_started) * 1000

    def report_phase(label):
        nonlocal phase, phase_started
        finish_phase()
        on_phase(label)
        phase = {'Retrieving': 'retrieval', 'Generating': 'generation',
                 'Checking references': 'validation', 'Checking service and tickets': 'service_checks'}[label]
        phase_started = perf_counter()

    try:
        if not available():
            raise ValueError('Validated v1 chat requires the isolated corpus database.')
        pinned = versioned_kb.resolve_active(required=False)
        if retriever not in RETRIEVERS:
            raise ValueError('Select an explicit dense or hybrid development retriever.')
        if not isinstance(query, str) or not query.strip():
            raise ValueError('A nonempty text question is required.')
        if employee_id is not None:
            store.validate_employee(employee_id)
        values = model_settings.get()
        citation_style = contract.configured_citation_style()
        settings = model_settings.chat(values)
        provider, model_name = settings['provider'], settings['model']
        provider_display = settings['provider_label']
        model_settings._validate_connection(settings)
        # Streamlit may use a new event loop per turn; never reuse a cached async connection across turns.
        async with AsyncClient(timeout=180) as http_client:
            model = model_settings.build_chat_model(
                values, max_retries=0, http_async_client=http_client).bind(
                    **contract.generation_options(settings, citation_style=citation_style,
                                                  local_context_tokens=local_context_tokens))
            async def check_services_node(_state: TurnState) -> TurnState:
                nonlocal service_snapshot
                assert employee_id is not None
                report_phase('Checking service and tickets')
                service_snapshot = await service_context.read(employee_id, query)
                return {}

            async def retrieve_node(_state: TurnState) -> TurnState:
                nonlocal bundle, context_ledger
                report_phase('Retrieving')
                bundle = await asyncio.to_thread(retrieve, query, retriever, bundle=pinned) if pinned else \
                    await asyncio.to_thread(retrieve, query, retriever)
                bundle, context_ledger = contract.bounded_context(bundle, contract.MAX_CONTEXT_CHARS)
                return {'bundle': bundle}

            async def generate_node(state: TurnState) -> TurnState:
                report_phase('Generating')
                output = await contract.request_generation(
                    model, query, state['bundle'], citation_style=citation_style,
                    service_snapshot=service_snapshot if service_snapshot and service_snapshot['checked'] else None)
                if isinstance(output, contract.GenerationResult):
                    return {'result': output, 'halt': True}
                return {'output': output}

            async def validate_node(state: TurnState) -> TurnState:
                report_phase('Checking references')
                return {'result': contract.validate_generation(
                    state['output'], state['bundle'], citation_style=citation_style)}

            final = await enhanced_workflow.execute(
                retrieve_node, generate_node, validate_node,
                check_services_node=check_services_node if employee_id is not None else None)
            generated = final['result']
            finish_phase()
            phase, phase_started = None, None
    except Exception as exc:
        code = exc.code if isinstance(exc, contract.AnswerValidationError) else (
            'service_checks_failed' if phase == 'service_checks' else 'validated_turn_failed')
        generated = contract.GenerationResult(
            'runtime_error', 'Validated support failed. No ticket submission was attempted.',
            (), None, code,
            type(exc).__name__)
    finally:
        finish_phase()
    duration_ms = (perf_counter() - started) * 1000
    timings['overhead'] = max(0.0, duration_ms - sum(value for value in timings.values() if value is not None))
    if generated.error_code:
        store.record_event('Agent', 'validated_support_turn', 'error',
                           round(duration_ms, 1),
                           detail=generated.error_code + ' · ' + (generated.error_type or ''))
    else:
        store.record_event('Agent', 'validated_support_turn',
                           duration_ms=round(duration_ms, 1),
                           detail=retriever + ' · ' + generated.status)
    return {'answer': generated.answer, 'status': generated.status, 'evidence_ids': list(generated.evidence_ids),
            'raw_output': generated.raw_output, 'error_code': generated.error_code,
            'error_type': generated.error_type, 'provider': provider, 'model': model_name,
            'generation_metadata': generated.generation_metadata, 'context_ledger': context_ledger,
            'max_output_tokens': contract.MAX_OUTPUT_TOKENS,
            'provider_label': provider_display,
            'retriever': retriever, 'citation_style': citation_style,
            'orchestration': enhanced_workflow.SERVICE_VERSION if employee_id is not None else enhanced_workflow.VERSION,
            'contract_version': contract.contract_version(citation_style) if citation_style else contract.CONTRACT_VERSION,
            'corpus_version': bundle.corpus_version if bundle else None,
            'corpus_hash': bundle.corpus_hash if bundle else None,
            'bundle_version': pinned.version if pinned else None,
            'sources': [asdict(p) for p in bundle.passages] if bundle else [],
            'service_snapshot': service_snapshot,
            'trace': service_snapshot['trace'] if service_snapshot else [], 'draft': None,
            'service': service_snapshot['service_ids'][0] if service_snapshot and len(service_snapshot['service_ids']) == 1 else None,
            'duration_ms': round(duration_ms, 1),
            'timings_ms': {key: round(value, 1) if value is not None else None for key, value in timings.items()}}


def stream_reply(query: str, retriever: str, holder: dict,
                 on_phase: Callable[[str], None], *, employee_id: str | None = None):
    async def generator():
        result = await _turn(query, retriever, on_phase, employee_id=employee_id)
        holder['result'] = result
        yield result['answer']
    return generator()
