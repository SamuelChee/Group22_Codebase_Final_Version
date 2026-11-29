"""Run: python -m streamlit run app.py"""
from html import escape
import os

from dotenv import load_dotenv
import streamlit as st

from support import store, content, citations, vision, model_settings, validated_chat, versioned_kb, evidence_ui
from support import status as status_data, enhanced_settings
from support.assistant import stream_respond
from support.ticket_ui import render_ticket_form
from support import revised_ticket_ui
from support.icons import svg
from support.identity import get_profile, employee_name
from support.signin import login_page, account_menu

load_dotenv(store.ROOT / '.env')
store.initialize()
st.set_page_config(page_title='Contoso Ltd | IT Support', page_icon=svg('headset'), layout='wide', initial_sidebar_state='collapsed')
st.markdown('<style>' + (store.ROOT / 'assets' / 'portal.css').read_text(encoding='utf-8') + '</style>', unsafe_allow_html=True)
mode = 'LLM agent'
presentation_mode = st.session_state.get('presentation_mode', os.getenv('SMARTIT_UI_MODE', 'demo'))
if presentation_mode not in ('development', 'demo'):
    st.error('SMARTIT_UI_MODE must be development or demo. Correct the configuration and restart.')
    st.stop()
st.session_state['presentation_mode'] = presentation_mode
st.session_state.setdefault('validated_chat_enabled', True)
development = presentation_mode == 'development'


def heading(kicker, title, description):
    st.markdown(f'<div class="eyebrow">{escape(kicker)}</div>', unsafe_allow_html=True)
    st.title(title)
    st.caption(description)


def footer():
    st.markdown('<footer class="portal-footer"><span>© Contoso Ltd · IT Services</span></footer>',
                unsafe_allow_html=True)


UNREAD_STYLE = ('<style>.st-key-nav_chat [data-testid="stPageLink"] a::after{content:"";display:inline-block;'
                'width:8px;height:8px;border-radius:50%;background:#e5484d;margin-left:7px;vertical-align:middle;}</style>')


def mark_page(name):
    previous = st.session_state.get('active_page')
    st.session_state['active_page'] = name
    if name == 'chat' and previous not in (None, 'chat'):
        st.session_state['chat_unread'] = False


def show_trace(trace, label='MCP activity'):
    if development and trace:
        with st.expander(f'{label} · {len(trace)} calls'):
            for event in trace:
                st.caption(f"{event['transport']} → {event['tool']}")
                st.json({'arguments': event['arguments'], 'result': event['result']}, expanded=False)


def show_tickets(rows):
    if not rows:
        st.info('No tickets yet.')
        return
    st.dataframe([{k: r[k] for k in ['id', 'service_id', 'title', 'status', 'incident_id', 'updated_at']} for r in rows],
                 use_container_width=True, hide_index=True)


def render_references(sources, answer=''):
    """Attach clickable document references to an answer that used retrieved evidence."""
    refs = citations.references(sources, answer)
    if not refs:
        return
    st.markdown('**References**')
    for index, ref in enumerate(refs, 1):
        st.page_link(knowledge_page_link, label=f"{index}. {ref['title']}",
                     query_params={'article': ref['source']}, icon=':material/description:')
        if ref['origin_url']:
            st.caption(f"[Original source]({ref['origin_url']})")
        else:
            st.caption('Company knowledge base')


def render_model_info(message):
    with st.expander('Info', expanded=False):
        provider = message.get('provider_label') or model_settings.provider_label(message.get('provider'))
        st.caption('Provider: ' + provider)
        st.caption('Model: ' + (message.get('model') or 'Unavailable'))
        if development:
            st.caption('Recorded for this response; later model settings do not relabel it.')


