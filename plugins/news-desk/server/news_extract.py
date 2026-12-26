"""피드와 기사 쪽에서 글을 뽑는다. 요청은 하지 않고, 받은 글자만 다룬다."""
import calendar
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit

import feedparser
from bs4 import BeautifulSoup

from news_clean import clean_html, lift_noscript_images
from news_noise import carries_most_of_body

AD_SELECTORS = (
    'script', 'style', 'noscript',
    'iframe:not([src*="youtube"]):not([src*="youtu.be"]):not([data-src*="youtube"]):not([data-src*="youtu.be"])',
    'nav', 'header', 'footer', 'aside',
    '[class*="ad-"]', '[class*="-ad"]', '[class*="ads-"]', '[id*="ad-"]', '[id*="-ad"]', '[class*="advertisement"]',
    '[class*="sponsored"]', '[class*="promo"]', '.sidebar', '[class*="sidebar"]:not(body):not(html)',
    '[class*="newsletter"]', '[class*="subscribe"]', '[class*="social-share"]', '[class*="share-buttons"]', '[class*="share-bar"]',
    '[class*="comment"]', '[class*="outbrain"]', '[class*="taboola"]', '[class*="sns"]',
    '[class*="utility"]', '[id*="utility"]', '[data-component-name*="Utility"]', '[class*="toolbar"]',
    '[class*="watch-on-iframe"]', '[class*="slice-container-person"]', '[class*="article-continues-below"]',
    '[class*="person__bio"]', '[class*="person--separator"]',
    "figure.wp-block-embed:not(:has(iframe[src*='youtube'])):not(:has(iframe[src*='youtu.be']))",
    '[class*="hawk-root"]', '[class*="van_vid_carousel"]', '[class*="paywall"]', '[data-component*="Recirculation"]',
)
ARTICLE_SELECTORS = (
    'article', 'main', '[role="main"]', '[class*="ArticleBody_articleBody"]', '[class*="ArticleDetailBody_articleBody"]',
    '[class*="Article_body"]', '.article-body', '.article-content', '.article__body', 'section.article-page', 'div.article-content',
    'article.article-container', '.post-content', '.post-body', '.entry-content', '.content-body', '.story-body', '.news-body',
    '.articleBody', '.newsBody', '#article-body', '#content-body',
)
THUMBNAIL_METAS = ('og:image', 'twitter:image')
OUTSIDE_TAGS = ('dialog', 'aside', 'nav', 'footer', 'header')
OUTSIDE_CLASS_TOKENS = (
    'featured-game', 'shelf-card', 'polygon-nl', 'w-display-card', 'login', 'signin', 'signup', 'newsletter', 'subscribe', 'promo',
    'ad-', 'advert', 'modal', 'popup', 'share', 'social', 'sidebar', 'related', 'recommended', 'trending', 'comment', 'footer',
    'header', 'nav-', 'cookie', 'consent', 'gdpr', 'paywall', 'metered', 'sticky', 'floating', 'overlay', 'interstitial', 'lightbox',
    'carousel', 'slider-', 'breadcrumb', 'pagination', 'page-nav', 'author-', 'bio-', 'byline', 'outbrain', 'taboola', 'disqus', 'zergnet',
)
MIN_AREA_CHARS = 150
MIN_FALLBACK_AREA_CHARS = 50


def plain_text(content_html):
    return re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', content_html or '')).strip()


def text_length(content_html):
    """HTML 에서 글자만 센 길이다."""
    return len(plain_text(content_html))


def remove_ads(area, selectors):
    """본문 영역 안의 광고와 단추를 지운다. 본문 대부분을 담은 조각은 이름이 광고 같아도 남긴다."""
    for selector in selectors:
        try:
            matches = area.select(selector)
        except Exception:  # 고르는 식 하나가 틀려도 나머지는 이어서 본다
            continue
        for element in matches:
            if not element.decomposed and not carries_most_of_body(element, area):
                element.decompose()


def thumbnail_of(soup):
    for name in THUMBNAIL_METAS:
        meta = soup.find('meta', property=name) or soup.find('meta', attrs={'name': name})
        if meta and meta.get('content'):
            return str(meta['content']).strip()
    return None


def article_area(soup, selectors):
    """본문 후보 가운데 글이 가장 긴 것이다. 사진만 있는 추천 묶음이 본문으로 잡히지 않게 글 길이로 고른다."""
    candidates = [found for found in (soup.select_one(selector) for selector in selectors) if found]
    sized = [(len(candidate.get_text(strip=True)), candidate) for candidate in candidates]
    best = max(sized, key=lambda pair: pair[0], default=(0, None))
    if best[0] > MIN_AREA_CHARS:
        return best[1]
    return next((candidate for size, candidate in sized if size > MIN_FALLBACK_AREA_CHARS), None) or soup.find('body')


