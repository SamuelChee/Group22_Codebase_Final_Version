"""Employee portal: knowledge discovery, search, and personal service requests."""
import base64
from html import escape

import streamlit as st
from support import store
from support.icons import svg
from support.identity import employee_name
from support.retrieval import documents, search
from support.content import list_articles, list_announcements, promoted_articles

STATUS_LABELS = {'open': 'Open', 'in_progress': 'In progress', 'resolved': 'Resolved'}


from support.status import format_time as friendly_time

STATUS_CLASSES = {'open': 'state-open', 'in_progress': 'state-progress', 'resolved': 'state-done'}


def section_title(title, icon=None):
    mark = svg(icon) if icon else ''
    st.markdown(f'<div class="portal-section-title">{mark}<h2>{escape(title)}</h2></div>', unsafe_allow_html=True)


def status_pill(status):
    return f'<span class="pill {STATUS_CLASSES.get(status, "state-open")}">{STATUS_LABELS.get(status, status)}</span>'


def _slug(source):
    return source.replace('.', '-').replace('/', '-')


def _remember_viewed(source):
    viewed = [item for item in st.session_state.get('recent_articles', []) if item != source]
    st.session_state['recent_articles'] = [source] + viewed[:4]


@st.dialog('Knowledge article', width='large')
def article_dialog(source, chat_page):
    content = dict(documents()).get(source)
    if not content:
        st.error('This article is unavailable.')
        return
    st.markdown(content)
    st.divider()
    if st.button('Ask IT about this article', type='primary'):
        st.session_state['pending_question'] = f'I need help with {source.removesuffix(".md")}. Please check service status and help me troubleshoot.'
        st.switch_page(chat_page)


def open_article(source, chat_page):
    """Queue the article so the next run records it before building suggestions."""
    st.session_state['open_article'] = source
    st.rerun()


def _open_pending_article(chat_page):
    source = st.session_state.pop('open_article', None)
    if source:
        _remember_viewed(source)
        article_dialog(source, chat_page)


def _search_options(articles):
    """Recently viewed entries first, then every published article, for type-ahead."""
    options, labels = [], {}
    for source in st.session_state.get('recent_articles', []):
        article = next((item for item in articles if item['source'] == source), None)
        if article:
            key = 'recent:' + source
            options.append(key)
            labels[key] = f"↺ {article['title']} · recently viewed"
    for article in articles:
        key = 'article:' + article['source']
        options.append(key)
        labels[key] = f"{article['title']} · {article['topic']} · Knowledge {article['id']}"
    return options, labels