def render_validated_evidence(message, query=''):
    from support import enhanced_tracing_ui
    status_label = {'answer': 'References checked', 'clarify': 'Needs clarification',
                    'insufficient_evidence': 'Not covered by the knowledge base',
                    'refuse': 'Request declined',
                    'runtime_error': 'Unable to answer'}.get(message['status'], message['status'])
    if development:
        st.caption(status_label + f" · {message['duration_ms'] / 1000:.1f} s")
    elif message['status'] == 'runtime_error':
        st.caption('Unable to answer')
    render_model_info(message)
    if message.get('langsmith_trace'):
        enhanced_tracing_ui.render(message['langsmith_trace'], key='response')
    if message.get('corpus_version'):
        st.caption(('Knowledge version: ' if development else 'Article version: ') + message['corpus_version'])
    if message.get('error_code'):
        error_text = ('Service and ticket checks failed. No support answer was generated. '
                      'Please retry or contact IT support.' if message['error_code'] == 'service_checks_failed'
                      else 'The response could not be completed. Please retry or contact IT support.')
        st.error(error_text +
                 (' See Response details for the technical error.' if development else ''))
    snapshot = message.get('service_snapshot')
    if snapshot and snapshot['checked']:
        with st.expander('Service updates and your requests', expanded=True):
            st.caption('Checked ' + status_data.format_time(snapshot['checked_at']))
            if development:
                st.caption('Published service desk records, not direct infrastructure monitoring.')
            for service in snapshot['services']:
                st.text(service['name'] + ': ' + status_data.STATE_LABELS[service['health']])
                incident = service['incident']
                if incident:
                    st.text(f"{incident['title']} · {incident['stage'].replace('_', ' ').title()}")
                    st.caption('Incident ' + incident['id'])
                    st.text(incident['latest_update'])
                    st.warning('IT is working on this incident. Follow the updates before retrying. '
                               'Avoid repeated reconnects, reinstalling software or changing security settings.')
                else:
                    st.caption('No incidents reported. If you still need help, contact IT.')
            requests = snapshot['tickets'] + snapshot['enhanced_requests']
            if requests:
                for request in requests:
                    st.text(f"{request['id']} · {request['status'].replace('_', ' ').title()} · {request['title']}")
                st.page_link(requests_page, label='Open My requests')
            else:
                st.caption('You have no related requests.')
    cited = [p for p in message.get('sources', []) if p['evidence_id'] in message['evidence_ids']]
    supplied = [p for p in message.get('sources', []) if p['evidence_id'] not in message['evidence_ids']]
    if cited:
        sources_only = message.get('citation_style') == 'sources_only'
        st.caption(('Response-level sources · not claim-level citations' if sources_only
                    else 'Sources · exact excerpts available below') if development else
                   ('Articles used for this answer' if sources_only else 'References'))
        for passage in cited:
            with st.expander(f"[{passage['evidence_id']}] {passage['title']}",
                             expanded=False):
                label = 'Response source' if sources_only else 'Cited passage'
                st.caption(f"{label} · {passage['source']} · Version: {passage['corpus_version']}" if development
                           else 'Version: ' + passage['corpus_version'])
                evidence_ui.render(passage['text'], passage['source'], query)
                st.page_link(knowledge_page_link, label='Open full article',
                             query_params={'article': passage['source'],
                                           **({'version': message['bundle_version']} if message.get('bundle_version') else {})},
                             icon=':material/description:')
    if not development:
        return
    if supplied:
        with st.expander(f"Other supplied passages ({len(supplied)})", expanded=False):
            st.caption('These passages were supplied to the model but were not cited in this response.')
            for passage in supplied:
                st.caption(f"[{passage['evidence_id']}] {passage['title']} · {passage['corpus_version']}")
                st.text(passage['text'])
    with st.expander('Response details', expanded=False):
        st.caption('Reference checks verify syntax, supplied IDs, and version—not factual correctness or claim support.')
        st.caption(f"Adapter: {message['provider']} · Retriever: {message['retriever']} · "
                   f"Status: {message['status']} · Contract: {message['contract_version']} · "
                   f"Citation style: {message.get('citation_style', 'inline')}")
        if message.get('orchestration'):
            st.caption('Orchestration: ' + message['orchestration'])
        if message.get('corpus_version'):
            st.caption(f"Corpus: {message['corpus_version']} · SHA-256: {message['corpus_hash']}")
        for passage in message.get('sources', []):
            st.caption(f"[{passage['evidence_id']}] {passage['source']} · chunk {passage['chunk_id']}")
        if message.get('error_code'):
            st.caption(f"Error: {message['error_code']} · Type: {message.get('error_type') or 'not recorded'}")
            if message.get('raw_output') is not None:
                st.caption('Unvalidated provider output · diagnostic only, not a supported answer.')
                st.code(message['raw_output'], language='text')
        timings = message.get('timings_ms')
        if timings:
            for key, label in (('service_checks', 'Service / ticket checks'), ('retrieval', 'Retrieval'), ('generation', 'Generation'),
                               ('validation', 'Validation'), ('overhead', 'Setup / cleanup')):
                value = timings.get(key)
                st.caption(f"{label}: {value:.1f} ms" if value is not None else f'{label}: not reached')
        else:
            st.caption('Phase timings were not recorded for this earlier response.')
        st.caption(f"Total turn: {message['duration_ms']:.1f} ms")


