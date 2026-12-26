"""정리한 본문 HTML 을 읽기 쉬운 마크다운으로 바꾼다. 에이전트가 이 글을 읽고 번역한다."""
import re

from bs4 import BeautifulSoup, Comment, NavigableString

HEADING_LEVELS = {'h1': 2, 'h2': 2, 'h3': 3, 'h4': 4, 'h5': 4, 'h6': 4}
BLOCK_TAGS = (
    'p', 'div', 'section', 'article', 'main', 'figure', 'figcaption', 'ul', 'ol', 'blockquote', 'table', 'pre', 'hr',
    'details', 'summary', 'dl', 'dt', 'dd', *HEADING_LEVELS,
)
LIST_TAGS = ('ul', 'ol')
SKIPPED_TAGS = ('script', 'style', 'template')
WRAPPERS = {'strong': '**', 'b': '**', 'em': '*', 'i': '*', 'code': '`'}
DEAD_LINK_PREFIXES = ('#', 'javascript:')
IMAGE_ONLY = re.compile(r'^(?:!\[[^\]]*\]\([^)]*\)\s*)+$')


def is_block(node):
    name = getattr(node, 'name', None)
    return bool(name) and (name in BLOCK_TAGS or node.find(BLOCK_TAGS) is not None)


def wrapped(text, mark):
    """굵게, 기울임 표시다. 표시 안쪽에 빈칸이 닿으면 깨지므로 빈칸은 바깥에 둔다."""
    core = text.strip()
    if not core:
        return text
    lead, tail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
    return f'{lead}{mark}{core}{mark}{tail}'


def link(node):
    text = inline_of(node).replace('\n', ' ')
    core = text.strip()
    href = str(node.get('href') or '').strip()
    if not core or not href or href.startswith(DEAD_LINK_PREFIXES) or IMAGE_ONLY.match(core):
        return text
    return text.replace(core, f'[{core}]({href})', 1)


def image(node):
    src = str(node.get('src') or '').strip()
    alt = re.sub(r'[\[\]\s]+', ' ', str(node.get('alt') or '')).strip()
    return f'![{alt}]({src})' if src else ''


def inline(node):
    """글줄 안의 조각 하나다."""
    if isinstance(node, Comment):
        return ''
    if isinstance(node, NavigableString):
        return re.sub(r'\s+', ' ', str(node))
    if node.name in SKIPPED_TAGS:
        return ''
    if node.name == 'br':
        return '\n'
    if node.name == 'img':
        return image(node)
    if node.name == 'a':
        return link(node)
    if node.name in WRAPPERS:
        return wrapped(inline_of(node), WRAPPERS[node.name])
    return inline_of(node)


def inline_of(node):
    return ''.join(inline(child) for child in node.children)


def tidy_lines(text):
    lines = (re.sub(r' {2,}', ' ', line).strip() for line in text.split('\n'))
    return '\n'.join(line for line in lines if line)


def blocks_of(node):
    """이 조각 아래의 문단들이다. 글줄 조각은 이어 붙여 문단 하나로 만든다."""
    run = []
    for child in node.children:
        if is_block(child):
            yield tidy_lines(''.join(run))
            run = []
            yield from block(child)
        else:
            run.append(inline(child))
    yield tidy_lines(''.join(run))


def list_lines(node, depth=0):
    lines = []
    for number, item in enumerate(node.find_all('li', recursive=False), start=1):
        nested = item.find_all(LIST_TAGS, recursive=False)
        for inner in nested:
            inner.extract()
        marker = f'{number}. ' if node.name == 'ol' else '- '
        text = ' '.join(part for part in blocks_of(item) if part).replace('\n', ' ')
        lines.append('  ' * depth + marker + text)
        for inner in nested:
            lines.extend(list_lines(inner, depth + 1))
    return lines


def table_lines(node):
    rows = [[inline_of(cell).replace('|', '/').replace('\n', ' ').strip() for cell in row.find_all(['th', 'td'])] for row in node.find_all('tr')]
    rows = [row for row in rows if row]
    if not rows:
        return []
    lines = ['| ' + ' | '.join(row) + ' |' for row in rows]
    return [lines[0], '|' + ' --- |' * len(rows[0]), *lines[1:]]


def quoted(node):
    inner = '\n\n'.join(part for part in blocks_of(node) if part)
    return '\n'.join(('> ' + line).rstrip() for line in inner.split('\n'))


def block(node):
    """블록 조각 하나가 내는 문단들이다."""
    name = node.name
    if name in HEADING_LEVELS:
        title = tidy_lines(inline_of(node)).replace('\n', ' ')
        yield '#' * HEADING_LEVELS[name] + ' ' + title if title else ''
    elif name in LIST_TAGS:
        yield '\n'.join(list_lines(node))
    elif name == 'table':
        yield '\n'.join(table_lines(node))
    elif name == 'blockquote':
        yield quoted(node)
    elif name == 'pre':
        yield '```\n' + node.get_text().strip('\n') + '\n```'
    elif name == 'hr':
        yield '---'
    elif name == 'figcaption':
        yield wrapped(tidy_lines(inline_of(node)).replace('\n', ' '), '*')
    else:
        yield from blocks_of(node)


def to_markdown(content_html):
    """본문 HTML 의 마크다운이다."""
    soup = BeautifulSoup(content_html or '', 'html.parser')
    return '\n\n'.join(part for part in blocks_of(soup) if part.strip()).strip()
