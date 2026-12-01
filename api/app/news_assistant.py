"""Resolve owned daily-news context for the home assistant."""
from fastapi import HTTPException
from .article_models import ArticleEntry, ArticleSource
from .video_models import VideoEntry, VideoSource


def resolve(db, uid, selected):
    if not isinstance(selected, list) or not 1 <= len(selected) <= 3:
        raise HTTPException(422, '请选择 1–3 条每日信息')
    result = []
    seen = set()
    for item in selected:
        if not isinstance(item, dict) or item.get('kind') not in ('video', 'article') or not isinstance(item.get('id'), str):
            raise HTTPException(422, '消息选择无效')
        kind, identifier = item['kind'], item['id']
        if (kind, identifier) in seen:
            continue
        seen.add((kind, identifier))
        entry = db.get(VideoEntry if kind == 'video' else ArticleEntry, identifier)
        if not entry or entry.user_id != uid:
            raise HTTPException(404, '消息不存在')
        if entry.status not in ('ready','partial','title_only'):
            raise HTTPException(409, '这条消息尚无可解读内容')
        source = db.get(VideoSource if kind == 'video' else ArticleSource, entry.source_id)
        if not source or source.user_id != uid:
            raise HTTPException(404, '来源不存在')
        title_only = entry.status == 'title_only'
        data = entry.result or {}
        if kind == 'video':
            from .videos import spoken_summary
            text = '' if title_only else spoken_summary(data)
            quotes = [] if title_only else [str(p.get('quote', ''))[:500] for p in data.get('points', [])[:4] if isinstance(p, dict)]
            url = 'https://www.bilibili.com/video/' + entry.bvid + '?p=1'
        else:
            text = '' if title_only else str(data.get('summary') or '')
            quotes = [str(data.get('quote') or '')[:1600]] if not title_only else []
            url = entry.url
        body = ('标题：' + entry.title + '\n来源：' + source.name +
                '\n发布时间（Unix秒）：' + str(entry.published) +
                '\n可用摘要：' + (text[:2200] or '暂无，只取得标题，不能推测正文或视频内容。') +
                '\n已提取引文：' + '\n'.join(quotes))
        result.append({'evidence_id': kind + ':' + identifier, 'document_id': '', 'version': 1,
                       'physical_page': None, 'title': entry.title, 'text': body, 'url': url,
                       'source': 'daily_news', 'published': entry.published})
    return result


def source_links(db,uid,selected):
    from urllib.parse import urlparse
    result=[];seen=set()
    for item in (selected if isinstance(selected,list) else [])[:3]:
        if not isinstance(item,dict) or item.get('kind') not in ('video','article'):continue
        video=item['kind']=='video'
        entry=db.get(VideoEntry if video else ArticleEntry,item.get('id',''))
        if not entry or entry.user_id!=uid:continue
        source=db.get(VideoSource if video else ArticleSource,entry.source_id)
        if not source or source.user_id!=uid:continue
        url='https://www.bilibili.com/video/'+entry.bvid+'?p=1' if video else entry.url
        parsed=urlparse(url)
        if parsed.scheme not in ('http','https') or not parsed.netloc or url in seen:continue
        seen.add(url);result.append({'url':url,'title':entry.title})
    return result