def employee_page():
    mark_page('chat')
    validated = st.session_state.get('validated_chat_enabled', True)
    retriever = (st.session_state.get('validated_chat_retriever') or enhanced_settings.get()['retriever']) if validated else None
    heading('EMPLOYEE WORKSPACE', 'Get support',
            f"Hi {profile['display_name']}, how can I help you today? "
            "I'll provide answers with sources. Please don't share passwords.")
    chat_model = model_settings.chat()
    if validated:
        from support import enhanced_tracing_ui
        enhanced_tracing_ui.render(key='employee_support')
        if development:
            st.caption('Knowledge-base guidance · text only · published service and ticket checks')
        with st.expander('How answers work'):
            st.write('Include the service, error message and anything you have tried in each question. '
                     'The assistant uses company articles and checks service updates and your related requests. '
                     'Your question and relevant article excerpts are shared with the selected AI provider, '
                     'but private ticket details are not included in its answer prompt. '
                     'You can review and edit a ticket draft before choosing to submit it.')
        if not validated_chat.available() or retriever not in validated_chat.RETRIEVERS:
            st.error('Chat is temporarily unavailable. Please contact IT support.')
            return
    key = f"{employee_id}:contoso:{chat_model['provider']}:{chat_model['model']}"
    if validated:
        key += ':validated:' + str(retriever)
    if 'conversations' not in st.session_state:
        st.session_state.conversations = {}
    state = st.session_state.conversations.setdefault(key, {'messages': [], 'service': None})
    previous_draft = state.pop('draft', None)
    if previous_draft:
        state['messages'].append({'role': 'assistant', 'content': 'Complete your support request details below.', 'ticket_form': previous_draft})
    left, right = st.columns([2.15, 1], gap='large')
    with right:
        st.subheader('Your workspace')
        st.write(profile['display_name'])
        st.caption(profile['job_title'] + ' · ' + profile['department'])
        with st.container(key='common_requests'):
            st.markdown('**Common requests**')
            st.caption('Choose a starting point, then send your question.')
            common = ('My VPN cannot connect.', 'My email is not sending.',
                      'How do I troubleshoot printing?' if validated else 'Is printing working now?')
            for index, request_text in enumerate(common, 1):
                if st.button(request_text, key=f'common_request_{index}', use_container_width=True):
                    st.session_state['chat_draft'] = request_text
                    st.rerun()
        if st.button('Clear this conversation', use_container_width=True):
            state.update(messages=[], service=None)
            st.rerun()
        st.divider()
        st.markdown('**My tickets**')
        st.caption('View your tickets and saved drafts in My requests.')
        for ticket in store.find_existing_ticket(employee_id):
            with st.expander(f"{ticket['id']} · {ticket['status']}"):
                st.write(ticket['title'])
                st.write(ticket['description'])
                if ticket['incident_id']:
                    st.caption('Related incident: ' + ticket['incident_id'])
    with left:
        question = ''
        for message_index, message in enumerate(state['messages']):
            if message['role'] == 'user':
                question = message['content']
            with st.chat_message(message['role'], avatar=svg('headset' if message['role'] == 'assistant' else 'user-round')):
                for image in message.get('images', []):
                    st.image(image.get('data') or image.get('data_url'), width=260, caption=image.get('name', 'Attached image'))
                st.markdown(message['content'])
                if message.get('ticket_form'):
                    render_ticket_form(message, employee_id, state)
                show_trace(message.get('trace', []))
                if message.get('contract_version'):
                    render_validated_evidence(message, question)
                    revised_ticket_ui.draft_action(
                        message, employee_id, question, key=key + ':' + str(message_index),
                        requests_page=requests_page)
                elif message.get('model'):
                    render_model_info(message)
                if not message.get('contract_version') and message.get('sources'):
                    render_references(message['sources'], message['content'])
                    with st.expander('Retrieved company evidence'):
                        for source in message['sources']:
                            position = source.get('chunk_index', 0) + 1
                            total = source.get('chunk_count', 1)
                            st.caption((source.get('title') or source['source']) +
                                       (' · ' + source.get('retrieval', 'retrieval') + f' · chunk {position}/{total}'
                                        if development else ''))
                            evidence_ui.render(source['text'], source['source'], question)
        if validated:
            revised_ticket_ui.render_drafts(employee_id)
        status_slot = st.empty()
        answer_slot = st.empty()
        entry = st.chat_input('Ask an IT support question…' if validated
                              else 'Describe your IT issue, or attach a screenshot…', max_chars=4000,
                              accept_file=False if validated else 'multiple',
                              file_type=list(vision.IMAGE_TYPES), max_upload_size=5,
                              disabled=validated and retriever is None,
                              key='chat_draft')
        pending = st.session_state.pop('pending_turn', None)
        if pending:
            with status_slot.container():
                st.caption('Thinking')
            attachments = []
            if state['messages'] and state['messages'][-1].get('role') == 'user':
                attachments = state['messages'][-1].get('images') or []
            holder = {}
            def update_phase(phase: str) -> None:
                labels = {'Checking service and tickets': 'Checking service updates',
                          'Retrieving': 'Finding relevant articles', 'Generating': 'Preparing your answer',
                          'Checking references': 'Checking the answer'}
                status_slot.caption((phase if development else labels.get(phase, phase)) + '...')
            try:
                with answer_slot.container():
                    if pending.get('validated_retriever'):
                        st.write_stream(validated_chat.stream_reply(
                            pending['prompt'], pending['validated_retriever'], holder,
                            on_phase=update_phase,
                            employee_id=pending['employee_id']))
                    else:
                        st.write_stream(stream_respond(pending['employee_id'], pending['prompt'], mode,
                                                       pending['history'], pending.get('service'),
                                                       images=vision.model_images(attachments), holder=holder))
                result = holder.get('result')
                if not result:
                    raise RuntimeError('The assistant returned no result.')
                message = {'role': 'assistant', 'content': result['answer'], 'trace': result['trace'], 'sources': result['sources']}
                for field in ('provider', 'provider_label', 'model'):
                    if field in result:
                        message[field] = result[field]
                if result.get('contract_version'):
                    message.update({k: result[k] for k in (
                        'contract_version', 'status', 'evidence_ids', 'raw_output', 'error_code', 'error_type',
                        'provider', 'model', 'retriever', 'corpus_version', 'corpus_hash', 'duration_ms')})
                    if 'timings_ms' in result:
                        message['timings_ms'] = result['timings_ms']
                    if 'provider_label' in result:
                        message['provider_label'] = result['provider_label']
                    if 'bundle_version' in result:
                        message['bundle_version'] = result['bundle_version']
                    if 'citation_style' in result:
                        message['citation_style'] = result['citation_style']
                    if 'orchestration' in result:
                        message['orchestration'] = result['orchestration']
                    if 'service_snapshot' in result:
                        message['service_snapshot'] = result['service_snapshot']
                if result['draft']:
                    for earlier in state['messages']:
                        if earlier.get('ticket_form') and earlier.get('form_status', 'pending') == 'pending':
                            earlier['form_status'] = 'superseded'
                    message['ticket_form'] = result['draft']
                state['messages'].append(message)
                state['service'] = result['service'] or state['service']
                st.session_state['chat_unread'] = True
            except Exception as exc:
                import logging
                logging.getLogger(__name__).exception('Assistant turn failed')
                state['messages'].append({'role': 'assistant', 'content':
                    f'Unable to complete the check ({type(exc).__name__}). No ticket submission was attempted. Check the local terminal and configuration, then retry.'
                    if development else 'Unable to complete your request. Please retry or contact IT support.'})
            st.rerun()

        if entry is None:
            entry = st.session_state.pop('pending_question', None)
        if isinstance(entry, str):
            prompt, attachments, errors = entry.strip(), [], []
        elif entry is not None:
            prompt = (getattr(entry, 'text', '') or '').strip()
            attachments, errors = vision.image_payload(getattr(entry, 'files', None))
        else:
            prompt, attachments, errors = '', [], []
        if errors:
            state['messages'].append({'role': 'assistant', 'content': 'I could not attach that file.\n\n' + '\n'.join('- ' + problem for problem in errors)})
            st.rerun()
        if prompt or attachments:
            if validated and (retriever is None or attachments):
                st.warning('Please send a text question. If chat is unavailable, contact IT support.')
                return
            prompt = prompt or 'Please review the attached screenshot and tell me what you notice.'
            history = [{'role': m['role'], 'content': m['content'] + ('\n[An editable support request form is open for ' + m['ticket_form']['service_id'] + '; it has not been submitted.]' if m.get('ticket_form') and m.get('form_status', 'pending') == 'pending' else '')} for m in state['messages']]
            state['messages'].append({'role': 'user', 'content': prompt, 'images': attachments})
            st.session_state['chat_unread'] = False
            st.session_state['pending_turn'] = {'employee_id': employee_id, 'prompt': prompt,
                                                'history': history, 'service': state['service'],
                                                'validated_retriever': retriever if validated else None}
            st.rerun()


