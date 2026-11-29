"""Agent-triggered support-request forms rendered inside chat messages."""
import streamlit as st
from support import store
from support.assistant import submit_ticket_form


def render_ticket_form(message, employee_id, state):
    draft = message['ticket_form']
    status = message.get('form_status', 'pending')
    if status != 'pending':
        labels = {'submitted': 'Support request submitted.', 'cancelled': 'Support request cancelled.',
                  'superseded': 'A newer support request form is available below.'}
        st.caption(labels.get(status, 'Support request form closed.'))
        return
    st.markdown('**Support request details**')
    if draft.get('reason'):
        st.caption(draft['reason'])
    with st.form('chat_ticket_' + draft['id']):
        service_id = st.selectbox('Affected service', list(store.SERVICES), index=list(store.SERVICES).index(draft['service_id']), format_func=store.SERVICES.get)
        title = st.text_input('Issue title', value=draft['title'], max_chars=150)
        description = st.text_area('What is happening?', value=draft['description'], height=150, max_chars=4500)
        urgency = st.selectbox('Urgency', list(store.URGENCIES),
                               index=list(store.URGENCIES).index(draft.get('urgency', '3 - Low')),
                               help='High: work is blocked. Medium: work is degraded. Low: inconvenience.')
        with st.expander('Additional details (optional)'):
            started_col, error_col = st.columns(2)
            started = started_col.text_input('When did it start? (optional)', max_chars=200)
            error = error_col.text_input('Error message (optional)', max_chars=400)
            attempted = st.text_area('What have you tried? (optional)', max_chars=600, height=80)
        st.caption('Check the details, then submit to IT. Your employee profile is attached automatically.')
        submit_col, cancel_col = st.columns([2, 1])
        submitted = submit_col.form_submit_button('Submit support ticket', type='primary', width='stretch')
        cancelled = cancel_col.form_submit_button('Cancel', width='stretch')
    if cancelled:
        message['form_status'] = 'cancelled'
        state['messages'].append({'role': 'assistant', 'content': 'The request form was cancelled. No ticket was submitted.'})
        st.rerun()
    if submitted:
        if not title.strip() or not description.strip():
            st.error('Please provide an issue title and describe what is happening.')
            return
        details = description.strip()
        for label, value in [('Started', started), ('Error message', error), ('Steps attempted', attempted)]:
            if value.strip():
                details += '\n\n' + label + ': ' + value.strip()
        try:
            with st.spinner('Sending your support request…'):
                result, events = submit_ticket_form(employee_id, draft['id'], service_id, title, details, urgency)
            ticket = result['ticket']
            message['form_status'] = 'submitted'
            message['submitted_ticket_id'] = ticket['id']
            state['service'] = ticket['service_id']
            outcome = 'created' if result['created'] else 'already exists; no duplicate was created'
            state['messages'].append({'role': 'assistant', 'content': f"Ticket **{ticket['id']}** {outcome}. Status: **{ticket['status']}**. You can follow it in My requests.", 'trace': events})
            st.rerun()
        except Exception as exc:
            import logging
            logging.getLogger(__name__).exception('Chat ticket submission failed')
            st.error(f'Submission could not be confirmed ({type(exc).__name__}). Your form is still here; retrying will not create a duplicate ticket.')
