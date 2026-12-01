"""Read-only administration view of news ingestion and publication decisions."""
from sqlalchemy import select

from .article_models import ArticleEntry, ArticleSource
from .home import HomeState
from .news_policy import cutoff, exam_subjects, news_categories, official_source, subject_mismatch
from .video_models import VideoEntry, VideoSource
from .videos import effective_video_status


def diagnostics(db):
    video_sources = {source.id: source for source in db.scalars(select(VideoSource))}
    article_sources = {source.id: source for source in db.scalars(select(ArticleSource))}
    sources = [
        {'id': s.id, 'name': s.name, 'kind': '视频', 'checked': s.checked, 'enabled': bool(s.enabled),
         'stage': '来源发现', 'message': s.error or ('检查完成' if s.checked else '等待检查'), 'failed': bool(s.error)}
        for s in video_sources.values()
    ] + [
        {'id': s.id, 'name': s.name, 'kind': '官网' if s.kind == 'official' else '公众号',
         'checked': s.checked, 'enabled': bool(s.enabled), 'stage': '来源发现与正文读取', 'message': s.message,
         'failed': any(term in s.message for term in ('失败', '不可访问', '不可读', '不可用', '未取得有效正文'))}
        for s in article_sources.values()
    ]
    preferences = {row.user_id: row.news for row in db.scalars(select(HomeState))}
    subject_cache = {}
    items = []
    for model, lookup in ((VideoEntry, video_sources), (ArticleEntry, article_sources)):
        is_video = model is VideoEntry
        rows = list(db.scalars(select(model).order_by(model.published.desc()).limit(160)))
        charters = set()
        if not is_video:
            charters = {
                row.user_id for row in rows if row.status == 'ready'
                and (source := lookup.get(row.source_id)) and source.kind == 'wechat'
                and official_source(source) and '深圳大学' in row.title and '招生章程' in row.title
            }
        for row in rows:
            source = lookup.get(row.source_id)
            official = not is_video and source is not None and official_source(source)
            categories = news_categories(row.title, source.name if source else '', official)
            if row.user_id not in subject_cache:
                subject_cache[row.user_id] = exam_subjects(db, row.user_id)
            mismatch = None if official else subject_mismatch(row.title, subject_cache[row.user_id])
            result = row.result
            status = effective_video_status(row.status, result, categories) if is_video else row.status
            stage = result.get('failure_stage')
            error = result.get('error', '')
            if error and not stage:
                if 'DownloadError' in error:
                    stage = '媒体获取'
                elif '支持性核验' in error:
                    stage = '摘要引文核验'
                elif '标题主题匹配' in error:
                    stage = '主题与引文提取'
                else:
                    stage = '旧记录未记录失败阶段'
            kind = 'video' if is_video else 'article'
            prefs = preferences.get(row.user_id, {})
            if not source:
                outcome, display_detail = '未展示', '关联来源不存在'
            elif not row.published:
                outcome, display_detail = '未展示', '没有可确认的发布日期'
            elif row.published < cutoff() and not official and result.get('keep_in_feed') is not True:
                outcome, display_detail = '未展示', '已超出近 7 天展示范围'
            elif mismatch:
                outcome, display_detail = '科目筛除', mismatch
            elif status in {'queued', 'processing', 'failed', 'off_subject'}:
                outcome, display_detail = '未展示', '仍在队列或待处理列表'
            elif not official and (prefs.get(f'{kind}:{row.id}', {}).get('hidden')
                                   or row.source_id in prefs.get('_reduced_sources', [])):
                outcome, display_detail = '偏好隐藏', '该账号隐藏了这条消息或减少了该来源'
            elif not is_video and source.kind == 'official' and row.user_id in charters and '深圳大学' in row.title and '招生章程' in row.title:
                outcome, display_detail = '作为补充链接', '已合并至官方公众号的招生章程'
            elif status == 'title_only':
                outcome, display_detail = '仅展示标题', '保留原文入口'
            else:
                outcome, display_detail = '可展示', '有摘要，进入每日消息候选'
            trace = list(result.get('trace', []))
            if not trace and stage:
                trace.append({'stage': stage, 'status': '失败', 'detail': error})
            if row.status == 'processing':
                trace.append({'stage': row.stage if is_video else '生成与核验', 'status': '处理中'})
            trace.append({'stage': '首页展示规则', 'status': outcome, 'detail': display_detail})
            items.append({'id': row.id, 'kind': '视频' if is_video else '官网' if source and source.kind == 'official' else '公众号',
                          'source': source.name if source else '', 'title': row.title, 'published': row.published,
                          'status': outcome, 'failure_stage': stage, 'error': error,
                          'has_issue': bool(error or row.status == 'failed' or any(step['status'] in {'失败', '降级'} for step in trace)),
                          'trace': trace, 'rejections': result.get('verification', {}).get('rejected', [])[:12]})
    return {'sources': sorted(sources, key=lambda s: s['checked'], reverse=True),
            'items': sorted(items, key=lambda item: item['published'], reverse=True)}