def dashboard_page():
    mark_page('dashboard')
    heading('SUPPORT OPERATIONS', 'Support dashboard', 'Manage employee requests and publish updates for Contoso Ltd services.')
    if 'published_notice' in st.session_state:
        st.success(f"Published {st.session_state.pop('published_notice')}.")
    rows = store.list_tickets()
    a, b, c = st.columns(3)
    a.metric('Open requests', sum(t['status'] == 'open' for t in rows))
    b.metric('In progress', sum(t['status'] == 'in_progress' for t in rows))
    c.metric('Active incidents', sum(i['stage'] != 'resolved' for i in store.incident_history()))
    tickets_tab, incidents_tab = st.tabs(['Ticket queue', 'Service controls'])
    with tickets_tab:
        show_tickets(rows)
        if rows:
            with st.form('ticket_update'):
                tid = st.selectbox('Ticket to update', [t['id'] for t in rows])
                status = st.selectbox('New ticket status', store.TICKET_STATES)
                if st.form_submit_button('Update ticket'):
                    store.update_ticket(tid, status)
                    st.success('Ticket updated.')
                    st.rerun()
            with st.expander('Ticket details'):
                for ticket in rows:
                    st.markdown('**' + ticket['id'] + ' · ' + employee_name(ticket['employee_id']) + '**')
                    st.write(ticket['description'])
    with incidents_tab:
        sid = st.selectbox('Service', list(store.SERVICES), format_func=store.SERVICES.get, key='admin_service')
        current = store.get_service_status(sid)
        st.caption(f"Current health: {current['health']} · Updated: {current['updated_at']}")
        with st.form('incident_form_' + sid):
            health = st.selectbox('Service health', store.HEALTH, index=store.HEALTH.index(current['health']))
            stage = st.selectbox('Incident stage', store.STAGES, index=store.STAGES.index(current['incident']['stage'] if current['incident'] else 'investigating'))
            title = st.text_input('Incident title', value=current['incident']['title'] if current['incident'] else f'{store.SERVICES[sid]} disruption', max_chars=150)
            update = st.text_area('Published update', placeholder='Describe the impact and the latest verified update.', max_chars=3000)
            st.caption('To start an incident: choose degraded or major_outage. To recover: choose operational + resolved.')
            if st.form_submit_button('Publish service update', type='primary'):
                try:
                    iid = store.publish_status(sid, health, stage, title, update)
                    st.session_state['published_notice'] = iid
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))


