"""Local administration and inspection surface for the development team."""
import os
from pathlib import Path
from time import perf_counter
import streamlit as st

from support import store, content, rag, model_settings
from support import enhanced_settings, answer_contract, versioned_kb
from support.diagnostics import check_components
from support.retrieval import search

MODES = {'lexical': 'Sparse (lexical BM25)', 'chroma': 'Dense (vector similarity)',
         'hybrid': 'Hybrid (dense + sparse)'}
SNAPSHOT_MODE = 't04_dense_v1'
BM25_SNAPSHOT_MODE = 't05_bm25_v1'
HYBRID_SNAPSHOT_MODE = 't05_hybrid_v1'
SNAPSHOT_MODES = {SNAPSHOT_MODE, BM25_SNAPSHOT_MODE, HYBRID_SNAPSHOT_MODE}
INSPECTION_MODES = {**MODES, SNAPSHOT_MODE: 'Dense (isolated pinned v1 snapshot)',
                    BM25_SNAPSHOT_MODE: 'BM25 (isolated pinned v1 diagnostic)',
                    HYBRID_SNAPSHOT_MODE: 'Hybrid RRF (isolated pinned v1 snapshot)'}
T04_DATABASE = store.ROOT / 'data' / 't03-corpus-v1.sqlite3'
T04_INDEX = store.ROOT / 'data' / 't04-corpus-v1-chroma'
T04_CORPUS = store.ROOT / 'corpus' / 'v1'
T05_BM25_INDEX = store.ROOT / 'data' / 't05-corpus-v1-bm25'


def notice(message):
    st.session_state['developer_notice'] = message
    st.rerun()


def services_panel():
    st.subheader('Service controls')
    st.caption('Publish a disruption, post progress, or resolve an incident. The status page and MCP checks read the same records.')
    snapshots = store.list_services()
    st.dataframe([{'Service': s['name'], 'Health': s['health'], 'Incident': s['incident']['id'] if s['incident'] else '—', 'Updated': s['updated_at']} for s in snapshots], hide_index=True, width='stretch')
    sid = st.selectbox('Service to configure', list(store.SERVICES), format_func=store.SERVICES.get, key='dev_service')
    current = store.get_service_status(sid)
    with st.form('dev_service_form_' + sid):
        c1, c2 = st.columns(2)
        health = c1.selectbox('Service health', store.HEALTH, index=store.HEALTH.index(current['health']))
        stage = c2.selectbox('Incident stage', store.STAGES, index=store.STAGES.index(current['incident']['stage'] if current['incident'] else 'investigating'))
        title = st.text_input('Incident title', value=current['incident']['title'] if current['incident'] else f'{store.SERVICES[sid]} disruption', max_chars=150)
        body = st.text_area('Status update', max_chars=3000)
        st.caption('Operational pairs with resolved; degraded or major_outage pairs with an active incident stage.')
        if st.form_submit_button('Publish status update', type='primary'):
            try:
                iid = store.publish_status(sid, health, stage, title, body)
                notice('Service status published: ' + iid)
            except ValueError as exc:
                st.error(str(exc))


def announcements_panel():
    st.subheader('Announcements')
    rows = content.list_announcements(include_unpublished=True)
    options = {r['id']: r for r in rows}
    selected = st.selectbox('Announcement', ['new'] + list(options), format_func=lambda k: 'Create announcement' if k == 'new' else options[k]['title'])
    record = options.get(selected, {})
    with st.form('announcement_editor_' + selected):
        title = st.text_input('Announcement title', value=record.get('title', ''), max_chars=180)
        body = st.text_area('Announcement body', value=record.get('body', ''), height=180, max_chars=12000)
        published = st.checkbox('Publish on employee homepage', value=bool(record.get('published', True)))
        if st.form_submit_button('Save announcement', type='primary'):
            try:
                content.save_announcement(title, body, published, record.get('id'))
                notice('Announcement saved. Published notices appear on Home.')
            except ValueError as exc:
                st.error(str(exc))
    st.caption('Uncheck publishing to keep a draft or remove a notice from the homepage without deleting it.')
    if rows:
        st.dataframe([{'Title': r['title'], 'Published': bool(r['published']), 'Updated': r['updated_at']} for r in rows], hide_index=True, width='stretch')


