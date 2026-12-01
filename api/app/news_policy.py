"""Shared daily-news time policy, interpreted in Asia/Shanghai."""
from datetime import datetime, timezone, timedelta
import time
import re
import unicodedata

TZ=timezone(timedelta(hours=8))
OFFICIAL_ACCOUNTS={'研招网','微言教育','广东省教育考试院','深圳大学','深圳大学研究生院','深圳大学研究生招生','深圳大学建筑与城市规划学院'}


def due(checked, now=None):
    now=time.time() if now is None else now
    return not checked or datetime.fromtimestamp(checked,TZ).date()<datetime.fromtimestamp(now,TZ).date()


def cutoff(official=False,now=None):
    now=time.time() if now is None else now
    return int(datetime(datetime.fromtimestamp(now,TZ).year,1,1,tzinfo=TZ).timestamp()) if official else int(now-7*86400)


def official_source(source):
    return source.kind=='official' or bool(source.options.get('official')) or (source.kind=='wechat' and source.name in OFFICIAL_ACCOUNTS)

# Only classify titles with an explicit examination variant.
EXAM_SUBJECTS = ('数学一', '英语一', '思想政治理论', '803 测绘地理信息基础')
_VARIANT = r'\s*\(?\s*([一二三123])\s*\)?'
_ENGLISH = re.compile(r'英(?:语)?'+_VARIANT+r'(?![0-9轮])')
_MATH = re.compile(r'(?<![函参系指代多高])数(?:学)?'+_VARIANT+r'(?![0-9阶次重维元分项倍级种轮])')
_VARIANT_NUMBERS = {'一': 1, '二': 2, '三': 3, '1': 1, '2': 2, '3': 3}


def uses_szu_exam_subjects(profile):
    return bool(profile and profile.target_school == '深圳大学'
                and any(term in profile.major for term in ('081600', '地理信息', '测绘')))


def exam_subjects(db, user_id):
    from sqlalchemy import select
    from .models import LearningProfile

    profile = db.scalar(select(LearningProfile).where(LearningProfile.user_id == user_id))
    return EXAM_SUBJECTS if uses_szu_exam_subjects(profile) else ()


def news_categories(title, source='', official=False):
    if official:
        return ['official']
    title = unicodedata.normalize('NFKC', title)
    patterns = (
        ('math', r'考研数学|数学|高数|高等数学|线性代数|概率论|数理统计|无穷小|积分|导数|级数|行列式|数列'),
        ('english', r'英语|考研阅读|长难句|四六级|单词|词汇'),
        ('politics', r'考研政治|思想政治|政治理论|政治|马原|毛中特|史纲|思修|肖[四八]|肖秀荣'),
        ('major', r'专业课|(?<!\d)803(?!\d)|测绘|地理信息|遥感|\bGIS\b|空间数据库|数据挖掘|智慧城市'),
    )
    def classify(text):
        variants = {'math': _MATH, 'english': _ENGLISH}
        return [key for key, pattern in patterns if re.search(pattern, text, re.I)
                or (key in variants and variants[key].search(text))]
    return classify(title) or classify(unicodedata.normalize('NFKC', source)) or ['other']


def subject_mismatch(title, subjects):
    if not subjects:
        return None
    title = unicodedata.normalize('NFKC', title)
    english = {_VARIANT_NUMBERS[v] for v in _ENGLISH.findall(title)}
    math = {_VARIANT_NUMBERS[v] for v in _MATH.findall(title)}
    # Common titles such as "英二/一通用" abbreviate the second variant.
    for pattern, variants in ((_ENGLISH, english), (_MATH, math)):
        for match in re.finditer(pattern.pattern + r'\s*[/、]\s*([一二三123])(?![0-9])', title):
            variants.add(_VARIANT_NUMBERS[match[2]])
    for code, variant in (('201', 1), ('204', 2)):
        if re.search(r'(?<!\d)'+code+r'\s*英语', title):
            english.add(variant)
    for code, variant in (('301', 1), ('302', 2), ('303', 3)):
        if re.search(r'(?<!\d)'+code+r'\s*数学', title):
            math.add(variant)
    reasons = []
    if english == {2}:
        reasons.append('标题标明英语二，目标科目为英语一')
    if math and 1 not in math:
        names = '、'.join('数学' + {2: '二', 3: '三'}[variant] for variant in sorted(math))
        reasons.append(f'标题标明{names}，目标科目为数学一')
    course_codes = set(re.findall(r'专业课(?:科目|代码)\s*[:：]?\s*([4-9]\d{2})(?!\d)', title))
    course_codes.update(re.findall(r'专业课\s+([4-9]\d{2})(?!\d)(?=\s*(?:真题|大纲|统考|计算机|测绘)|\s*$)', title))
    course_codes.update(re.findall(r'(?<!\d)([4-9]\d{2})\s*专业课', title))
    if re.search(r'(?<!\d)408\s*计算机(?:学科|统考|专业基础)', title):
        course_codes.add('408')
    if course_codes and '803' not in course_codes and not re.search(r'(?<!\d)803(?!\d)', title):
        reasons.append(f"标题标明专业课{'、'.join(sorted(course_codes))}，目标科目为803")
    return '。'.join(reasons) if reasons else None