def extract_article(page_html, url, selectors=None, extra_ads=()):
    """기사 쪽 하나에서 (본문 HTML, 대표 사진 주소) 를 뽑는다. 못 뽑으면 본문은 빈 글이다."""
    if not page_html:
        return '', None
    soup = BeautifulSoup(page_html, 'html.parser')
    thumbnail = thumbnail_of(soup)
    # 본문 영역을 먼저 고르고 그 안에서만 광고를 지운다. 먼저 지우면 부모의 클래스 이름 때문에 본문이 통째로 사라진다
    area = article_area(soup, selectors or ARTICLE_SELECTORS)
    if area is None:
        return '', thumbnail
    lift_noscript_images(area)
    remove_ads(area, (*AD_SELECTORS, *extra_ads))
    content = clean_html(area.decode_contents(), url)
    if content and thumbnail:
        content = without_duplicate_lead_image(content, thumbnail)
    return content, thumbnail


def bare_url(url):
    parts = urlsplit((url or '').strip())
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path.rstrip('/'), '', ''))


def without_duplicate_lead_image(content, thumbnail):
    """본문 첫 조각이 대표 사진과 같은 사진 하나뿐이면 뺀다."""
    soup = BeautifulSoup(content, 'lxml')
    body = soup.find('body')
    first = next((child for child in (body.children if body else ()) if getattr(child, 'name', None) or str(child).strip()), None)
    if first is None or not getattr(first, 'name', None):
        return content
    images = first.find_all('img', src=True) if first.name != 'img' else [first]
    if len(images) != 1 or bare_url(str(images[0].get('src') or '')) != bare_url(thumbnail):
        return content
    caption = first.find('figcaption')
    caption_text = caption.get_text(' ', strip=True) if caption else ''
    if first.get_text(' ', strip=True).replace(caption_text, '', 1).strip():
        return content
    first.decompose()
    return body.decode_contents().strip()


def prune_outside_blocks(content_html):
    """추천 카드, 뉴스레터, 로그인 창처럼 글 밖의 것을 한 번 더 걷는다."""
    soup = BeautifulSoup(content_html, 'html.parser')
    for node in list(soup.find_all(True)):
        if node.decomposed:
            continue
        names = ' '.join(node.get('class') or []).lower()
        named_outside = bool(names) and any(token in names for token in OUTSIDE_CLASS_TOKENS) and not carries_most_of_body(node, soup)
        if node.name in OUTSIDE_TAGS or named_outside:
            node.decompose()
    return str(soup)


def published_of(entry):
    """글 올린 시각을 UTC ISO 글로 준다. 못 읽으면 None 이다."""
    for name in ('published_parsed', 'updated_parsed'):
        if entry.get(name):
            return datetime.fromtimestamp(calendar.timegm(entry[name]), timezone.utc).isoformat(timespec='seconds')
    for name in ('published', 'updated'):
        try:
            moment = parsedate_to_datetime(entry.get(name) or '')
        except (TypeError, ValueError):
            continue
        return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(timezone.utc).isoformat(timespec='seconds')
    return None


def feed_thumbnail(entry):
    for media in entry.get('media_content') or []:
        if media.get('url') and media.get('medium', 'image') in ('image', ''):
            return media['url']
    for media in entry.get('media_thumbnail') or []:
        if media.get('url'):
            return media['url']
    for enclosure in entry.get('enclosures') or []:
        if str(enclosure.get('type', '')).startswith('image/'):
            return enclosure.get('href') or enclosure.get('url')
    return None


def feed_content(entry):
    blocks = entry.get('content')
    first = blocks[0] if isinstance(blocks, list) and blocks else {}
    return str((first.get('value') if isinstance(first, dict) else '') or entry.get('summary') or '')


def parse_feed(feed_text, limit):
    """피드 글자에서 앞의 limit 개 글을 뽑는다."""
    entries = []
    for entry in feedparser.parse(feed_text).entries[:limit]:
        link, raw = str(entry.get('link') or ''), feed_content(entry)
        entries.append({
            'title': str(entry.get('title') or '').strip(),
            'link': link,
            'guid': str(entry.get('id') or link),
            'author': str(entry.get('author') or entry.get('dc_creator') or '').strip(),
            'published': published_of(entry),
            'content': clean_html(raw, link) or plain_text(raw),
            'thumbnail_url': feed_thumbnail(entry),
        })
    return entries
