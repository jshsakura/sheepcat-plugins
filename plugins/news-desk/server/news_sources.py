"""수집원 표다. 사이트마다 다른 것은 값뿐이라 클래스 없이 표 하나로 둔다.

칸의 뜻:
  feed       RSS 주소
  prefix     글 고유 번호 앞에 붙는 이름
  author     글쓴이가 비었을 때 쓰는 이름
  selectors  본문 영역 후보 (앞이 먼저)
  ads        이 사이트에서만 더 지우는 것
  id_field   고유 번호를 뽑는 칸 (guid 또는 link)
  id_marker  이 글자 뒤가 번호다. 없으면 주소의 마지막 조각을 쓴다
  content    본문을 고르는 법 (news_collect.CONTENT_RULES 의 이름)
"""

WORDPRESS_ID = '?p='
ANCHOR_ID = '#article-'
GAMER_NETWORK_ADS = ('[class*="injection_placeholder"]', '[class*="article-continues"]', '[class*="slice-container"]')
HOOKSHOT_SELECTORS = ('div.body-text', 'section.body', 'article')
HOOKSHOT_ADS = ('header.article-header', 'section.footer', '[class*=related]', '[class*=trending]')


def source(name, title, feed, prefix, author, selectors, ads, id_field='guid', id_marker=None, content='best'):
    return {
        'name': name, 'title': title, 'feed': feed, 'prefix': prefix, 'author': author,
        'selectors': tuple(selectors), 'ads': tuple(ads), 'id_field': id_field, 'id_marker': id_marker, 'content': content,
    }


SOURCES = {row['name']: row for row in (
    source(
        'kotaku', 'Kotaku', 'https://kotaku.com/feed', 'kotaku_', 'Kotaku Staff',
        # .prose 만 잡으면 머리 사진(.featured)이 빠져서 article 전체를 잡고 아래를 지운다
        ['article'],
        ['[class*="byline"]', '[class*="author"]', '[class*="tags-"]', '[class*="related-links"]', '[class*="related-posts"]',
         '[class*="latest-post"]', '[class*="inbox"]', '[class*="newsletter"]', '[class*="recirc"]', '[class*="post-bottom"]', 'aside'],
        id_marker=WORDPRESS_ID),
    source(
        'pcgamer', 'PC Gamer', 'https://www.pcgamer.com/feeds.xml', 'pcgamer_', 'PC Gamer',
        ['#article-body', 'div[data-widget-type="contentparsed"] #article-body', 'article'],
        ['[class*="author-bio"]', '[class*="authorBio"]', '[class*="author__"]', '[class*="slice-author"]', '[class*="hawk-"]',
         '[class*="van_vid_carousel"]', '[class*="in-content-ad"]', '[id*="mpu"]', '[class*="topic"]', '[class*="Topic"]', 'figcaption']),
    source(
        'gamespot', 'GameSpot', 'https://www.gamespot.com/feeds/game-news/', 'gamespot_', 'GameSpot Staff',
        ['.content-entity-body', '.article-body', '.entry-content'],
        ['[class*="byline"]', '[class*="news-byline"]', '[class*="related-game"]', '[class*="see-more"]', '[class*="read-more"]',
         '[class*="featured-game"]', '.shelf-card', '.authors-section'],
        id_field='link', content='detailed'),
    source(
        'eurogamer', 'Eurogamer', 'https://www.eurogamer.net/feed', 'eurogamer_', 'Eurogamer',
        ['.article_body_content', '.article_body'], ['[class*="preferred-source"]']),
    source(
        'rockpapershotgun', 'Rock Paper Shotgun', 'https://www.rockpapershotgun.com/feed', 'rps_', 'RPS',
        ['.article_body_content', '.article_body', 'article'], GAMER_NETWORK_ADS),
    source(
        'polygon', 'Polygon', 'https://www.polygon.com/rss/index.xml', 'polygon_', 'Polygon',
        ['.article-content', '.entry-content', 'article'],
        ['[class*="related"]', '[class*="newsletter"]', '[class*="author"]', 'figcaption']),
    source(
        # 주소 끝의 빗금이 있어야 한다. 없으면 403 이 온다
        'destructoid', 'Destructoid', 'https://www.destructoid.com/feed/', 'destructoid_', 'Destructoid',
        ['.post-content', 'article .container', 'article'],
        ['[class*="author-"]', '[class*="post-meta"]', '[class*="entry-tags"]', '[class*="divider"]', 'section.author-card',
         '[class*="cbxwpbkmark"]', '.position-sticky', 'a[href="#top"]', '[class*="back-to-top"]',
         '[class*="author-avatar"]', '[class*="author-image"]', '[class*="author-photo"]', 'img.avatar'],
        id_marker=WORDPRESS_ID),
    source(
        'vg247', 'VG247', 'https://www.vg247.com/feed', 'vg247_', 'VG247',
        ['.article_body_content', '.article_body', 'article'], GAMER_NETWORK_ADS),
    source(
        'gamesradar', 'GamesRadar+', 'https://www.gamesradar.com/feeds.xml', 'gamesradar_', 'GamesRadar+',
        # 기본 article 은 추천 기사와 광고까지 담아서 #article-body 를 먼저 본다
        ['#article-body', 'article .article-body', 'article'],
        ['[class*="recommendation"]', '[class*="read-more"]', '[class*="slice-container"]', '[class*="popular-box"]',
         '[class*="van_vid_carousel"]', '[class*="latest-deals"]', '[class*="hawk-"]', 'figcaption']),
    source(
        'siliconera', 'Siliconera', 'https://www.siliconera.com/feed', 'siliconera_', 'Siliconera',
        ['.entry-content', '.post-content', 'article'],
        ['[class*="author-box"]', '[class*="author-avatar"]', '[class*="single-entry-section"]',
         '[class*="wp-block-embed"]:not(:has(iframe[src*="youtube"])):not(:has(iframe[src*="youtu.be"]))', '[class*="related"]', 'figcaption'],
        id_marker=WORDPRESS_ID),
    source(
        'pushsquare', 'Push Square', 'https://www.pushsquare.com/feeds/news', 'pushsquare_', 'Push Square',
        HOOKSHOT_SELECTORS, HOOKSHOT_ADS, id_marker=ANCHOR_ID),
    source(
        'purexbox', 'Pure Xbox', 'https://www.purexbox.com/feeds/news', 'purexbox_', 'Pure Xbox',
        HOOKSHOT_SELECTORS, HOOKSHOT_ADS, id_marker=ANCHOR_ID),
    source(
        'thegamer', 'TheGamer', 'https://www.thegamer.com/feed', 'thegamer_', 'TheGamer',
        ['.article-body', '.entry-content', 'article'],
        ['[class*="author-"]', '[class*="article-header-author"]', '[class*="w-article-header-author"]', '[class*="w-author"]',
         '[class*="article-header-data"]', '[class*="with-excerpt"]', '[class*="next-btn"]', '[class*="nav-next"]', '[class*="related"]',
         '[class*="display-card"]', '[class*="article-card"]', '[class*="w-display-card"]', '#article-waypoint', '[data-nosnippet]', 'figcaption']),
)}


def entry_id(row, entry):
    """피드 글 하나의 고유 번호다. 못 뽑으면 빈 글이다."""
    value = str(entry.get(row['id_field']) or '')
    if row['id_field'] == 'link':
        value = value.split('?')[0]
    marker = row['id_marker']
    if marker and marker in value:
        return value.split(marker)[-1]
    return value.rstrip('/').split('/')[-1]