def knowledge_panel():
    st.subheader('Knowledge & articles')
    st.caption('Manage portal articles and legacy retrieval. Validated chat uses separate immutable knowledge bundles.')
    rows = content.list_articles(include_unpublished=True)
    options = {r['id']: r for r in rows}
    selected = st.selectbox('Knowledge entry', ['new'] + list(options), format_func=lambda k: 'Create article' if k == 'new' else options[k]['title'])
    record = options.get(selected, {})
    upload = st.file_uploader('Optional text or Markdown file', type=['txt', 'md'], key='knowledge_upload_' + selected,
                              help='This editor accepts UTF-8 text or Markdown up to 600 KB.')
    uploaded = None
    if upload is not None:
        if upload.size > 600000:
            st.error('Choose a file smaller than 600 KB.')
        else:
            try:
                uploaded = upload.getvalue().decode('utf-8-sig')
            except UnicodeDecodeError:
                st.error('The file must use UTF-8 text encoding.')
    with st.form('knowledge_editor_' + selected):
        title = st.text_input('Article title', value=record.get('title', ''), max_chars=180)
        summary = st.text_area('Short summary', value=record.get('summary', ''), max_chars=500, height=80)
        body = st.text_area('Knowledge text (Markdown supported)', value=record.get('body', ''), height=240, max_chars=150000)
        use_upload = st.checkbox('Use uploaded file instead of the text above', value=uploaded is not None)
        c1, c2 = st.columns(2)
        topic = c1.text_input('Topic', value=record.get('topic', 'IT support'), max_chars=100)
        visibility = c2.selectbox('Visibility', ['internal', 'public'], index=0 if record.get('visibility', 'internal') == 'internal' else 1)
        origin = st.text_input('Original source URL (optional)', value=record.get('origin_url', ''), help='Attribution only. This form does not download or crawl the URL.')
        c1, c2, c3 = st.columns(3)
        published = c1.checkbox('Published for retrieval', value=bool(record.get('published', True)))
        recommended = c2.checkbox('Recommended on Home', value=bool(record.get('recommended', False)))
        featured = c3.checkbox('Featured article', value=bool(record.get('featured', False)))
        st.caption('Internal = employee retrieval only. Public = public and employee retrieval. Drafts are excluded from both. Newest edited recommendations appear first.')
        if st.form_submit_button('Save knowledge article', type='primary'):
            try:
                if use_upload and uploaded is None:
                    raise ValueError('Upload a valid UTF-8 file, or uncheck the uploaded-file option.')
                content.save_article(title, summary, uploaded if use_upload else body, topic, visibility, origin,
                                     published, recommended, featured, record.get('id'))
                notice('Article saved for portal search and legacy retrieval. Validated knowledge bundles are unchanged.')
            except ValueError as exc:
                st.error(str(exc))
    st.divider()
    if rows:
        st.dataframe([{'Title': r['title'], 'Source': r['source'], 'Visibility': r['visibility'], 'Published': bool(r['published']), 'Recommended': bool(r['recommended']), 'Featured': bool(r['featured'])} for r in rows], hide_index=True, width='stretch')


def enhanced_bundle_summary():
    bundle = versioned_kb.resolve_active(required=False)
    if bundle is None:
        st.warning('No active bundle; Enhanced uses the original pinned V1 snapshot.')
        return
    import json
    manifest = json.loads((bundle.directory / 'manifest.json').read_text(encoding='utf-8'))
    st.markdown('**Active Enhanced knowledge: ' + bundle.version + '**')
    st.json({'version': bundle.version, 'chunk_count': manifest['chunk_count'],
             'chunking': manifest['chunker'], 'embedding': manifest['embedding'],
             'retrieval_configuration': manifest['retrieval_configuration']})
    st.caption('Read-only built-bundle settings. Use Knowledge versions to build, activate or roll back; '
               'changing Models or legacy RAG settings does not rebuild this bundle.')


def enhanced_settings_panel():
    st.subheader('Enhanced RAG and generation settings')
    try:
        settings = enhanced_settings.get()
        st.caption('Saved UI override' if settings['saved'] else 'Environment defaults; no saved UI override.')
        with st.form('enhanced_runtime_settings'):
            retriever = st.selectbox('Default Enhanced retriever', ['hybrid', 'dense'],
                                    index=['hybrid', 'dense'].index(settings['retriever']))
            citation = st.selectbox('Enhanced citation style', ['inline', 'sources_only'],
                                   index=['inline', 'sources_only'].index(settings['citation_style']))
            values = {'retriever': retriever, 'citation_style': citation}
            for key, label in (('top_k', 'Enhanced top-N passages'),
                               ('max_context_chars', 'Enhanced evidence budget (characters)'),
                               ('max_output_tokens', 'Enhanced maximum output tokens'),
                               ('local_context_tokens', 'Enhanced Ollama context tokens')):
                low, high = enhanced_settings.LIMITS[key]
                values[key] = int(st.number_input(label, low, high, settings[key]))
            st.caption('Temperature 0, seed 0, no generation retries or output repair. '
                       'Ollama uses native no-truncation protection. API context is provider-managed.')
            if st.form_submit_button('Save Enhanced settings'):
                try:
                    enhanced_settings.save(values)
                except ValueError as exc:
                    st.error('Enhanced settings not saved: ' + str(exc))
                    store.record_event('Enhanced', 'save_settings', 'error', detail=str(exc))
                else:
                    st.session_state.pop('validated_chat_retriever', None)
                    notice('Enhanced settings saved. New turns and ticket drafts use them.')
        if st.button('Reset Enhanced to environment defaults'):
            enhanced_settings.reset()
            st.session_state.pop('validated_chat_retriever', None)
            notice('Enhanced settings reset to environment defaults.')
        chunking_settings_panel()
        enhanced_bundle_summary()
    except (ValueError, OSError) as exc:
        st.error('Enhanced settings unavailable: ' + str(exc))
        store.record_event('Enhanced', 'settings_ui', 'error', detail=type(exc).__name__)


def chunking_settings_panel():
    settings = enhanced_settings.chunking()
    st.markdown('**Chunking defaults for new Enhanced builds**')
    st.caption('Saved build override' if settings['saved'] else 'Environment build defaults; no saved override.')
    st.caption('Requested build settings only. Saving does not rechunk or change active answers.')
    with st.form('enhanced_chunking_defaults'):
        size = st.number_input('Build chunk size (characters)', 200, 4000, settings['chunk_size'])
        overlap = st.number_input('Build chunk overlap (characters)', 0, 600, settings['chunk_overlap'])
        if st.form_submit_button('Save chunking defaults'):
            try:
                enhanced_settings.save_chunking(int(size), int(overlap))
            except ValueError as exc:
                st.error('Chunking defaults not saved: ' + str(exc))
                store.record_event('Enhanced', 'save_build_settings', 'error', detail=str(exc))
            else:
                notice('Chunking defaults saved. Build and activate a new bundle separately.')
    if st.button('Reset chunking defaults to environment'):
        enhanced_settings.reset_chunking()
        notice('Build chunking defaults reset; active bundle unchanged.')