def home(employee_id, chat_page, requests_page, status_page, request_page=None):
    _open_pending_article(chat_page)
    articles = list_articles()
    hero_path = store.ROOT / 'assets' / 'portal-banner.png'
    image = base64.b64encode(hero_path.read_bytes()).decode()
    st.markdown(f'<div class="portal-hero" style="background-image:url(data:image/png;base64,{image})"><div><span>CONTOSO SERVICE DESK</span><h1>How can we help?</h1><p>Search our knowledge base or ask the AI assistant for help.</p></div></div>', unsafe_allow_html=True)
    options, labels = _search_options(articles)
    with st.container(key='portal_search'):
        search_col, submit_col = st.columns([6, 1], vertical_alignment='bottom')
        with search_col:
            choice = st.selectbox('Search services and knowledge', options, index=None,
                                  format_func=lambda key: labels.get(key, key),
                                  placeholder='e.g. VPN, email, MFA, printer — type to see suggestions',
                                  accept_new_options=True, filter_mode='fuzzy',
                                  label_visibility='collapsed', key='portal_search_choice')
        with submit_col:
            submitted = st.button('Search', use_container_width=True, type='primary', key='portal_search_submit')
    if submitted:
        if not choice:
            st.warning('Choose a suggestion or type a search term.')
        elif str(choice).startswith(('article:', 'recent:')):
            source = str(choice).split(':', 1)[1]
            open_article(source, chat_page)
        else:
            st.session_state['portal_results_query'] = str(choice).strip()

    current_query = st.session_state.get('portal_results_query', '')
    if current_query:
        with st.container(border=True):
            st.subheader(f'Search results for “{current_query}”')
            results = search(current_query)
            if not results:
                st.info('No matching articles found. The IT assistant can help clarify your request.')
            seen = set()
            for result in results:
                if result['source'] in seen:
                    continue
                seen.add(result['source'])
                info = next((a for a in articles if a['source'] == result['source']), None)
                title = info['title'] if info else result['source']
                if st.button(title, key='search-' + result['source'], type='tertiary'):
                    open_article(result['source'], chat_page)
            a, b = st.columns(2)
            if a.button('Ask the IT assistant', type='primary'):
                st.session_state['pending_question'] = current_query
                st.switch_page(chat_page)
            if b.button('Clear search'):
                st.session_state.pop('portal_results_query', None)
                st.rerun()

    main, aside = st.columns([2.15, 1], gap='large')
    with main:
        with st.container(border=True, key='announcements'):
            section_title('Announcements', 'megaphone')
            active = [s for s in store.list_services() if s['incident']]
            for service in active:
                with st.expander(service['incident']['title']):
                    st.write(service['incident']['latest_update'])
                    st.caption('Incident ' + service['incident']['id'])
                    st.page_link(status_page, label='View service updates')
            for notice in list_announcements():
                with st.expander(notice['title']):
                    st.write(notice['body'])
                    st.caption('Contoso IT · Updated ' + notice['updated_at'])
            with st.expander('Current Contoso service status'):
                st.page_link(status_page, label='Check VPN, email, Wi-Fi, and printing')

        with st.container(border=True, key='recommended'):
            section_title('Recommended for you')
            recommendations = promoted_articles('recommended')[:3]
            if not recommendations:
                st.caption('No recommended articles at the moment.')
            cards = st.columns(3)
            for col, article in zip(cards, recommendations):
                with col:
                    with st.container(border=True, key='recommend_' + _slug(article['source'])):
                        st.markdown(f'<div class="article-type">{svg("book-open")} Article</div>', unsafe_allow_html=True)
                        st.markdown(f'**{article["title"]}**')
                        st.caption(article['summary'])
                        # The button is stretched over the whole card by CSS, so the card itself is the hitbox.
                        if st.button('Open article', key='open-article-' + article['source']):
                            open_article(article['source'], chat_page)

        with st.container(border=True, key='topics'):
            section_title('Popular topics')
            topics = [('VPN & remote access', 'network', 'vpn'), ('Email & access', 'mail', 'email'),
                      ('Account security', 'shield-check', 'MFA'), ('Office Wi-Fi', 'wifi', 'wifi'),
                      ('Printing', 'printer', 'printing')]
            for start in range(0, len(topics), 3):
                cols = st.columns(3)
                for col, (label, icon, term) in zip(cols, topics[start:start + 3]):
                    with col:
                        with st.container(border=True):
                            st.markdown(f'<div class="topic-icon">{svg(icon)}</div>', unsafe_allow_html=True)
                            if st.button(label, key='topic-' + term, use_container_width=True):
                                st.session_state['portal_results_query'] = term
                                st.rerun()

    with aside:
        rows = store.find_existing_ticket(employee_id)
        open_rows = [t for t in rows if t['status'] != 'resolved']
        with st.container(border=True, key='active_items'):
            section_title('My active items')
            st.caption('Service desk tickets. View all tickets and saved drafts in My requests.')
            tiles = [('confirmation_number', 'Open requests', 'open', len(open_rows)),
                     ('schedule', 'In progress', 'in_progress', sum(t['status'] == 'in_progress' for t in rows)),
                     ('check_circle', 'Resolved', 'resolved', sum(t['status'] == 'resolved' for t in rows))]
            for material_icon, label, key, count in tiles:
                with st.container(key='active_row_' + key):
                    st.markdown(f'<div class="active-count">{count}</div>', unsafe_allow_html=True)
                    if st.button(label, key='active-open-' + key, icon=f':material/{material_icon}:', use_container_width=True):
                        st.session_state['requests_filter'] = key
                        st.switch_page(requests_page)
        with st.container(border=True, key='featured'):
            section_title('Featured articles')
            for article in promoted_articles('featured')[:5]:
                if st.button(article['title'], key='featured-' + article['source'], type='tertiary'):
                    open_article(article['source'], chat_page)
                st.caption('Contoso IT · ' + article['topic'])
                st.divider()
        with st.container(border=True, key='support_contact'):
            section_title('Need a hand?', 'headset')
            st.write('Tell the IT assistant what is happening. It can check service health, find answers, and prepare a support request.')
            st.page_link(chat_page, label='Start a conversation')