def _status_banner(overall):
    affected = overall['affected']
    names = ', '.join(escape(service['name']) for service in affected)
    plural = 'are' if len(affected) != 1 else 'is'
    if overall['level'] == 'operational':
        css, glyph, title = 'ok', '✓', 'No service issues reported'
        body = "We're not aware of any issues affecting our systems."
    elif overall['level'] == 'degraded':
        css, glyph, title = 'warn', '!', 'Some services are experiencing issues'
        body = f"{names} {plural} currently degraded."
    else:
        css, glyph, title = 'bad', '×', "We're experiencing a service outage"
        body = f"{names} {plural} currently unavailable."
    if overall['latest']:
        body += ' ' + escape(overall['latest'])
    return (f'<div class="status-banner {css}"><div class="status-banner-head">'
            f'<span class="status-badge">{glyph}</span><strong>{title}</strong></div>'
            f'<p>{body}</p></div>')


def _status_rows(history):
    rows = []
    for record in history.values():
        bars = ''.join(
            f'<span class="status-bar {day["state"]}" title="{day["date"]:%d %b %Y} · '
            f'{status_data.STATE_LABELS[day["state"]]}"></span>'
            for day in record['days'])
        incidents = record['incidents']
        meta = (f"{incidents} incident{'s' if incidents != 1 else ''} in 90 days"
                if incidents else 'No incidents in 90 days')
        health = record['health']
        icon = {'operational': '✓', 'degraded': '!', 'major_outage': '×'}[health]
        rows.append(
            '<div class="status-row">'
            f'<div class="status-row-head"><span class="status-icon {health}">{icon}</span>'
            f'<span class="status-row-name">{escape(record["name"])}</span>'
            f'<span class="status-row-meta">{meta}</span>'
            f'<span class="status-row-uptime">{record["uptime"]:.2f}% uptime</span></div>'
            f'<div class="status-bars">{bars}</div>'
            '</div>')
    return ''.join(rows)