def settings_panel():
    enhanced_settings_panel()
    with st.expander('Legacy POC RAG settings (does not configure Enhanced)'):
        legacy_settings_panel()


def legacy_settings_panel():
    st.subheader('RAG settings')
    st.caption('Configure legacy retrieval. Validated chat uses its pinned bundle and separate retriever selection.')
    settings = rag.get_settings()
    index = rag.index_status('internal', settings)
    embedding = index['embedding']
    a, b, c, d = st.columns(4)
    a.metric('Mode', MODES[settings['retrieval_mode']].split(' ')[0])
    b.metric('Top-N passages', settings['top_k'])
    c.metric('Chunk size', settings['chunk_size'])
    d.metric('Chunk overlap', settings['chunk_overlap'])
    st.caption('Saved override' if settings['saved'] else 'Using POC defaults (mode from environment; numeric values from code). Last saved: ' + (settings['updated_at'] or 'never'))
    st.caption(f"Embedding model: `{settings['embedding_model']}` ({settings['embedding_provider']}) — change it in the Models workspace.")

    with st.form('rag_settings_form'):
        mode = st.radio('Retrieval mode', list(MODES), index=list(MODES).index(settings['retrieval_mode']),
                        format_func=MODES.get, horizontal=True)
        top_k = st.number_input('Top-N passages returned', 1, 10, int(settings['top_k']))
        left, right = st.columns(2)
        chunk_size = left.number_input('Chunk size (characters)', 200, 4000, int(settings['chunk_size']), step=50)
        chunk_overlap = right.number_input('Chunk overlap (characters)', 0, 600, int(settings['chunk_overlap']), step=10)
        st.caption('Sparse retrieval scores chunks with BM25. Dense retrieval embeds the same chunks into Chroma. Hybrid fuses both rankings; it falls back to sparse when embeddings are unavailable.')
        if st.form_submit_button('Save RAG settings', type='primary'):
            try:
                rag.save_settings(mode, int(top_k), int(chunk_size), int(chunk_overlap))
                notice('Legacy RAG settings saved. Validated chat settings are unchanged.')
            except ValueError as exc:
                st.error(str(exc))

    if st.button('Reset to environment defaults'):
        rag.reset_settings()
        notice('RAG settings reset to environment defaults.')

    st.divider()
    st.markdown('**Dense retrieval readiness**')
    if embedding['available']:
        st.success(f"Embedding model `{embedding['model']}` is installed in Ollama.")
    else:
        st.warning(f"Embedding model `{embedding['model']}` is not installed, so dense and hybrid retrieval cannot build an index.")
        st.code('ollama pull ' + embedding['model'], language='powershell')
        st.caption('An administrator runs this once in a terminal, then reloads the portal. The portal never downloads models automatically. Sparse retrieval keeps working without it.')

    st.markdown('**Corpus and chunking preview**')
    stats = rag.corpus_stats('internal', settings)
    st.caption(f"{stats['article_count']} published internal articles · {stats['chunk_count']} chunks · {stats['characters']:,} characters with chunk size {settings['chunk_size']} and overlap {settings['chunk_overlap']}.")
    if stats['articles']:
        st.dataframe(stats['articles'], hide_index=True, width='stretch')

    st.markdown('**Vector index**')
    st.caption(f"Collection `{index['collection']}` · {index['indexed_chunks']} of {index['expected_chunks']} expected chunks · `{index['directory']}`")
    if index['error']:
        st.error('Index inspection failed: ' + index['error'])
    elif index['built']:
        st.success('The index matches the current knowledge, embedding model, and chunk settings.')
    else:
        st.info('No index exists for the current settings. Dense retrieval builds it on the first search, or build it now.')
    if index['collections']:
        st.dataframe([{'Collection': entry['name'], 'Chunks': entry['chunks'],
                       'Active': entry['name'] == index['collection']} for entry in index['collections']],
                     hide_index=True, width='stretch')
    left, right = st.columns(2)
    if left.button('Build or rebuild vector index', type='primary', disabled=not embedding['available']):
        try:
            with st.spinner('Embedding published chunks…'):
                built = rag.rebuild_index('internal')
            notice(f"Index built with {built['chunks']} chunks in {built['collection']}.")
        except Exception as exc:
            st.error(f"Index build failed ({type(exc).__name__}): {exc}")
    confirmed = st.checkbox('Confirm deletion of legacy vector indexes',
                            help='Removes legacy vector collections only. Pinned knowledge bundles are not changed.')
    if right.button('Delete vector indexes', disabled=not confirmed):
        try:
            removed = rag.clear_indexes()
            notice(f'Deleted {removed} vector collection(s). Sparse retrieval is unaffected.')
        except Exception as exc:
            st.error(f'Deleting indexes failed ({type(exc).__name__}): {exc}')


def retrieval_panel():
    enhanced_inspection_panel()
    with st.expander('Legacy POC and original V1 retrieval inspection'):
        legacy_retrieval_panel()


