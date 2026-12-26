"""본문이 아닌 조각을 가려내는 규칙이다. 저자 소개, 관련 글 묶음, 공유 단추를 잡는다.

클래스 이름으로 짐작하는 규칙은 틀릴 때가 있다. 그래서 본문 대부분을 담은 조각은 이름이 무엇이든 지우지 않는다.
"""
import re

AUTHOR_MARKERS = (
    'author-box', 'author-bio', 'author_bio', 'authorbio', 'author-avatar', 'author__avatar', 'author-card', 'author__',
    'byline', 'author-info', 'author-details', 'contributor-bio', 'slice-author', 'w-author', 'with-excerpt',
    'article-header-data', 'article-header-author',
)
NOISE_KEYWORDS = (
    'related', 'recommend', 'similar', 'share', 'social', 'subscribe', 'newsletter', 'comment', 'conversation', 'reply',
    'outbrain', 'taboola', 'promo', 'banner', 'sponsor', 'sns', 'paywall', 'utility-bar', 'utilitybar', 'hawk-',
    'in-content-ad', 'mpu', *AUTHOR_MARKERS,
)
NOISE_TEXTS = (
    '관련기사', '관련 기사', '연관기사', '연관 기사', '추천기사', '추천 기사', 'related posts', 'related post', 'more from steam',
    'read more', 'continue reading', 'you may also like', 'you may like', 'latest news', 'latest stories', 'more news',
    'more stories', 'recommended stories', 'article continues below', 'join the conversation', 'follow us',
    'preferred source on google', '공유', 'share', 'facebook', 'twitter', 'instagram', 'telegram', 'kakaotalk', '카카오톡', '링크 복사',
)
RECIRCULATION_TOKENS = ('related', 'recommend', 'trending', 'popular')
MARKED_ATTRIBUTES = ('id', 'class', 'aria-label', 'role', 'data-testid', 'data-track', 'data-analytics-id', 'data-component-name')
VIDEO_CLASSES = ('embedded-video-wrapper', 'embedded-video-container', 'video-info-box')
IMAGE_TAGS = ('img', 'picture', 'figure')
IMAGE_LINK_TOKENS = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '/images/', '/image/')
SHARE_LINK_TOKENS = ('share', '/intent/tweet', 'facebook', 'kakao')
CONTAINER_TAGS = ('div', 'section', 'aside', 'ul', 'ol')
TWEET_PATTERN = re.compile(r'https?://(?:www\.|mobile\.)?(?:twitter\.com|x\.com)/[A-Za-z0-9_]+/status/\d+', re.IGNORECASE)

# 본문으로 보는 선이다. 비중과 크기를 함께 본다. 비중만 보면 작은 쪽의 추천 묶음이, 크기만 보면 큰 옆단이 본문이 된다
BODY_SHARE = 0.70
BODY_MIN_CHARS = 1500
BODY_MIN_IMAGES = 6
LINK_LIST_MAX_CHARS = 800
LINK_LIST_SHARE = 0.68
LINK_PILE_MIN_LINKS = 4
LINK_PILE_MAX_CHARS = 1200


def carries_most_of_body(element, container):
    """이 조각이 글이나 사진의 대부분을 담고 있는가."""
    total_text, own_text = len(container.get_text(strip=True)), len(element.get_text(strip=True))
    if own_text >= BODY_MIN_CHARS and total_text and own_text > total_text * BODY_SHARE:
        return True
    total_images, own_images = len(container.find_all('img')), len(element.find_all('img'))
    return bool(own_images >= BODY_MIN_IMAGES and total_images and own_images > total_images * BODY_SHARE)


def marks_of(element):
    """판정에 쓰는 속성값을 소문자로 모은다."""
    found = []
    for name in MARKED_ATTRIBUTES:
        value = element.get(name)
        if isinstance(value, list):
            found.extend(str(part).lower() for part in value)
        elif value:
            found.append(str(value).lower())
    return found


def has_token(marks, tokens):
    return any(token in mark for mark in marks for token in tokens)


def is_share_control(element):
    """공유 단추나 SNS 링크인가. 트윗 본문으로 가는 링크는 지킨다."""
    if element.name not in ('a', 'button'):
        return False
    text = element.get_text(' ', strip=True).lower()
    href = str(element.get('href') or '').lower()
    if TWEET_PATTERN.search(href):
        return False
    if ('twitter.com/' in href or 'x.com/' in href) and '/share' not in href and '/intent/' not in href:
        return False
    return any(pattern in text for pattern in NOISE_TEXTS) or any(token in href for token in SHARE_LINK_TOKENS)


def is_link_pile(element, anchors):
    """관련 글이나 링크만 모아 둔 묶음인가."""
    if element.name not in CONTAINER_TAGS:
        return False
    total_text = element.get_text(' ', strip=True).lower()
    headings = [child.get_text(' ', strip=True).lower() for child in element.find_all(['h1', 'h2', 'h3', 'h4'], recursive=False)]
    paragraphs = element.find_all('p', recursive=False)
    if anchors and len(paragraphs) <= 1 and any(pattern in heading for heading in headings for pattern in NOISE_TEXTS):
        return True
    if any(pattern in total_text for pattern in NOISE_TEXTS) and not paragraphs and len(anchors) >= 2 and len(total_text) <= LINK_LIST_MAX_CHARS:
        return True
    labelled = [anchor for anchor in anchors if anchor.get_text(' ', strip=True)]
    if len(labelled) < 2 or len(paragraphs) >= 2:
        return False
    link_chars = len(' '.join(anchor.get_text(' ', strip=True) for anchor in labelled).strip())
    if total_text and link_chars / len(total_text) >= LINK_LIST_SHARE and len(total_text) <= LINK_LIST_MAX_CHARS:
        return True
    return len(labelled) >= LINK_PILE_MIN_LINKS and len(total_text) <= LINK_PILE_MAX_CHARS


def holds_image(element, anchors):
    """본문 사진이나 사진으로 가는 링크를 담고 있는가."""
    if element.find(IMAGE_TAGS):
        return True
    return any(token in str(anchor.get('href') or '').lower() for anchor in anchors for token in IMAGE_LINK_TOKENS)


def is_noise(element):
    """본문이 아닌 조각인가. 순서가 뜻을 가진다. 저자 소개와 추천 묶음은 사진이 있어도 지운다."""
    if any(name in (element.get('class') or []) for name in VIDEO_CLASSES):
        return False
    if element.get('data-slug') and element.get('data-transform'):
        return False
    marks = marks_of(element)
    if has_token(marks, AUTHOR_MARKERS) or has_token(marks, RECIRCULATION_TOKENS):
        return True
    anchors = element.find_all('a')
    if holds_image(element, anchors):
        return False
    return has_token(marks, NOISE_KEYWORDS) or is_share_control(element) or is_link_pile(element, anchors)
