"""Audience-facing explicit draft, read-only review, and simulated confirmation."""
import json
import logging

import streamlit as st
from streamlit.navigation.page import StreamlitPage

from support import service_context, ticket_drafting as drafting, ticket_workflow as workflow


def _existing_notice(requests: list[dict]):
    st.warning('An open ticket or saved request already covers this service/question. '
               'No duplicate was created. Open My requests to follow up.')
    for request in requests:
        st.text(f"{request['id']} · {request['status']} · {request['title']}")


def draft_action(message: dict, employee_id: str, question: str, key: str,
                 requests_page: StreamlitPage | None = None):
    if message.get('error_code') or message.get('status') in ('runtime_error', 'refuse'):
        return
    saved = workflow.get(employee_id, message['core_draft_id']) if message.get('core_draft_id') else None
    if saved and saved['state'] == 'CANCELLED':
        st.caption('This draft was cancelled.')
        return
    if st.button('Still need help? Draft a ticket for the human support team', key='draft_request_' + key,
                 help='Open your saved request.' if saved else
                 'Uses this question and its cited evidence; drafting does not submit a ticket.'):
        if saved:
            st.session_state['support_draft_focus'] = saved['id']
            if requests_page is not None:
                st.switch_page(requests_page)
            st.rerun()
        try:
            with st.spinner('Preparing an editable draft...'):
                message['core_draft_id'] = workflow.prepare(employee_id, question, message)
        except service_context.ExistingRequestError as exc:
            _existing_notice(exc.requests)
            if requests_page is not None:
                st.page_link(requests_page, label='Open My requests')
            return
        except Exception as exc:
            logging.getLogger(__name__).exception('Could not prepare revised draft')
            st.error(f'Draft could not be prepared ({type(exc).__name__}). No ticket was submitted.')
            return
        st.rerun()


def _read_only(payload: dict):
    st.markdown('**' + payload['title'] + '**')
    st.text(payload['description'])
    st.write('Platform: ' + (payload['platform'] or 'Not provided'))
    st.caption('Knowledge version: ' + (payload['corpus_version'] or 'Not provided'))
    st.markdown('**Evidence references**')
    if not payload['evidence_refs']:
        st.caption('No supporting evidence selected.')
    for ref in payload['evidence_refs']:
        st.text(f"{ref['corpus_version']} · {ref['doc_id']} · {ref['chunk_id']}")


def _draft_form(draft: dict, employee_id: str):
    fields = draft['data']['fields']
    prefix = 'revised_' + draft['id']
    sources = {source['evidence_id']: source for source in draft['data']['sources']}
    with st.form(prefix):
        title = st.text_input('Request title', value=fields['title'], max_chars=150)
        description = st.text_area('User-reported problem', value=fields['description'], max_chars=4500)
        platform = st.text_input('User-reported platform (leave blank if unknown)',
                                 value=fields['platform'] or '', max_chars=300)
        steps = st.text_area('Steps already attempted (one per line)',
                             value='\n'.join(fields['steps_attempted']), max_chars=2000)
        missing = st.text_area('Missing information (one item per line)',
                               value='\n'.join(fields['missing_information']), max_chars=1000)
        selected = st.multiselect(
            'Supporting evidence', options=list(sources), default=fields['evidence_ids'],
            format_func=lambda key: f"[{key}] {sources[key]['title']} · {sources[key]['corpus_version']}")
        st.caption('Include only facts you reported and actions you actually performed. '
                   'No passwords or authentication codes. Saving opens a read-only review; it does not submit.')
        saved = st.form_submit_button('Save for review', type='primary')
        cancelled = st.form_submit_button('Cancel draft')
    if cancelled:
        workflow.transition(employee_id, draft['id'], 'CANCELLED')
        st.rerun()
    if saved:
        values = drafting.DraftFields(
            title=title, description=description, platform=platform.strip() or None,
            steps_attempted=[line.strip() for line in steps.splitlines() if line.strip()],
            missing_information=[line.strip() for line in missing.splitlines() if line.strip()],
            evidence_ids=selected)
        workflow.save_review(employee_id, draft['id'], values)
        st.rerun()


