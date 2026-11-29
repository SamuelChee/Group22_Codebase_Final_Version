"""Audience-facing explicit draft, read-only review, and simulated confirmation."""
import json
import logging
import os

import streamlit as st
from streamlit.navigation.page import StreamlitPage

from support import enhanced_tracing, enhanced_tracing_ui, service_context, ticket_drafting as drafting, ticket_workflow as workflow
from support.status import format_time


def _action(name: str, inputs: dict, function, *args):
    with enhanced_tracing.operation(name, inputs) as current:
        result = function(*args)
        current.output({'result': result})
        return result


def _existing_notice(requests: list[dict]):
    st.warning('You already have a related ticket or draft. Open My requests to follow up.')
    for request in requests:
        st.text(f"{request['id']} · {request['status'].replace('_', ' ').title()} · {request['title']}")


def draft_action(message: dict, employee_id: str, question: str, key: str,
                 requests_page: StreamlitPage | None = None):
    if message.get('error_code') or message.get('status') in ('runtime_error', 'refuse'):
        return
    saved = workflow.get(employee_id, message['core_draft_id']) if message.get('core_draft_id') else None
    if saved and saved['state'] == 'CANCELLED':
        st.caption('This draft was cancelled.')
        return
    if st.button('Draft a ticket for IT', key='draft_request_' + key,
                 help='Open your saved request.' if saved else
                 'Review and edit a draft before submitting it to IT.'):
        if saved:
            st.session_state['support_draft_focus'] = saved['id']
            if requests_page is not None:
                st.switch_page(requests_page)
            st.rerun()
        try:
            with st.spinner('Preparing your draft...'):
                message['core_draft_id'] = _action(
                    'enhanced_prepare_draft', {'question': question, 'response': message},
                    workflow.prepare, employee_id, question, message)
        except service_context.ExistingRequestError as exc:
            _existing_notice(exc.requests)
            if requests_page is not None:
                st.page_link(requests_page, label='Open My requests')
            return
        except Exception as exc:
            logging.getLogger(__name__).exception('Could not prepare revised draft')
            st.error('We could not prepare your draft. Please try again. No ticket was submitted.')
            return
        st.rerun()


def _read_only(payload: dict, sources: list[dict]):
    st.markdown('**' + payload['title'] + '**')
    st.text(payload['description'])
    st.write('Platform: ' + (payload['platform'] or 'Not provided'))
    st.caption('Article version: ' + (payload['corpus_version'] or 'Not provided'))
    st.markdown('**Attached references**')
    if not payload['evidence_refs']:
        st.caption('No articles attached.')
    for ref in payload['evidence_refs']:
        source = next((item for item in sources if item['reference'] == ref), None)
        st.text(source['title'] if source else ref['doc_id'])
    with st.expander('Submission details', expanded=False):
        st.caption('These are the exact details sent when you submit this request.')
        st.json(payload, expanded=False)


def _draft_form(draft: dict, employee_id: str):
    fields = draft['data']['fields']
    prefix = 'revised_' + draft['id']
    sources = {source['evidence_id']: source for source in draft['data']['sources']}
    with st.form(prefix):
        title = st.text_input('Request title', value=fields['title'], max_chars=150)
        description = st.text_area('Describe the issue', value=fields['description'], max_chars=4500)
        platform = st.text_input('Device or operating system (optional)',
                                 value=fields['platform'] or '', max_chars=300)
        steps = st.text_area('What have you tried? (one step per line)',
                             value='\n'.join(fields['steps_attempted']), max_chars=2000)
        missing = st.text_area('Details still needed (one item per line)',
                               value='\n'.join(fields['missing_information']), max_chars=1000)
        selected = st.multiselect(
            'Related articles', options=list(sources), default=fields['evidence_ids'],
            format_func=lambda key: f"[{key}] {sources[key]['title']} · {sources[key]['corpus_version']}")
        st.caption('Check the details and include only steps you have actually tried. '
                   'Do not include passwords or authentication codes. Save to review before submitting.')
        saved = st.form_submit_button('Save for review', type='primary')
        cancelled = st.form_submit_button('Cancel draft')
    if cancelled:
        _action('enhanced_cancel_draft', {'action_id': draft['id'], 'target': 'CANCELLED'},
                workflow.transition, employee_id, draft['id'], 'CANCELLED')
        st.rerun()
    if saved:
        values = drafting.DraftFields(
            title=title, description=description, platform=platform.strip() or None,
            steps_attempted=[line.strip() for line in steps.splitlines() if line.strip()],
            missing_information=[line.strip() for line in missing.splitlines() if line.strip()],
            evidence_ids=selected)
        _action('enhanced_save_review', {'action_id': draft['id'], 'fields': values.model_dump(mode='json')},
                workflow.save_review, employee_id, draft['id'], values)
        st.rerun()


