"""Presentation controls that never probe LangSmith on the UI thread."""
import os

import streamlit as st

from support import enhanced_tracing


def render(reference: dict | None = None, *, key: str = 'dashboard'):
    if st.session_state.get('presentation_mode', os.getenv('SMARTIT_UI_MODE', 'demo')) != 'development':
        return
    snapshot = enhanced_tracing.status()
    if not snapshot['enabled'] and not snapshot['warning']:
        return
    with st.expander('LangSmith tracing', expanded=bool(snapshot['warning'])):
        if snapshot['enabled']:
            st.warning('Full-content cloud tracing is enabled. '
                       'Do not enter real employee information, passwords or secrets.')
            st.caption('Current export project: ' + snapshot['project'])
            st.caption(f"Sent traces: {snapshot['sent']} · Pending: {snapshot['pending']} · "
                       f"Dropped: {snapshot['dropped']}")
            st.caption('Completed operations export in the background; delivery is not guaranteed. '
                       'Local traces and ticket behavior are unchanged.')
        if snapshot['warning']:
            st.warning(snapshot['warning'])
        if reference:
            st.caption('Trace ID: ' + reference['run_id'])
            st.caption('Recorded trace project: ' + reference['project'])
            url = snapshot['urls'].get(reference['run_id'])
            if url:
                st.link_button('Open this trace in LangSmith', url)
            else:
                st.caption('Trace link is not available yet; refresh after background delivery.')
        elif snapshot['urls']:
            st.link_button('Open latest delivered trace', next(reversed(snapshot['urls'].values())))
        if snapshot['enabled']:
            st.button('Refresh tracing status', key='langsmith_refresh_' + key + '_' +
                      (reference['run_id'] if reference else 'dashboard'))