def enhanced_inspection_panel():
    st.subheader('Enhanced active-bundle inspection')
    try:
        settings = enhanced_settings.get()
        with st.form('enhanced_retrieval_inspector'):
            mode = st.selectbox('Enhanced inspection retriever', ['hybrid', 'dense'],
                               index=['hybrid', 'dense'].index(settings['retriever']))
            query = st.text_input('Enhanced inspection query')
            submitted = st.form_submit_button('Inspect Enhanced retrieval')
        if submitted:
            st.session_state.pop('enhanced_inspection', None)
            if not query.strip():
                raise ValueError('Enter an Enhanced inspection query.')
            from support import validated_chat
            if not validated_chat.available():
                raise ValueError('Enhanced requires the isolated application database.')
            pinned = versioned_kb.resolve_active(required=False)
            bundle = validated_chat.retrieve(query, mode, bundle=pinned, top_k=settings['top_k'])
            bounded, ledger = answer_contract.bounded_context(bundle, settings['max_context_chars'])
            from dataclasses import asdict
            st.session_state['enhanced_inspection'] = {
                'query': query, 'retriever': mode, 'version': bundle.corpus_version,
                'runtime_settings': settings, 'context_ledger': ledger,
                'supplied_passages': [asdict(p) for p in bounded.passages]}
        if st.session_state.get('enhanced_inspection'):
            st.caption('Recorded inspection; uses the same top-N and evidence budget as Enhanced answers. No generation.')
            st.json(st.session_state['enhanced_inspection'])
    except (ValueError, OSError) as exc:
        st.error('Enhanced inspection failed: ' + str(exc))
        store.record_event('Enhanced', 'inspection', 'error', detail=type(exc).__name__)


def legacy_retrieval_panel():
    st.subheader('RAG inspection')
    st.caption('Inspect exactly which published passages are available to an audience, with scores, chunk positions, and the document reference the chat would attach.')
    st.caption('The pinned v1 options are isolated development inspectors; they do not change chat retrieval.')
    settings = rag.get_settings()
    with st.form('retrieval_inspector'):
        audience = st.radio('Retrieval audience', ['internal', 'public'], horizontal=True)
        left, right = st.columns(2)
        mode = left.selectbox('Retrieval mode', list(INSPECTION_MODES),
                              index=list(INSPECTION_MODES).index(settings['retrieval_mode']),
                              format_func=INSPECTION_MODES.get)
        top_k = right.number_input('Top-N passages', 1, 10, int(settings['top_k']))
        query = st.text_input('Test query', placeholder='e.g. VPN authentication')
        submitted = st.form_submit_button('Inspect retrieval', type='primary')
    if submitted:
        st.session_state.pop('retrieval_inspection', None)
        if not query.strip():
            st.warning('Enter a test query.')
        else:
            try:
                started = perf_counter()
                comparison = None
                with st.spinner('Retrieving published knowledge…'):
                    if mode in SNAPSHOT_MODES:
                        from support import bm25_v1, dense_v1, hybrid_v1
                        active_db = Path(os.getenv('SUPPORT_DB', str(store.ROOT / 'data' / 'support.db'))).resolve()
                        if audience != 'internal' or active_db != T04_DATABASE.resolve():
                            raise ValueError('The pinned v1 inspector requires the isolated corpus database and internal audience.')
                        if mode == SNAPSHOT_MODE:
                            result = dense_v1.search(query, corpus_dir=T04_CORPUS, database=T04_DATABASE,
                                                     index_dir=T04_INDEX, top_k=int(top_k))
                        elif mode == BM25_SNAPSHOT_MODE:
                            result = bm25_v1.search(query, corpus_dir=T04_CORPUS, database=T04_DATABASE,
                                                    index_dir=T05_BM25_INDEX, top_k=int(top_k))
                        else:
                            comparison = hybrid_v1.search(
                                query, corpus_dir=T04_CORPUS, database=T04_DATABASE,
                                dense_index_dir=T04_INDEX, bm25_index_dir=T05_BM25_INDEX, top_k=int(top_k))
                            result = comparison['fused']
                    else:
                        result = search(query, backend=mode, audience=audience, k=int(top_k), strict=True)
                st.session_state['retrieval_inspection'] = {'query': query, 'audience': audience, 'mode': mode,
                                                            'top_k': int(top_k), 'results': result, 'at': store.now(),
                                                            'comparison': comparison,
                                                            'duration_ms': round((perf_counter() - started) * 1000, 1)}
            except Exception as exc:
                st.error(f'Retrieval failed ({type(exc).__name__}): {exc}')
                store.record_event('Retrieval', 'inspection', 'error', detail=type(exc).__name__)
    inspection = st.session_state.get('retrieval_inspection')
    if inspection:
        duration = inspection.get('duration_ms')
        timing = f'{duration} ms' if duration is not None else 'duration not recorded'
        st.caption(f"Snapshot: {inspection['query']} · {inspection['audience']} · {inspection['mode']} · "
                   f"top-{inspection['top_k']} · {timing} · {inspection['at']}")
        if inspection['mode'] in SNAPSHOT_MODES:
            st.caption('Original query: ' + inspection['query'])
            st.caption('Resolved query: not applied. Squared L2, BM25, and RRF scores are not calibrated confidence.')
        comparison = inspection.get('comparison')
        if comparison:
            st.caption(f"Corpus {comparison['corpus_version']} · hash {comparison['corpus_hash']} · "
                       f"up to {comparison['candidate_limit']} candidates per branch · RRF constant {comparison['rrf_constant']}")
            with st.expander('Dense and BM25 candidate comparison'):
                for branch, rank_field in (('dense', 'dense_rank'), ('bm25', 'bm25_rank')):
                    st.caption(branch.upper())
                    st.dataframe([{'rank': item[rank_field], 'chunk_id': item['chunk_id'], 'title': item['title']}
                                  for item in comparison[branch]], hide_index=True)
        if not inspection['results']:
            st.info('No published passages matched this audience and query.')
        for rank, result in enumerate(inspection['results'], 1):
            measure = (f"squared L2 distance {result['distance']:.6f}" if inspection['mode'] == SNAPSHOT_MODE
                       else f"score {result.get('score')}")
            with st.expander(f"{rank}. {result.get('title', result['source'])} · {measure}", expanded=rank == 1):
                st.caption(f"{result['source']} · {result['visibility']} · {result['retrieval']} · "
                           f"chunk {result['chunk_index'] + 1}/{result['chunk_count']} · link {result.get('citation_url', '')}")
                if inspection['mode'] == SNAPSHOT_MODE:
                    st.caption(f"Corpus {result['corpus_version']} · chunk ID {result['chunk_id']} · "
                               f"dense rank {result['dense_rank']} · squared L2 distance {result['distance']:.6f}")
                elif inspection['mode'] in {BM25_SNAPSHOT_MODE, HYBRID_SNAPSHOT_MODE}:
                    st.caption(f"Corpus {result['corpus_version']} · chunk ID {result['chunk_id']} · "
                               f"dense rank {result.get('dense_rank')} · BM25 rank {result.get('bm25_rank')} · "
                               f"fused rank {result.get('fused_rank')}")
                if result.get('origin_url'):
                    st.link_button('Original source', result['origin_url'])
                st.text(result['text'])