@st.dialog('Incident history', width='large')
def history_dialog():
    history = store.incident_history()
    if not history:
        st.info('No incidents reported.')
    for incident in history:
        st.markdown(f"**{incident['title']}**")
        st.caption(f"{store.SERVICES[incident['service_id']]} · "
                   f"{incident['stage'].replace('_', ' ').title()} · {incident['id']}")
        for update in incident['updates']:
            st.markdown('**' + update['stage'].title() + '**')
            st.write(update['message'])
            st.caption(status_data.format_time(update['created_at']))
        st.divider()


@st.fragment(run_every='5s')
def live_status():
    history = status_data.daily_history()
    overall = status_data.overall()
    st.markdown(_status_banner(overall), unsafe_allow_html=True)
    with st.container(border=True, key='status_card'):
        st.markdown('<div class="status-card-head"><h2>System status</h2><span>Last 90 days</span></div>',
                    unsafe_allow_html=True)
        st.markdown(_status_rows(history), unsafe_allow_html=True)
        st.markdown('<div class="status-foot">Based on incident updates from IT.</div>', unsafe_allow_html=True)
        if development:
            st.caption('Uptime is derived from published incident history, not live infrastructure monitoring.')
    st.caption('Updates automatically · Last checked ' + status_data.format_time(store.now()))


def status_page():
    mark_page('status')
    heading('COMPANY RELIABILITY', 'Service status',
            'Current health and 90-day history for the services your team depends on.')
    live_status()
    _, middle, _ = st.columns([2, 1, 2])
    with middle:
        if st.button('View history', icon=':material/history:', use_container_width=True):
            history_dialog()