def _render_draft(draft: dict, employee_id: str):
    generation = draft['data']['generation']
    if generation['error_type']:
        st.warning('Automated drafting failed. This request uses a manual fallback; verify the supplied details. '
                   'Preparing the draft did not submit a ticket.')
    else:
        st.caption('Model-drafted suggestion · verify every fact before saving for review.')
    with st.expander('Draft Info', expanded=False):
        st.caption('Provider: ' + generation['provider_label'])
        st.caption('Model: ' + generation['model'])
    state = draft['state']
    if state == 'DRAFT':
        _draft_form(draft, employee_id)
    elif state in ('REVIEW_READY', 'RETRYABLE', 'SUBMITTING'):
        snapshot = draft['review']
        st.markdown('**Review exact snapshot — read-only**')
        _read_only(snapshot)
        st.caption('Action: ' + draft['id'])
        st.info('Review these exact details before confirming or retrying this support request.')
        if state == 'SUBMITTING':
            st.warning('The previous submission may still be running or its response was interrupted. '
                       'Recovery retries this same action and snapshot; it does not start another ticket.')
            if st.button('Recover exact snapshot', key='recover_' + draft['id'], type='primary'):
                receipt = workflow.recover_submission(
                    employee_id, draft['id'],
                    json.dumps(snapshot, sort_keys=True, separators=(',', ':'), ensure_ascii=True))
                st.session_state['support_ticket_notice'] = receipt['ticket_id']
                st.rerun()
            return
        if state == 'RETRYABLE':
            st.warning('Submission could not be confirmed. Retry uses this same action and snapshot, not a new ticket.')
        if st.button('Confirm exact snapshot' if state == 'REVIEW_READY' else 'Retry exact snapshot',
                     key='confirm_' + draft['id'], type='primary'):
            receipt = workflow.confirm(employee_id, draft['id'],
                                       json.dumps(snapshot, sort_keys=True, separators=(',', ':'), ensure_ascii=True))
            st.session_state['support_ticket_notice'] = receipt['ticket_id']
            st.rerun()
        if state == 'REVIEW_READY':
            if st.button('Edit draft', key='edit_' + draft['id']):
                workflow.transition(employee_id, draft['id'], 'DRAFT')
                st.rerun()
            if st.button('Cancel request', key='cancel_' + draft['id']):
                workflow.transition(employee_id, draft['id'], 'CANCELLED')
                st.rerun()
    elif state == 'CREATED':
        st.success('Support ticket created: ' + draft['ticket_id'])
    elif state == 'CANCELLED':
        st.caption('Draft cancelled. No ticket submission was attempted for this cancelled draft.')
    else:
        raise ValueError('Unknown saved support-request state.')


def render_drafts(employee_id: str):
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
        with st.expander(draft['data']['fields']['title'] + ' · ' + draft['state'].replace('_', ' ').title(),
                         expanded=draft['id'] == focus if focus else
                         draft['state'] in ('DRAFT', 'REVIEW_READY', 'RETRYABLE', 'SUBMITTING')):
            try:
                _render_draft(draft, employee_id)
            except service_context.ExistingRequestError as exc:
                _existing_notice(exc.requests)
            except Exception as exc:
                logging.getLogger(__name__).exception('Revised request action failed')
                st.error(f'Request action could not be completed ({type(exc).__name__}). '
                         'The saved state is retained; reload it before retrying.')


def render_tickets(employee_id: str):
    tickets = workflow.list_tickets(employee_id)
    if not tickets:
        return
    st.subheader('IT Support Tickets · Assistant submissions')
    st.caption('Tickets submitted after your review and confirmation.')
    for ticket in tickets:
        with st.expander(ticket['payload']['title'] + ' · ' + ticket['status'],
                         expanded=ticket['action_id'] == st.session_state.get('support_draft_focus')):
            st.caption(ticket['ticket_id'] + ' · Created ' + ticket['created_at'])
            _read_only(ticket['payload'])