def console_panel(employee_id):
    from support import enhanced_tracing_ui
    st.subheader('Component console')
    enhanced_tracing_ui.render(key='developer_console')
    st.caption('Run bounded component checks and inspect recent activity. No test trace is sent to a cloud service.')
    chat = model_settings.chat()
    allow_checks = chat['provider'] != 'openai' or st.checkbox(
        'Allow a chat API request during component checks',
        help='The existing API health probe sends a short ping generation and may incur a charge. Not an evaluation run.')
    if st.button('Run component checks', type='primary', disabled=not allow_checks):
        with st.spinner('Checking the database, local model, MCP, retrieval, and tracing configuration…'):
            st.session_state['component_snapshot'] = check_components(employee_id)
    snapshot = st.session_state.get('component_snapshot')
    if snapshot:
        st.caption('Last checked: ' + snapshot[0]['checked_at'])
        st.dataframe(snapshot, hide_index=True, width='stretch', height=36*(len(snapshot)+1)+8,
                     column_config={'detail': st.column_config.TextColumn('Detail', width='large')})
        with st.expander('Full probe details'):
            st.json(snapshot)
        healthy = sum(r['status'] == 'healthy' for r in snapshot)
        errors = sum(r['status'] in ('attention', 'error') for r in snapshot)
        a, b, c = st.columns(3)
        a.metric('Healthy', healthy)
        b.metric('Needs attention', errors)
        c.metric('Disabled / configured', len(snapshot)-healthy-errors)
    else:
        st.info('No health snapshot yet. Run component checks to probe current state.')
    settings = rag.get_settings()
    with st.expander('Runtime configuration (no credentials)', expanded=False):
        try:
            st.markdown('**Enhanced runtime settings**')
            st.json(enhanced_settings.get())
            enhanced_bundle_summary()
        except (ValueError, OSError) as exc:
            st.error('Enhanced configuration unavailable: ' + str(exc))
        validated = st.session_state.get('validated_chat_enabled', False)
        st.json({'chat_provider': model_settings.chat()['provider'],
                 'chat_model': model_settings.chat()['model'],
                 'chat_workflow': 'validated knowledge base' if validated else 'legacy agent',
                 'validated_retriever': st.session_state.get('validated_chat_retriever') if validated else None,
                 'legacy_retrieval_mode': settings['retrieval_mode'], 'legacy_top_n': settings['top_k'],
                 'chunk_size': settings['chunk_size'], 'chunk_overlap': settings['chunk_overlap'],
                 'embedding_provider': settings['embedding_provider'],
                 'embedding_model': settings['embedding_model'],
                 'observability_provider': os.getenv('OBSERVABILITY_PROVIDER', 'none'),
                 'tracing_backend': 'LangSmith',
                 'image_input': 'disabled' if validated else 'PNG, JPEG, WebP up to 5 MB',
                 'answer_delivery': 'validated before display' if validated else 'streamed',
                 'mcp_transport': 'stdio', 'timestamps': 'UTC'})
    st.divider()
    st.markdown('**Recent component activity**')
    st.caption('Shared across the web app and MCP subprocess. Last 1,000 events retained; payloads, prompts, images, and credentials are not recorded.')
    if st.button('Refresh activity'):
        pass  # Streamlit reruns this function and reads current records.
    events = store.recent_events(150)
    components = ['All'] + sorted({r['component'] for r in events})
    selected = st.selectbox('Component filter', components)
    errors_only = st.checkbox('Errors only')
    filtered = [r for r in events if (selected == 'All' or r['component'] == selected) and (not errors_only or r['state'] == 'error')]
    if filtered:
        st.dataframe(filtered, hide_index=True, width='stretch', height=240)
        lines = [f"{r['created_at']} [{r['state'].upper()}] {r['component']}.{r['operation']} {r['duration_ms'] if r['duration_ms'] is not None else '-'} ms | {r['detail']}" for r in filtered[:40]]
        st.caption('Newest first · scroll inside the log for older entries')
        with st.container(height=320, key='activity_log'):
            st.code('\n'.join(lines), language='text', wrap_lines=True)
    else:
        st.info('No matching activity yet. Use the assistant, publish content, or run a check.')


