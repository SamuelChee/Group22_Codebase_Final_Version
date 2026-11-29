"""Locally bundled Lucide assets, used without a JavaScript or CDN dependency."""
import base64
from pathlib import Path

ASSETS = Path(__file__).resolve().parents[1] / 'assets' / 'icons'


def svg(name):
    return (ASSETS / (name + '.svg')).read_text(encoding='utf-8').replace('currentColor', '#294d70')


def uri(name):
    return 'data:image/svg+xml;base64,' + base64.b64encode(svg(name).encode()).decode()


def navigation_css():
    rules = []
    for path, name in [('/', 'message-square'), ('/support', 'layout-dashboard'), ('/status', 'activity')]:
        rules.append(f'''[data-testid="stSidebar"] a[href$="{path}"]::before {{
            content:""; display:inline-block; width:18px; height:18px; margin-right:9px;
            background:url("{uri(name)}") center/contain no-repeat; flex-shrink:0;
        }}''')
    return '<style>' + '\n'.join(rules) + '</style>'