def knowledge_page():
    mark_page('knowledge')
    source = (st.query_params.get('article') or '').strip()
    version = (st.query_params.get('version') or '').strip()
    if version:
        try:
            bundle = versioned_kb.open_bundle(version)
            title, text = versioned_kb.article(bundle, source)
            heading('KNOWLEDGE ARTICLE', title, 'Article version: ' + version)
            st.markdown(text)
            st.page_link(chat_page, label='Return to the IT assistant')
        except (ValueError, OSError, KeyError, TypeError) as exc:
            st.error('This version of the article is unavailable.')
            store.record_event('Knowledge', 'versioned_article', 'error', detail=type(exc).__name__)
        return
    article = next((a for a in content.list_articles() if a['source'] == source), None)
    if not article:
        heading('KNOWLEDGE', 'Article unavailable', 'This reference may have been unpublished, renamed, or removed.')
        st.page_link(home_page_link, label='Back to Home')
        return
    heading('KNOWLEDGE ARTICLE', article['title'],
            f"{article['topic']} · Updated {status_data.format_time(article['updated_at'])}")
    if article['origin_url']:
        st.link_button('Open original source', article['origin_url'])
    st.markdown(article['body'])
    st.divider()
    if development:
        st.caption('Reference: ' + article['source'])
    st.page_link(chat_page, label='Ask the IT assistant about this article')


from support import portal
from support import developer


def home_page():
    mark_page('home')
    portal.home(employee_id, chat_page, requests_page, service_page, request_page_link)


def my_requests_page():
    mark_page('requests')
    portal.requests(employee_id, chat_page, request_page_link)


def request_page():
    mark_page('request')
    portal.request_detail(employee_id, requests_page, chat_page)


def developer_page():
    mark_page('developer')
    developer.render(employee_id)


home_page_link = st.Page(home_page, title='Home', default=True)
chat_page = st.Page(employee_page, title='Get support', url_path='chat')
requests_page = st.Page(my_requests_page, title='My requests', url_path='requests')
service_page = st.Page(status_page, title='Service status', url_path='status')
support_page = st.Page(dashboard_page, title='Support dashboard', url_path='support')
developer_page_link = st.Page(developer_page, title='Developer portal', url_path='developer')
knowledge_page_link = st.Page(knowledge_page, title='Knowledge article', url_path='knowledge', visibility='hidden')
request_page_link = st.Page(request_page, title='Request details', url_path='request', visibility='hidden')
pages = [home_page_link, chat_page, requests_page, service_page, developer_page_link, knowledge_page_link, request_page_link]
if development:
    pages.append(support_page)
page = st.navigation(pages, position='hidden')
employee_id = st.session_state.get('signed_in_employee')
if not employee_id:
    login_page()
    footer()
    st.stop()
try:
    profile = get_profile(employee_id)
except ValueError:
    st.session_state.clear()
    st.rerun()
with st.container(key='portal_header'):
    brand, utility = st.columns([9, 1], vertical_alignment='center')
    with brand:
        st.markdown(f'<header class="portal-masthead"><div class="portal-brand">{svg("headset")}<div><small>Employee services</small><strong>Contoso Ltd Service Desk</strong></div></div><span class="employee-name">Welcome, {escape(profile["display_name"])}</span></header>', unsafe_allow_html=True)
    with utility:
        with st.popover('Tools', icon=':material/settings:'):
            st.page_link(developer_page_link, label='Developer portal')
            if development:
                st.caption('Development presentation')
with st.container(key='portal_navigation'):
    navigation = [(home_page_link, 'Home'), (chat_page, 'Get support'),
                  (requests_page, 'My requests'), (service_page, 'Service status')]
    if development:
        navigation.append((support_page, 'Support dashboard'))
    cols = st.columns([1] * len(navigation) + [1.2], vertical_alignment='center')
    for col, (target, label) in zip(cols, navigation):
        with col:
            if label == 'Get support':
                with st.container(key='nav_chat'):
                    st.page_link(target, label=label)
            else:
                st.page_link(target, label=label)
    with cols[-1]:
        account_menu(profile)
page.run()
if st.session_state.get('chat_unread'):
    st.markdown(UNREAD_STYLE, unsafe_allow_html=True)
footer()