def models_panel():
    st.subheader('Models')
    environment_controlled = model_settings.config_source() == 'environment'
    if environment_controlled:
        st.info('Model settings are controlled by the environment. Edit .env and restart the app to change them.')
    else:
        st.caption('Choose the chat model and the embedding model. Keys saved here are stored locally in SQLite and masked below.')
    values = model_settings.get()
    chat = model_settings.chat(values)
    embedding = model_settings.embedding(values)
    chat_key, embedding_key = st.columns(2)
    chat_key.metric('Chat model', chat['model'])
    embedding_key.metric('Embedding model', embedding['model'])
    st.caption('Chat operator: ' + chat['provider_label'] + ' · Adapter: ' + chat['provider'])
    key_source = 'Configured' if environment_controlled else 'Stored'
    st.caption(f"{key_source} API keys — chat: {'set' if chat['api_key'] else 'not set'} · embeddings: {'set' if embedding['api_key'] else 'not set'}")

    st.markdown('**Assistant chat model**')
    with st.form('chat_model_form'):
        chat_provider = st.selectbox('Chat provider', list(model_settings.PROVIDERS),
                                     index=list(model_settings.PROVIDERS).index(chat['provider']),
                                     format_func=model_settings.PROVIDER_LABELS.get, disabled=environment_controlled)
        chat_model = st.text_input('Chat model', value=chat['model'],
                                   help='Ollama example: gemma4:latest. API example: deepseek-flash.', disabled=environment_controlled)
        chat_label = st.text_input('Provider display name', value=values.get('chat_provider_label', ''),
                                   max_chars=100, help='Actual operator/vendor name. Blank uses the API host or local provider; never inferred from the model name.',
                                   disabled=environment_controlled)
        chat_base = st.text_input('Chat endpoint', value=chat['base_url'],
                                  help='Ollama or an OpenAI-compatible API endpoint.', disabled=environment_controlled)
        chat_secret = st.text_input('Chat API key', type='password', value='',
                                    help='Leave blank to keep the stored key. Never logged.', disabled=environment_controlled)
        chat_clear = st.checkbox('Clear the stored chat API key', disabled=environment_controlled)
        if st.form_submit_button('Save chat model', type='primary', disabled=environment_controlled):
            try:
                if chat_clear and chat_secret.strip():
                    raise ValueError('Choose either a replacement chat API key or clearing the stored key, not both.')
                api_key = '' if chat_clear else (chat_secret.strip() or None)
                model_settings.save_chat(chat_provider, chat_model, chat_base, api_key,
                                         provider_display_name=chat_label)
                st.session_state.pop('chat_health', None)
                st.session_state.pop('component_snapshot', None)
                notice('Chat model saved. The next assistant turn uses it.')
            except ValueError as exc:
                st.error(str(exc))
    allow_chat_probe = chat['provider'] != 'openai' or st.checkbox(
        'Allow a chat API health-test request',
        help='Sends a short ping generation to the configured provider and may incur a charge. Not an evaluation run.')
    if st.button('Test chat model health', key='test_chat_model', disabled=not allow_chat_probe):
        with st.spinner('Contacting the chat endpoint…'):
            st.session_state['chat_health'] = model_settings.probe('chat')
    chat_health = st.session_state.get('chat_health')
    if chat_health and (chat_health['provider'] != chat['provider'] or chat_health['model'] != chat['model']
                        or chat_health['endpoint'] != chat['base_url'].rstrip('/')):
        st.session_state.pop('chat_health', None)
        chat_health = None
    if chat_health:
        (st.success if chat_health['ok'] else st.error)(chat_health['detail'])
        st.caption(f"{chat_health['provider']} · {chat_health['endpoint']} · {chat_health['latency_ms']} ms")
        if chat_health['models']:
            st.caption('Models reported: ' + ', '.join(chat_health['models']))

    st.divider()
    st.markdown('**Embedding model for RAG**')
    st.info('These editable embedding settings configure POC retrieval. Enhanced uses the embedding identity '
            'and local runtime pinned in its active bundle; they are not changed by this form.')
    with st.form('embedding_model_form'):
        embed_provider = st.selectbox('Embedding provider', list(model_settings.PROVIDERS),
                                      index=list(model_settings.PROVIDERS).index(embedding['provider']),
                                      format_func=model_settings.PROVIDER_LABELS.get, disabled=environment_controlled)
        embed_model = st.text_input('Embedding model', value=embedding['model'],
                                    help='Ollama example: qwen3-embedding:0.6b.', disabled=environment_controlled)
        embed_base = st.text_input('Embedding endpoint', value=embedding['base_url'],
                                   help='Ollama or an OpenAI-compatible API endpoint.', disabled=environment_controlled)
        embed_secret = st.text_input('Embedding API key', type='password', value='',
                                     help='Leave blank to keep the stored key. Never logged.', disabled=environment_controlled)
        embed_clear = st.checkbox('Clear the stored embedding API key', disabled=environment_controlled)
        if st.form_submit_button('Save embedding model', type='primary', disabled=environment_controlled):
            try:
                if embed_clear and embed_secret.strip():
                    raise ValueError('Choose either a replacement embedding API key or clearing the stored key, not both.')
                api_key = '' if embed_clear else (embed_secret.strip() or None)
                model_settings.save_embedding(embed_provider, embed_model, embed_base, api_key)
                st.session_state.pop('embedding_health', None)
                st.session_state.pop('component_snapshot', None)
                st.session_state.pop('retrieval_inspection', None)
                notice('Embedding model saved. Rebuild the vector index to embed with the new model.')
            except ValueError as exc:
                st.error(str(exc))
    allow_embedding_probe = embedding['provider'] != 'openai' or st.checkbox(
        'Allow an embedding API health-test request',
        help='Sends a short embedding request to the configured provider and may incur a charge.')
    if st.button('Test embedding model health', key='test_embedding_model', disabled=not allow_embedding_probe):
        with st.spinner('Contacting the embedding endpoint…'):
            st.session_state['embedding_health'] = model_settings.probe('embedding')
    embed_health = st.session_state.get('embedding_health')
    if embed_health and (embed_health['provider'] != embedding['provider'] or embed_health['model'] != embedding['model']
                         or embed_health['endpoint'] != embedding['base_url'].rstrip('/')):
        st.session_state.pop('embedding_health', None)
        embed_health = None
    if embed_health:
        (st.success if embed_health['ok'] else st.error)(embed_health['detail'])
        st.caption(f"{embed_health['provider']} · {embed_health['endpoint']} · {embed_health['latency_ms']} ms")
        if embed_health['models']:
            st.caption('Models reported: ' + ', '.join(embed_health['models']))
    st.info('For POC, switching embeddings selects a fresh vector collection. Enhanced bundle embeddings remain unchanged.')


