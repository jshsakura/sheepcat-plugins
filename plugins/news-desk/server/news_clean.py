"""기사 본문 HTML 을 정리한다. 단추와 추천 묶음을 지우고, 영상은 링크로 바꾸고, 사진과 링크 주소를 바로잡는다."""
import html
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from news_noise import carries_most_of_body, is_noise

STRUCTURE_PATTERN = re.compile(r'<(?:/?html|/?body|/?head|/?meta|/?link|/?title|/?!doctype)[^>]*>', re.IGNORECASE)
YOUTUBE_HOSTS = r'(?:youtube(?:-nocookie)?\.com|m\.youtube\.com|music\.youtube\.com)'
VIDEO_ID_PATTERNS = (
    re.compile(YOUTUBE_HOSTS + r'/watch\?(?:[^#]*&)?v=([A-Za-z0-9_-]{11})(?:&|#|$)'),
    re.compile(YOUTUBE_HOSTS + r'/(?:embed|v|shorts|live)/([A-Za-z0-9_-]{11})(?:[?&#/]|$)'),
    re.compile(r'youtu\.be/([A-Za-z0-9_-]{11})(?:[?&#/]|$)'),
)
VIDEO_ID_PATTERN = re.compile(r'^[A-Za-z0-9_-]{11}$')
CREDIT_PATTERN = re.compile(r'(?i)^\s*(image|photo|picture|credit|source|screenshot|©|via)\s*[:\-–—]')
HEAD_TAGS = ('link', 'meta', 'title', 'style', 'script', 'noscript', 'svg')
REMOVED_TAGS = ('script', 'style', 'noscript', 'form', 'button', 'nav', 'footer', 'iframe', 'embed', 'object', 'video', 'audio')
BLOCK_TAGS = ('p', 'div', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'ul', 'ol', 'blockquote')
PLAYER_TAGS = ('iframe', 'video', 'embed', 'object')
PLAYER_CLASS_TOKENS = ('youtube', 'video', 'embed', 'player', 'for-mobile')
EXPAND_SELECTORS = ('[class*=expand-button]', '[class*=icon-expand]')
LAZY_IMAGE_ATTRIBUTES = ('data-src', 'data-lazy-src', 'data-lazy', 'data-original')
TRACKER_TOKENS = ('data:', '1x1', 'pixel', 'tracking')
KEPT_IMAGE_ATTRIBUTES = ('src', 'alt', 'width', 'height')
ABSOLUTE_PREFIXES = ('http://', 'https://', 'mailto:', '#', 'javascript:')
VIDEO_LINK_CLASS = 'video-info-box'
VIDEO_TEXT_LIMIT = 200
VIDEO_TITLE_CHARS = 120
MIN_CAPTION_CHARS = 5


def youtube_id(url):
    return next((found.group(1) for found in (pattern.search(url or '') for pattern in VIDEO_ID_PATTERNS) if found), None)


def is_tracker(src):
    return not src or any(token in src.lower() for token in TRACKER_TOKENS)


def lift_noscript_images(soup):
    """늦게 뜨는 사진은 진짜 주소가 noscript 안에 있다. noscript 를 지우기 전에 꺼낸다."""
    for noscript in soup.find_all('noscript'):
        for image in BeautifulSoup(noscript.decode_contents(), 'html.parser').find_all('img', src=True):
            if not is_tracker(str(image['src']).strip()):
                noscript.insert_before(image)


def video_url_of(element):
    """이 조각이 직접 가리키는 영상 주소다. 링크(a)는 그대로 두면 되므로 보지 않는다."""
    video_id = str(element.get('data-videoid') or element.get('data-yt-video-token') or '').strip()
    if VIDEO_ID_PATTERN.match(video_id):
        return f'https://www.youtube.com/watch?v={video_id}'
    for frame in (element, *element.find_all('iframe', recursive=False)):
        for name in ('src', 'data-src', 'data-url'):
            found = youtube_id(str(frame.get(name) or ''))
            if found:
                return f'https://www.youtube.com/watch?v={found}'
    return None


def text_beside_player(element):
    """영상 조각 안에 영상이 아닌 글이 얼마나 있는가."""
    parts = []
    for child in element.children:
        name = getattr(child, 'name', None)
        if name is None:
            parts.append(str(child).strip())
        elif name not in PLAYER_TAGS and not any(token in ' '.join(child.get('class') or []).lower() for token in PLAYER_CLASS_TOKENS):
            parts.append(child.get_text(strip=True))
    return ''.join(parts)


def video_link(soup, url, title):
    link = BeautifulSoup(f'<p class="{VIDEO_LINK_CLASS}"><a href="{html.escape(url, quote=True)}">{html.escape(title)}</a></p>', 'html.parser')
    return link.find('p')


