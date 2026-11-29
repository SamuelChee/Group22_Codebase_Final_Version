"""Reference links attached to retrieved evidence.

The UI renders these with ``st.page_link`` so navigation stays inside the
Streamlit session instead of reloading the page and losing sign-in state.
"""
import re
from urllib.parse import quote


def _words(text):
    return [word for word in re.split(r'[^a-z0-9]+', (text or '').lower()) if len(word) > 2]


def references(sources, answer=''):
    """Ordered, de-duplicated document references for one assistant answer.

    When the answer names specific sources, only those are attached, so a
    weakly matching retrieval hit is not presented as supporting evidence.
    """
    seen, refs = set(), []
    for source in sources or []:
        name = (source or {}).get('source', '')
        if not name or name in seen:
            continue
        seen.add(name)
        refs.append({'source': name,
                     'title': source.get('title') or name,
                     'href': source.get('citation_url') or '/knowledge?article=' + quote(name, safe=''),
                     'origin_url': source.get('origin_url', ''),
                     'visibility': source.get('visibility', ''),
                     'retrieval': source.get('retrieval', '')})
    if answer and refs:
        text = answer.lower()
        answer_words = set(_words(answer))
        cited = []
        for ref in refs:
            title_words = _words(ref['title'])
            if ref['source'].lower() in text or ref['title'].lower() in text:
                cited.append(ref)
            elif title_words and sum(word in answer_words for word in title_words) >= max(2, round(len(title_words) * 0.6)):
                cited.append(ref)
        if cited:
            return cited
    return refs


def plain_links(sources, answer=''):
    """Markdown fallback for contexts without Streamlit widgets."""
    return [f"[{ref['title']}]({ref['href']})" for ref in references(sources, answer)]