def presentation_panel():
    from support import validated_chat

    st.subheader('Presentation and chat')
    st.caption('Session-only overrides. SMARTIT_UI_MODE sets the startup default; neither mode changes model approval or corpus safeguards.')
    st.caption('Demo hides employee diagnostics; it does not restrict access to this portal.')
    with st.form('presentation_form'):
        current = st.session_state['presentation_mode']
        presentation = st.selectbox('Presentation mode', ['development', 'demo'],
                                    index=['development', 'demo'].index(current))
        chat_mode = st.selectbox('Chat mode', ['POC', 'Enhanced'],
                                 index=1 if st.session_state.get('validated_chat_enabled', False) else 0,
                                 help='POC: original support agent. Enhanced: source-grounded answers checked before display.')
        enabled = chat_mode == 'Enhanced'
        retriever = st.selectbox('Enhanced retriever', list(validated_chat.RETRIEVERS),
                                index=(list(validated_chat.RETRIEVERS).index(st.session_state['validated_chat_retriever'])
                                       if st.session_state.get('validated_chat_retriever') in validated_chat.RETRIEVERS
                                       else list(validated_chat.RETRIEVERS).index(enhanced_settings.get()['retriever'])),
                                format_func=validated_chat.RETRIEVERS.get)
        if st.form_submit_button('Apply presentation settings', type='primary'):
            if enabled and (not validated_chat.available() or retriever not in validated_chat.RETRIEVERS):
                st.error('Enhanced mode requires the isolated corpus database and a valid retriever. POC remains available.')
            else:
                st.session_state.update(presentation_mode=presentation,
                                        validated_chat_enabled=enabled,
                                        validated_chat_retriever=retriever)
                st.rerun()
    if not validated_chat.available():
        st.info('Enhanced mode requires the isolated corpus database. POC remains available.')


