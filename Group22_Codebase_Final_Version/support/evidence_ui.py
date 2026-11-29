"""Reading previews only; original supplied text remains the citation record."""
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
import os
import re

import streamlit as st

from support.retrieval import tokens

PREVIEW_LIMIT = 1000
PREVIEW_BLOCKS = 2


class _HTMLText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = []
        self.lists: list[tuple[str, int]] = []

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'head', 'template'):
            self.hidden.append(tag)
        elif not self.hidden and tag in ('ul', 'ol'):
            start = dict(attrs).get('start') or '1'
            self.lists.append((tag, int(start) - 1 if re.fullmatch(r'[+-]?[0-9]+', start) else 0))
            self.parts.append('\n\n')
        elif not self.hidden and tag in ('p', 'div', 'section', 'article', 'h1', 'h2', 'h3', 'h4',
                                        'table', 'tr', 'blockquote', 'pre'):
            self.parts.append('\n\n')
        elif not self.hidden and tag == 'br':
            self.parts.append('\n')
        elif not self.hidden and tag == 'li':
            if self.lists and self.lists[-1][0] == 'ol':
                value = dict(attrs).get('value') or ''
                count = int(value) if re.fullmatch(r'[+-]?[0-9]+', value) else self.lists[-1][1] + 1
                self.lists[-1] = ('ol', count)
                self.parts.append(f'\n{count}. ')
            else:
                self.parts.append('\n- ')
        elif not self.hidden and tag in ('td', 'th'):
            self.parts.append(' | ')

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
        elif tag in ('ul', 'ol'):
            if self.lists:
                self.lists.pop()
            self.parts.append('\n\n')
        elif tag in ('p', 'div', 'section', 'article', 'h1', 'h2', 'h3', 'h4',
                     'ul', 'ol', 'table', 'tr', 'blockquote', 'pre'):
            self.parts.append('\n\n')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


@dataclass(frozen=True)
class Preview:
    text: str
    format: str
    shortened: bool


def _readable(text: str, source: str) -> tuple[str, str]:
    suffix = Path(source).suffix.lower()
    if suffix in ('.html', '.htm'):
        parser = _HTMLText()
        parser.feed(text)
        return re.sub(r'\n[ \t]*\n(?:[ \t]*\n)+', '\n\n', ''.join(parser.parts)).strip(), 'text'
    if suffix in ('.md', '.markdown'):
        return text, 'markdown'
    return text, 'text'


def _blocks(text: str) -> list[str]:
    blocks, current = [], []
    fence = None
    for line in text.splitlines(keepends=True):
        marker = re.match(r'^\s{0,3}(`{3,}|~{3,})', line)
        if marker:
            run = marker[1]
            if fence is None:
                fence = run
            elif run[0] == fence[0] and len(run) >= len(fence):
                fence = None
        if not line.strip() and fence is None:
            if current:
                blocks.append(''.join(current).strip('\r\n'))
                current = []
        else:
            current.append(line)
    if current:
        blocks.append(''.join(current).strip('\r\n'))
    return blocks


def preview(text: str, source: str, query: str = '') -> Preview:
    readable, kind = _readable(text, source)
    if len(readable) <= PREVIEW_LIMIT:
        return Preview(readable, kind, False)
    blocks = _blocks(readable)
    terms = tokens(query)
    ranked = sorted(range(len(blocks)), key=lambda index: (
        -len(tokens(blocks[index]) & terms), index))
    chosen, length = [], 0
    for index in ranked:
        block = blocks[index]
        if re.fullmatch(r'#{1,6}\s+[^\n]+', block):
            continue
        needed = len(block) + (2 if chosen else 0)
        if length + needed <= PREVIEW_LIMIT:
            chosen.append(index)
            length += needed
        if len(chosen) == PREVIEW_BLOCKS:
            break
    return Preview('\n\n'.join(blocks[index] for index in sorted(chosen)), kind, True)


def _render(text: str, kind: str):
    if kind == 'markdown':
        st.markdown(text, unsafe_allow_html=False)
    else:
        escaped = re.sub(r'([\\`*_\{\}\[\]<>()#+.!|~-])', r'\\\1', text)
        st.markdown(escaped.replace('\n', '  \n'), unsafe_allow_html=False)


def render(text: str, source: str, query: str = ''):
    selected = preview(text, source, query)
    development = st.session_state.get('presentation_mode', os.getenv('SMARTIT_UI_MODE', 'demo')) == 'development'
    if selected.shortened:
        st.caption('Reading preview · selected paragraphs, not a complete procedure. '
                   'Open the full excerpt for all steps, warnings, and qualifications.' if development else
                   'Article preview. Read the full excerpt for all steps and precautions.')
    elif development:
        st.caption('Reading view · formatting only; the original supplied text is available below.')
    if selected.text:
        _render(selected.text, selected.format)
    else:
        st.info('Open the full excerpt to read this article.')
    with st.expander('Full supplied excerpt' if development else 'Read full excerpt', expanded=False):
        readable, kind = _readable(text, source)
        _render(readable, kind)
        with st.expander('Original supplied text (unchanged)' if development else 'Source text', expanded=False):
            st.text(text)
