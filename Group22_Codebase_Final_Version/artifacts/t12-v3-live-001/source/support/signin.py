"""Simple sign-in screen and account menu for persistent local identities."""
from html import escape
import streamlit as st
from support.icons import svg
from support.identity import sign_in


def login_page():
    st.markdown(f'<div class="signin-brand">{svg("headset")}<div><span>EMPLOYEE SERVICES</span><strong>Contoso Ltd</strong></div></div>', unsafe_allow_html=True)
    _, center, _ = st.columns([1, 1.1, 1])
    with center:
        with st.container(border=True, key='signin_card'):
            st.markdown('<div class="eyebrow">CONTOSO SERVICE DESK</div>', unsafe_allow_html=True)
            st.title('Welcome back')
            st.write('Sign in to get IT support and pick up where you left off.')
            with st.form('username_signin'):
                username = st.text_input('Username', placeholder='Your username', max_chars=64, autocomplete='username')
                submitted = st.form_submit_button('Sign in', type='primary', width='stretch')
            if submitted:
                try:
                    profile = sign_in(username)
                    st.session_state.clear()
                    st.session_state['signed_in_employee'] = profile['id']
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
            st.caption('No password needed. Your first visit creates a profile; use the same username to return to your requests.')


def account_menu(profile):
    with st.popover('My profile', width='stretch'):
        st.markdown(f'**{escape(profile["display_name"])}**')
        st.caption('@' + profile['username'])
        st.write(profile['job_title'])
        st.caption(profile['department'] + ' · ' + profile['office'])
        st.divider()
        st.text(profile['staff_id'])
        st.text(profile['email'])
        if st.button('Sign out', key='sign_out', width='stretch'):
            st.session_state.clear()
            st.rerun()