def versions_panel():
    from support import validated_chat, versioned_kb as kb
    from support import answer_contract
    from support import enhanced_tracing, enhanced_tracing_ui

    st.subheader('Knowledge versions')
    try:
        enhanced_bundle_summary()
    except (ValueError, OSError) as exc:
        st.error('Active Enhanced bundle unavailable: ' + str(exc))
    enhanced_tracing_ui.render(key='knowledge_versions')
    st.caption('Complete local rebuilds only. Activation affects opt-in validated chat and this inspector, not legacy retrieval. '
               'The embedding runtime is local; no answer generation occurs here. Older bundles remain available for rollback.')
    if not validated_chat.available():
        st.error('Version management requires the isolated corpus application database.')
        return
    try:
        build_defaults = enhanced_settings.chunking()
        with st.form('versioned_rechunk'):
            st.markdown('**Rechunk a retained bundle into a new version**')
            source_version = st.text_input('Source bundle version', value='v3')
            new_version = st.text_input('New bundle version', placeholder='Use an unused version, e.g. v4')
            size = st.number_input('New chunk size (characters)', 200, 4000, build_defaults['chunk_size'])
            overlap = st.number_input('New chunk overlap (characters)', 0, 600, build_defaults['chunk_overlap'])
            smoke = st.text_input('Rechunk smoke query')
            anchor = st.text_input('Expected new top-three chunk ID')
            st.caption('Copies retained article bytes and rebuilds both indexes with local embeddings. '
                       'No answer generation. Chunk IDs may change; supply a valid targeted smoke check.')
            rebuild = st.form_submit_button('Rechunk and build new bundle')
        if rebuild:
            with st.spinner('Rechunking and validating new indexes; active bundle unchanged…'):
                with enhanced_tracing.operation('enhanced_rechunk_knowledge', {
                    'source_version': source_version, 'version': new_version,
                    'chunk_size': size, 'chunk_overlap': overlap,
                    'smoke_query': smoke, 'expected_chunk': anchor}) as current:
                    result = kb.rechunk(source_version, new_version, chunk_size=int(size),
                                        chunk_overlap=int(overlap), smoke_query=smoke, expected_chunk=anchor)
                    current.output({'version': result.version, 'activated': False})
            st.success('New bundle built: ' + result.version + '. Activate it separately.')
    except Exception as exc:
        st.error(f'Rechunk build failed; active bundle unchanged ({type(exc).__name__}): {exc}')
        store.record_event('Knowledge', 'rechunk', 'error', detail=type(exc).__name__)
    try:
        active = kb.resolve_active(required=False)
        st.caption('Active version: ' + (active.version if active else 'original pinned v1 (no pointer yet)'))
    except Exception as exc:
        st.error(f'Active bundle cannot be read ({type(exc).__name__}): {exc}')
        store.record_event('Knowledge', 'active_bundle', 'error', detail=type(exc).__name__)
    with st.form('versioned_build'):
        version = st.text_input('Corpus version to build', value='v2')
        query = st.text_input('Targeted retrieval query', value=kb.SMOKE_QUERY)
        expected = st.text_input('Expected top-three chunk ID', value=kb.SMOKE_CHUNK)
        submitted = st.form_submit_button('Build complete bundle')
    if submitted:
        try:
            kb._version(version)
            source_database = T04_DATABASE if version == 'v1' else store.ROOT / 'data' / f't08-corpus-{version}.sqlite3'
            with st.spinner('Building and checking both indexes; active version is unchanged…'):
                with enhanced_tracing.operation('enhanced_build_knowledge', {
                    'version': version, 'smoke_query': query, 'expected_chunk': expected}) as current:
                    built = kb.build(store.ROOT / 'corpus' / version, source_database,
                                     smoke_query=query, expected_chunk=expected)
                    current.output({'version': built.version, 'activated': False})
            st.success('Complete bundle built: ' + built.version + '. Activate it separately below.')
            store.record_event('Knowledge', 'build_bundle', detail=built.version)
        except Exception as exc:
            st.error(f'Build failed; active pointer unchanged ({type(exc).__name__}): {exc}')
            store.record_event('Knowledge', 'build_bundle', 'error', detail=type(exc).__name__)
    with st.form('versioned_activation'):
        version = st.text_input('Complete version to activate or roll back to', value='v1')
        submitted = st.form_submit_button('Activate complete bundle')
    if submitted:
        try:
            with st.spinner('Verifying the complete bundle before atomic activation…'):
                with enhanced_tracing.operation('enhanced_activate_knowledge', {'version': version}) as current:
                    activated = kb.activate(version)
                    current.output({'active_version': activated.version})
            st.session_state.pop('versioned_inspection', None)
            store.record_event('Knowledge', 'activate_bundle', detail=activated.version)
            notice('Activated knowledge bundle ' + activated.version + '. New validated turns use it.')
        except Exception as exc:
            st.error(f'Activation failed; previous pointer retained ({type(exc).__name__}): {exc}')
            store.record_event('Knowledge', 'activate_bundle', 'error', detail=type(exc).__name__)
    with st.form('versioned_inspector'):
        query = st.text_input('Active-bundle query', value=kb.SMOKE_QUERY)
        retriever = st.selectbox('Active-bundle retriever', ['dense', 'hybrid', 'bm25'])
        submitted = st.form_submit_button('Inspect active bundle')
    if submitted:
        try:
            pinned = kb.resolve_active()
            if pinned is None:
                raise ValueError('Activate a complete version before inspection.')
            with enhanced_tracing.operation('enhanced_inspect_knowledge', {
                'query': query, 'retriever': retriever, 'version': pinned.version}) as current:
                snapshot, rows = kb.search(pinned, query, retriever, top_k=enhanced_settings.get()['top_k'])
                current.output({'corpus_hash': snapshot['corpus_hash'], 'rows': rows})
            st.session_state['versioned_inspection'] = {
                'version': pinned.version, 'corpus_hash': snapshot['corpus_hash'],
                'query': query, 'retriever': retriever, 'rows': rows}
        except Exception as exc:
            st.session_state.pop('versioned_inspection', None)
            st.error(f'Versioned inspection failed ({type(exc).__name__}): {exc}')
            store.record_event('Knowledge', 'bundle_inspection', 'error', detail=type(exc).__name__)
    inspection = st.session_state.get('versioned_inspection')
    if inspection:
        st.caption(f"Recorded inspection · version {inspection['version']} · {inspection['retriever']} · "
                   f"{inspection['query']} · hash {inspection['corpus_hash']}")
        for item in inspection['rows']:
            with st.expander(item['chunk_id'] + ' · ' + item['title']):
                st.text(item['text'])


def render(employee_id):
    st.markdown('<div class="eyebrow">DEVELOPER WORKSPACE</div>', unsafe_allow_html=True)
    st.title('Developer portal')
    st.caption('Configuration, knowledge operations, and runtime diagnostics.')
    with st.expander('Access and operating scope'):
        st.warning('No administrator authentication is enforced. Keep this portal behind an access gate.')
        st.write('Visibility labels scope retrieval, not user permissions. '
                 'Service controls publish local records; they do not monitor infrastructure. '
                 'Health checks and index operations run only when requested. '
                 'API model health checks send a small billable test request after opt-in; '
                 'they do not evaluate answer quality.')
    chat = model_settings.chat()
    with st.container(key='developer_overview'):
        overview = st.columns(3)
        overview[0].metric('Chat model', chat['model'], border=True)
        overview[1].metric('Chat mode', 'Enhanced' if st.session_state.get('validated_chat_enabled') else 'POC', border=True)
        overview[2].metric('Presentation', st.session_state.get('presentation_mode', 'demo').title(), border=True)
    if 'developer_notice' in st.session_state:
        st.success(st.session_state.pop('developer_notice'))
    # Render only the chosen workspace: expensive probes and uploads stay isolated.
    workspace = st.segmented_control('Workspace', ['Presentation', 'Knowledge versions', 'Services', 'Announcements', 'Knowledge', 'Models', 'RAG settings', 'RAG inspection', 'Console'], default='Console', key='developer_workspace')
    with st.container(border=True, key='developer_panel'):
        if workspace == 'Services':
            services_panel()
        elif workspace == 'Announcements':
            announcements_panel()
        elif workspace == 'Knowledge':
            st.info('This editor updates portal articles and legacy POC retrieval. Enhanced answers use '
                    'the active immutable bundle; use Knowledge versions to change that corpus.')
            knowledge_panel()
        elif workspace == 'Models':
            models_panel()
        elif workspace == 'RAG settings':
            settings_panel()
        elif workspace == 'RAG inspection':
            retrieval_panel()
        elif workspace == 'Presentation':
            presentation_panel()
        elif workspace == 'Knowledge versions':
            versions_panel()
        elif workspace == 'Console':
            console_panel(employee_id)
