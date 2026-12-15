"""Собрать скачиваемый HTML-клиент с адресом запущенного сервера."""
from pathlib import Path
import argparse
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent


def build(server_origin: str, destination: Path) -> None:
    parts = urlsplit(server_origin)
    if parts.scheme not in ('http', 'https') or not parts.netloc or parts.path not in ('', '/') or parts.query or parts.fragment:
        raise ValueError('Нужен адрес сервера вида https://example.com')
    origin = f'{parts.scheme}://{parts.netloc}'
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    css = (ROOT / 'static/xterm.css').read_text(encoding='utf-8')
    xterm = (ROOT / 'static/xterm.js').read_text(encoding='utf-8')
    fit = (ROOT / 'static/xterm-addon-fit.js').read_text(encoding='utf-8')
    def script(js: str) -> str:
        # Встроенный скрипт не должен преждевременно закрывать тег HTML.
        return '<script>\n' + js.replace('</script', '<\\/script') + '\n</script>'
    html = html.replace('__STANDALONE_SERVER_ORIGIN__', origin, 1)
    html = html.replace('<link rel="stylesheet" href="/static/xterm.css">', '<style>\n' + css + '\n</style>', 1)
    html = html.replace('<script src="/static/xterm.js"></script>', script(xterm), 1)
    html = html.replace('<script src="/static/xterm-addon-fit.js"></script>', script(fit), 1)
    destination.write_text(html, encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origin', help='Адрес сервера, доступный из браузера')
    parser.add_argument('destination', nargs='?', default='Podzemelye-i-pelmeni.html', type=Path)
    args = parser.parse_args()
    build(args.origin, args.destination)
