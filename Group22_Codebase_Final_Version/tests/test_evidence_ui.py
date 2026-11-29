import unittest
import os
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from support import evidence_ui as ui


class EvidencePreviewTests(unittest.TestCase):
    def test_demo_preview_copy_is_concise_and_development_retains_diagnostics(self):
        text = '\n\n'.join('Paragraph ' + str(index) + ' ' + 'word ' * 65 for index in range(6))
        script = f'from support import evidence_ui\nevidence_ui.render({text!r}, "guide.md")'
        for mode in ('demo', 'development'):
            with self.subTest(mode=mode), patch.dict(os.environ, {'SMARTIT_UI_MODE': mode}):
                app = AppTest.from_string(script).run()
                self.assertFalse(app.exception)
                if mode == 'demo':
                    self.assertTrue(any(item.value == 'Article preview. Read the full excerpt for all steps and precautions.'
                                        for item in app.caption))
                    self.assertTrue(any(item.label == 'Read full excerpt' for item in app.expander))
                    self.assertFalse(any('Reading preview' in item.value for item in app.caption))
                else:
                    self.assertTrue(any('not a complete procedure' in item.value for item in app.caption))
                    self.assertTrue(any(item.label == 'Full supplied excerpt' for item in app.expander))
                self.assertEqual(app.text[0].value, text.rstrip())

    def test_short_markdown_is_not_changed(self):
        text = '# Symptom\n\n1. Check the status.\n2. Do not disable the firewall.\n'
        result = ui.preview(text, 'guide.md', 'status')
        self.assertEqual(result.text, text)
        self.assertEqual(result.format, 'markdown')
        self.assertFalse(result.shortened)

    def test_long_markdown_selects_complete_query_blocks_in_source_order(self):
        unrelated = ['Unrelated background ' + ('word ' * 65) + str(index) for index in range(5)]
        relevant = ['The fictional portal requires a current demo session.',
                    'If the portal fails, ask the demo operator; do not disable certificate checks.']
        text = '# Guide\n\n' + '\n\n'.join(unrelated[:2] + relevant + unrelated[2:])
        result = ui.preview(text, 'guide.md', 'portal session fails')
        self.assertTrue(result.shortened)
        self.assertEqual(result.text, '\n\n'.join(relevant))
        self.assertLessEqual(len(result.text), ui.PREVIEW_LIMIT)
        self.assertTrue(all(block in text for block in result.text.split('\n\n')))

    def test_plain_text_and_extracted_document_text_are_supported(self):
        text = 'Device status\n\nCheck the display.\nDo not restart shared equipment.'
        for source in ('readme.txt', 'extracted.pdf', 'export.docx', 'unknown'):
            with self.subTest(source=source):
                result = ui.preview(text, source, 'display')
                self.assertEqual(result.text, text)
                self.assertEqual(result.format, 'text')
                self.assertFalse(result.shortened)

    def test_html_is_text_only_and_keeps_paragraphs_and_ordered_steps(self):
        text = ('<html><head><title>Hidden</title><style>body{}</style></head><body>'
                '<h2>Wi-Fi &amp; access</h2><p>Check <strong>the portal</strong>.</p>'
                '<ol><li>Open the demo network.</li><li>Keep certificate checks enabled.</li></ol>'
                '<script>alert(1)</script><img src="https://example.test/track">'
                '</body></html>')
        result = ui.preview(text, 'guide.html')
        self.assertEqual(result.format, 'text')
        self.assertIn('Wi-Fi & access', result.text)
        self.assertIn('1. Open the demo network.', result.text)
        self.assertIn('2. Keep certificate checks enabled.', result.text)
        self.assertNotIn('<', result.text)
        self.assertNotIn('alert', result.text)
        self.assertNotIn('https://', result.text)
        self.assertNotIn('Hidden', result.text)

    def test_fenced_commands_are_not_split_at_blank_lines(self):
        fenced = '```text\ncheck --demo\n\nnever --disable-protection\n```'
        self.assertIn(fenced, ui._blocks('# Command\n\n' + fenced + '\n\nWarning text.'))

    def test_oversized_blocks_are_not_cut_mid_instruction(self):
        text = 'Important instruction ' + 'x' * (ui.PREVIEW_LIMIT + 50)
        result = ui.preview(text, 'guide.txt', 'instruction')
        self.assertEqual(result.text, '')
        self.assertTrue(result.shortened)

    def test_empty_query_is_deterministic_and_does_not_invent_content(self):
        text = '\n\n'.join('Paragraph ' + str(index) + ' ' + 'word ' * 65 for index in range(6))
        first = ui.preview(text, 'plain.txt')
        self.assertEqual(first, ui.preview(text, 'plain.txt'))
        self.assertLessEqual(len(first.text), ui.PREVIEW_LIMIT)
        self.assertEqual(first.text, '\n\n'.join(text.split('\n\n')[:2]))

    def test_lists_tables_and_indented_code_keep_their_internal_boundaries(self):
        examples = ('1. Read the status.\n2. Do not restart shared services.',
                    '| Step | Action |\n| --- | --- |\n| 1 | Check the demo |',
                    '    check --demo\n    never --disable-protection')
        for text in examples:
            with self.subTest(text=text):
                self.assertIn(text, ui._blocks('Heading\n\n' + text + '\n\nClosing paragraph.'))
        numbered = ui.preview('<ol start="4"><li>Check.</li><li value="8">Stop.</li></ol>', 'steps.html')
        self.assertIn('4. Check.', numbered.text)
        self.assertIn('8. Stop.', numbered.text)

    def test_readable_views_use_safe_markdown_and_preserve_originals_in_collapsed_panels(self):
        markdown = '# Guide\n\n1. Read the status.\n2. Do not disable checks.'
        html = '<h2>Status</h2><p>Read the display &amp; stop.</p><script>do_not_execute()</script>'
        plain = 'Device status\n\nCheck the display on <demo> equipment.'
        script = ('from support import evidence_ui as ui\n'
                  f'ui.render({markdown!r}, "guide.md", "status")\n'
                  f'ui.render({html!r}, "guide.html", "status")\n'
                  f'ui.render({plain!r}, "extracted.pdf", "display")\n')
        app = AppTest.from_string(script).run()
        self.assertFalse(app.exception)
        self.assertEqual([item.value for item in app.text], [markdown, html, plain])
        self.assertTrue(any(item.value == markdown for item in app.markdown))
        self.assertFalse(any('do_not_execute' in item.value for item in app.markdown))
        self.assertTrue(all(not item.proto.allow_html for item in app.markdown))
        self.assertTrue(all(not item.proto.expanded for item in app.expander))