def keep_videos_as_links(soup):
    """영상 틀은 아래에서 지워진다. 그 전에 영상 주소를 링크 한 줄로 남긴다. 새로 넣은 링크의 id 묶음을 준다."""
    kept, replaced = set(), set()
    for element in list(soup.find_all(True)):
        if id(element) in replaced or element.name == 'a':
            continue
        url = video_url_of(element)
        if not url or len(text_beside_player(element)) > VIDEO_TEXT_LIMIT:
            continue
        target = element
        if target.name == 'iframe' and target.parent is not None and target.parent.name and len(target.parent.find_all(True)) == 1:
            target = target.parent
        if target.parent is None:
            continue
        title = target.get('title') or target.get_text(' ', strip=True)[:VIDEO_TITLE_CHARS] or 'Video'
        replacement = video_link(soup, url, title)
        replaced.update(id(child) for child in target.find_all(True))
        target.replace_with(replacement)
        kept.update(id(node) for node in (replacement, *replacement.find_all(True)))
    return kept


def drop_noise(soup, kept):
    for element in soup.find_all(True):
        if element.decomposed or id(element) in kept:
            continue
        if element.name in REMOVED_TAGS or (is_noise(element) and not carries_most_of_body(element, soup)):
            element.decompose()


def flatten_pictures(soup):
    for picture in soup.find_all('picture'):
        image = picture.find('img')
        source = picture.find('source')
        srcset = str((source.get('srcset') or source.get('data-srcset') or '') if source else '')
        first = srcset.split(',')[0].split()
        if image:
            picture.replace_with(image)
        elif first:
            picture.replace_with(soup.new_tag('img', src=first[0]))
        else:
            picture.decompose()


def unwrap_block_links(soup, kept):
    """글 전체를 링크로 감싼 것을 푼다. 유튜브 링크는 두어야 한다."""
    for anchor in list(soup.find_all('a')):
        href = str(anchor.get('href') or '').lower()
        if id(anchor) in kept or 'youtube.com' in href or 'youtu.be' in href:
            continue
        if any(getattr(child, 'name', None) in BLOCK_TAGS for child in anchor.children):
            anchor.unwrap()


def drop_hidden_and_styles(soup):
    for selector in EXPAND_SELECTORS:
        for element in soup.select(selector):
            if not element.decomposed:
                element.decompose()
    for element in list(soup.find_all(style=True)):
        if element.decomposed:
            continue
        style = str(element.get('style') or '').lower()
        if 'display' in style and 'none' in style:
            element.decompose()
        else:
            del element['style']


def image_source(image):
    lazy = next((image.get(name) for name in LAZY_IMAGE_ATTRIBUTES if image.get(name)), None)
    from_set = next(iter(str(image.get('data-srcset') or '').split()), '')
    return str(lazy or from_set or image.get('src') or '').strip()


def normalize_images(soup, base_url):
    for image in soup.find_all('img'):
        src = image_source(image)
        if is_tracker(src) or 'gravatar.com' in src.lower():
            image.decompose()
            continue
        image['src'] = urljoin(base_url, src)
        for name in [name for name in image.attrs if name not in KEPT_IMAGE_ATTRIBUTES]:
            del image[name]


def drop_credit_captions(soup):
    for caption in list(soup.find_all('figcaption')):
        text = caption.get_text(strip=True)
        if CREDIT_PATTERN.search(text) or len(text) < MIN_CAPTION_CHARS:
            caption.decompose()


def absolutize_links(soup, base_url):
    for anchor in soup.find_all('a', href=True):
        href = str(anchor['href']).strip()
        if href and not href.startswith(ABSOLUTE_PREFIXES):
            anchor['href'] = urljoin(base_url, href)


def clean_html(content_html, base_url):
    """정리한 본문 HTML 이다. 남는 것이 없으면 빈 글이다."""
    if not content_html:
        return ''
    soup = BeautifulSoup(STRUCTURE_PATTERN.sub('', content_html).strip(), 'html.parser')
    lift_noscript_images(soup)
    for element in soup.find_all(HEAD_TAGS):
        if not element.decomposed:
            element.decompose()
    kept = keep_videos_as_links(soup)
    drop_noise(soup, kept)
    flatten_pictures(soup)
    unwrap_block_links(soup, kept)
    drop_hidden_and_styles(soup)
    normalize_images(soup, base_url)
    drop_credit_captions(soup)
    absolutize_links(soup, base_url)
    return re.sub(r'\n{4,}', '\n\n\n', STRUCTURE_PATTERN.sub('', str(soup))).strip()