def requests(employee_id, chat_page, request_page=None):
    st.markdown('<div class="eyebrow">EMPLOYEE SERVICES</div>', unsafe_allow_html=True)
    st.title('My requests')
    st.caption('Track your support requests, their urgency, and the latest activity.')
    from support import revised_ticket_ui
    revised_ticket_ui.render_drafts(employee_id)
    revised_ticket_ui.render_tickets(employee_id)
    st.subheader('IT Support Tickets · Service desk')
    st.caption('Filters and counts apply to service desk tickets below.')
    rows = store.find_existing_ticket(employee_id)
    requested = st.session_state.pop('requests_filter', 'all')
    labels = ['All', 'Open', 'In progress', 'Resolved']
    default = {'all': 'All', 'open': 'Open', 'in_progress': 'In progress', 'resolved': 'Resolved'}.get(requested, 'All')
    selected = st.segmented_control('Show requests', labels, default=default)
    if selected == 'Open':
        rows = [row for row in rows if row['status'] != 'resolved']
    elif selected == 'In progress':
        rows = [row for row in rows if row['status'] == 'in_progress']
    elif selected == 'Resolved':
        rows = [row for row in rows if row['status'] == 'resolved']
    st.caption(f'{len(rows)} service desk ticket(s) in this view')
    if not rows:
        st.info('No service desk tickets in this view.')
    for row in rows:
        with st.container(border=True, key='request_card_' + row['id']):
            head, badge = st.columns([4, 1], vertical_alignment='center')
            with head:
                st.markdown(f"**{row['title']}**")
                st.caption(f"{row['id']} · {store.SERVICES[row['service_id']]} · Last updated {friendly_time(row['updated_at'])}")
            with badge:
                st.markdown(status_pill(row['status']), unsafe_allow_html=True)
            st.write(row['description'])
            urgency, assignee, incident = st.columns(3)
            urgency.caption('Urgency')
            urgency.write(row.get('urgency') or '3 - Low')
            assignee.caption('Assigned to')
            assignee.write(row.get('assignee') or 'IT Service Desk')
            incident.caption('Related incident')
            incident.write(row.get('incident_id') or '—')
            if request_page:
                st.page_link(request_page, label='View request details', query_params={'id': row['id']})
    st.page_link(chat_page, label='Get help with another issue')


def request_detail(employee_id, requests_page, chat_page):
    ticket_id = (st.query_params.get('id') or '').strip()
    ticket = store.get_ticket(ticket_id, employee_id) if ticket_id else None
    if not ticket:
        st.markdown('<div class="eyebrow">MY REQUEST</div>', unsafe_allow_html=True)
        st.title('Request not found')
        st.caption('This request does not exist or belongs to another employee.')
        st.page_link(requests_page, label='Back to My requests')
        return
    caller = employee_name(ticket['employee_id'])
    st.markdown('<div class="eyebrow">MY REQUEST</div>', unsafe_allow_html=True)
    st.title(ticket['title'])
    st.markdown(f"{status_pill(ticket['status'])} <span class='request-meta'>{ticket['id']} · Created {friendly_time(ticket['created_at'])} · Updated {friendly_time(ticket['updated_at'])}</span>", unsafe_allow_html=True)
    caller_col, urgency_col, assignee_col, incident_col = st.columns(4)
    caller_col.caption('Caller')
    caller_col.write(caller)
    urgency_col.caption('Urgency')
    urgency_col.write(ticket.get('urgency') or '3 - Low')
    assignee_col.caption('Assigned to')
    assignee_col.write(ticket.get('assignee') or 'IT Service Desk')
    incident_col.caption('Related incident')
    incident_col.write(ticket.get('incident_id') or '—')

    st.markdown('**What is happening**')
    st.write(ticket['description'])

    with st.container(border=True):
        st.markdown('**Activity**')
        events = store.ticket_updates(ticket['id'])
        if not events:
            st.caption('No activity recorded yet.')
        for event in events:
            st.markdown(f"**{event['actor']}** · {friendly_time(event['created_at'])}")
            st.write(event['message'])
            st.divider()
        with st.form('ticket_note_' + ticket['id']):
            note = st.text_area('Add a comment', max_chars=2000, height=90,
                                placeholder='Share anything that changed or that IT should know.')
            if st.form_submit_button('Post comment'):
                try:
                    store.add_ticket_note(ticket['id'], caller, note)
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))

    action, _ = st.columns([1.4, 2])
    with action:
        if ticket['status'] != 'resolved':
            if st.button('Mark as resolved', type='primary', use_container_width=True):
                store.update_ticket(ticket['id'], 'resolved', actor=caller, note='Marked as resolved by the employee.')
                st.rerun()
        else:
            if st.button('Reopen request', use_container_width=True):
                store.update_ticket(ticket['id'], 'open', actor=caller, note='Reopened by the employee.')
                st.rerun()
    st.page_link(requests_page, label='Back to My requests')
    st.page_link(chat_page, label='Ask the IT assistant about this request')