def _render_draft(draft: dict, employee_id: str):
    generation = draft['data']['generation']
    if generation['error_type']:
        st.warning('The assistant could not complete the draft. Your original request is saved; '
                   'please fill in the details before submitting.')
    else:
        st.caption('Prepared by the assistant. Review and edit the details before submitting.')
    with st.expander('About this draft', expanded=False):
        st.caption('Provider: ' + generation['provider_label'])
        st.caption('Model: ' + generation['model'])
    state = draft['state']
    if state == 'DRAFT':
        _draft_form(draft, employee_id)
    elif state in ('REVIEW_READY', 'RETRYABLE', 'SUBMITTING'):
        snapshot = draft['review']
        st.markdown('**Review your request**')
        _read_only(snapshot, draft['data']['sources'])
        if st.session_state.get('presentation_mode', os.getenv('SMARTIT_UI_MODE', 'demo')) == 'development':
            st.caption('Action: ' + draft['id'])
        st.info('Check the details below. Submitting sends this reviewed request to IT.')
        if state == 'SUBMITTING':
            st.warning('We have not received confirmation of your submission. It may still be processing. '
                       'Retrying sends the same request and will not create a duplicate.')
            if st.button('Retry submission', key='recover_' + draft['id'], type='primary'):
                displayed = json.dumps(snapshot, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
                receipt = _action('enhanced_recover_submission', {'snapshot': snapshot},
                                  workflow.recover_submission, employee_id, draft['id'], displayed)
                st.session_state['support_ticket_notice'] = receipt['ticket_id']
                st.rerun()
            return
        if state == 'RETRYABLE':
            st.warning('We could not confirm your submission. Retry the same request without creating a duplicate.')
        if st.button('Submit to IT' if state == 'REVIEW_READY' else 'Retry submission',
                     key='confirm_' + draft['id'], type='primary'):
            displayed = json.dumps(snapshot, sort_keys=True, separators=(',', ':'), ensure_ascii=True)
            receipt = _action('enhanced_confirm_ticket', {'snapshot': snapshot},
                              workflow.confirm, employee_id, draft['id'], displayed)
            st.session_state['support_ticket_notice'] = receipt['ticket_id']
            st.rerun()
        if state == 'REVIEW_READY':
            if st.button('Edit draft', key='edit_' + draft['id']):
                _action('enhanced_edit_draft', {'action_id': draft['id'], 'target': 'DRAFT'},
                        workflow.transition, employee_id, draft['id'], 'DRAFT')
                st.rerun()
            if st.button('Cancel request', key='cancel_' + draft['id']):
                _action('enhanced_cancel_draft', {'action_id': draft['id'], 'target': 'CANCELLED'},
                        workflow.transition, employee_id, draft['id'], 'CANCELLED')
                st.rerun()
    elif state == 'CREATED':
        st.success('Support ticket created: ' + draft['ticket_id'])
    elif state == 'CANCELLED':
        st.caption('Draft cancelled. No ticket was submitted.')
    else:
        raise ValueError('Unknown saved support-request state.')


def render_drafts(employee_id: str):
    enhanced_tracing_ui.render(key='saved_requests')
    if 'support_ticket_notice' in st.session_state:
        st.success('Support ticket created: ' + st.session_state.pop('support_ticket_notice') +
                   '. View it in My requests.')
    drafts = [draft for draft in workflow.list_drafts(employee_id)
              if draft['state'] not in ('CANCELLED', 'CREATED')]
    if not drafts:
        return
    st.subheader('Drafts')
    st.caption('Review and confirm a draft to submit it.')
    focus = st.session_state.get('support_draft_focus')
    for draft in drafts:
        state_labels = {'DRAFT': 'Draft', 'REVIEW_READY': 'Ready to submit',
                        'RETRYABLE': 'Retry needed', 'SUBMITTING': 'Awaiting confirmation'}
        with st.expander(draft['data']['fields']['title'] + ' · ' + state_labels[draft['state']],
                         expanded=draft['id'] == focus if focus else
                         draft['state'] in ('DRAFT', 'REVIEW_READY', 'RETRYABLE', 'SUBMITTING')):
            try:
                _render_draft(draft, employee_id)
            except service_context.ExistingRequestError as exc:
                _existing_notice(exc.requests)
            except Exception as exc:
                logging.getLogger(__name__).exception('Revised request action failed')
                st.error('We could not complete this action. Your request is saved; reload the page before retrying.')


def render_tickets(employee_id: str):
    tickets = workflow.list_tickets(employee_id)
    if not tickets:
        return
    st.subheader('Tickets submitted through the assistant')
    st.caption('Requests you reviewed and sent to IT.')
    saved_sources = {draft['id']: draft['data']['sources'] for draft in workflow.list_drafts(employee_id)}
    for ticket in tickets:
        with st.expander(ticket['payload']['title'] + ' · ' + ticket['status'].replace('_', ' ').title(),
                         expanded=ticket['action_id'] == st.session_state.get('support_draft_focus')):
            st.caption(ticket['ticket_id'] + ' · Created ' + format_time(ticket['created_at']))
            _read_only(ticket['payload'], saved_sources.get(ticket['action_id'], []))
