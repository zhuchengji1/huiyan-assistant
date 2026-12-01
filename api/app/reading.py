"""Read-only layout and stable source locations for the reading workbench."""
from functools import lru_cache
from pathlib import Path
import math
import re

import fitz
from docx import Document as WordDocument
from docx.oxml.ns import qn
from docx.table import Table
from docx.text.paragraph import Paragraph
from fastapi import HTTPException
from pptx import Presentation
from sqlalchemy import ForeignKey, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from .database import Base


class NoteDetail(Base):
    __tablename__ = 'reading_note_details'
    note_id: Mapped[str] = mapped_column(ForeignKey('saved_items.id'), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)


class ReadingLocation(Base):
    __tablename__ = 'reading_locations'
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id'), primary_key=True)
    block: Mapped[str] = mapped_column(String(30))


IMAGE_TYPES = {'image/png', 'image/jpeg', 'image/gif', 'image/webp'}


def kind(doc):
    if getattr(doc, 'media_type', '') == 'application/vnd.huiyan.slides+pdf':
        return 'slides'
    suffix = Path(doc.original_name).suffix.lower()
    return {'.pptx': 'slides', '.docx': 'article'}.get(suffix, 'pdf')


def normalized(text):
    return re.sub(r'\s+', '', text).casefold()


@lru_cache(maxsize=8)
def _preview_text(path):
    if not path:
        return []
    with fitz.open(path) as pdf:
        return [normalized(page.get_text()) for page in pdf]


@lru_cache(maxsize=8)
def _word_blocks(path, preview_path):
    document = WordDocument(path)
    pages = _preview_text(preview_path)
    blocks = []
    for index, element in enumerate(document.element.body):
        block_id = f'b{index}'
        if element.tag == qn('w:p'):
            paragraph = Paragraph(element, document)
            text = ''.join(run.text or '' for run in element.xpath('.//w:t'))
            images = []
            for ref in element.xpath('.//a:blip'):
                image_id = ref.get(qn('r:embed'))
                part = document.part.related_parts.get(image_id)
                if part and part.content_type in IMAGE_TYPES and image_id not in images:
                    images.append(image_id)
            if not text.strip() and not images:
                continue
            style_id = paragraph.style.style_id if paragraph.style else ''
            level = re.fullmatch(r'Heading([1-9])', style_id)
            outline = element.xpath('./w:pPr/w:outlineLvl')
            depth = int(level[1]) if level else (int(outline[0].get(qn('w:val'))) + 1 if outline else 0)
            block = {'id': block_id, 'kind': 'heading' if depth else 'paragraph',
                     'text': text, 'level': depth, 'images': images}
        elif element.tag == qn('w:tbl'):
            table = Table(element, document)
            rows = [[cell.text for cell in row.cells] for row in table.rows]
            text = '\n'.join('\t'.join(row) for row in rows)
            block = {'id': block_id, 'kind': 'table', 'rows': rows, 'text': text}
        else:
            continue
        sample = normalized(text)[:64]
        matches = [i for i, page_text in enumerate(pages, 1) if sample and sample in page_text]
        if len(matches) == 1:
            block['page'] = matches[0]
        blocks.append(block)
    return blocks


def word_blocks(doc):
    if kind(doc) != 'article':
        raise HTTPException(422, '只有 DOCX 支持章节阅读')
    try:
        return _word_blocks(doc.storage_path, doc.preview_path)
    except Exception as exc:
        raise HTTPException(409, '章节结构读取失败，请切换到原版预览') from exc


def word_image(doc, image_id):
    if not any(image_id in block.get('images', []) for block in word_blocks(doc)):
        raise HTTPException(404, '图片不存在')
    part = WordDocument(doc.storage_path).part.related_parts[image_id]
    return part.blob, part.content_type


@lru_cache(maxsize=8)
def _slide_index(path):
    deck = Presentation(path)
    return [{'page': number, 'title': (slide.shapes.title.text if slide.shapes.title else '').strip()[:150]}
            for number, slide in enumerate(deck.slides, 1)]


@lru_cache(maxsize=16)
def _ratios(path):
    if not path: return []
    with fitz.open(path) as pdf:
        return [page.rect.width / page.rect.height for page in pdf]


def structure(doc):
    ratios = _ratios(doc.preview_path)
    if kind(doc) == 'article':
        return {'blocks': word_blocks(doc), 'ratios': ratios}
    if kind(doc) == 'slides' and Path(doc.original_name).suffix.lower() == '.pptx':
        try:
            return {'outline': _slide_index(doc.storage_path), 'ratios': ratios}
        except Exception:
            return {'outline': [], 'ratios': ratios}
    if not doc.preview_path:
        return {'outline': []}
    with fitz.open(doc.preview_path) as pdf:
        return {'outline': [{'level': level, 'title': title, 'page': page}
                            for level, title, page in pdf.get_toc() if 1 <= page <= len(pdf)], 'ratios': ratios}


def page_layout(doc, number):
    if not doc.preview_path:
        raise HTTPException(409, '预览未准备好')
    with fitz.open(doc.preview_path) as pdf:
        if not 1 <= number <= len(pdf):
            raise HTTPException(422, '页码超出范围')
        page = pdf[number - 1]
        width, height = page.rect.width, page.rect.height
        lines = []
        for block in page.get_text('dict', flags=fitz.TEXTFLAGS_TEXT, sort=True)['blocks']:
            for line in block.get('lines', []):
                text = ''.join(span['text'] for span in line['spans'])
                if text.strip():
                    rect = fitz.Rect(line['bbox']) * page.rotation_matrix
                    lines.append({'text': text, 'box': [rect.x0 / width, rect.y0 / height,
                                                        rect.width / width, rect.height / height]})
        return {'width': width, 'height': height, 'lines': lines}


def checked_rect(value):
    if not isinstance(value, list) or len(value) != 4:
        raise HTTPException(422, '选区格式无效')
    try:
        x, y, w, h = (float(v) for v in value)
    except (ValueError, TypeError, OverflowError):
        raise HTTPException(422, '选区格式无效') from None
    if not all(math.isfinite(n) for n in (x, y, w, h)) or min(x, y) < 0 or min(w, h) <= 0 or max(x + w, y + h) > 1.00001:
        raise HTTPException(422, '选区超出原页范围')
    return [x, y, w, h]


def page_region(doc, number, bounds):
    if not doc.preview_path:
        raise HTTPException(409, '预览未准备好')
    x, y, w, h = checked_rect(bounds)
    with fitz.open(doc.preview_path) as pdf:
        if not 1 <= number <= len(pdf):
            raise HTTPException(422, '页码超出范围')
        page = pdf[number - 1]
        area = page.rect
        clip = fitz.Rect(x * area.width, y * area.height, (x + w) * area.width, (y + h) * area.height)
        text = page.get_textbox(clip * page.derotation_matrix).strip()
        scale = min(2, 1600 / max(clip.width, clip.height))
        return text, page.get_pixmap(matrix=fitz.Matrix(scale, scale), clip=clip, alpha=False).tobytes('png')


def note_data(detail):
    data = detail.data if detail else {}
    return {'state': 'open', 'tags': [], 'sources': [], 'type': 'note', **data}


def reading_href(source):
    from urllib.parse import urlencode
    values = {'document': source['document_id']}
    if source.get('page'):
        values['page'] = source['page']
    if source.get('block'):
        values['block'] = source['block']
    if source.get('rect'):
        values['region'] = ','.join(f'{value:.6f}' for value in source['rect'])
    return '/reading?' + urlencode(values)



def local_evidence(db, doc, page, payload, model):
    """Resolve bounded source evidence on the server from the requested anchor."""
    from base64 import b64encode
    from sqlalchemy import select
    from .models import DocumentChunk

    mode = payload['reading_scope']
    entries = []
    image_input = None

    def add(text, number=None, block=None, rect=None):
        if text:
            entries.append({'evidence_id': f"{doc.id}:{block or number}:{len(entries)}", 'document_id': doc.id,
                            'version': doc.version, 'title': doc.title, 'physical_page': number,
                            'block_id': block, 'rect': rect, 'text': text[:1800], 'source': 'reader'})

    if mode in ('paragraph', 'section') or (mode == 'selection' and payload.get('reading_block')):
        blocks = word_blocks(doc)
        index = next((i for i, block in enumerate(blocks) if block['id'] == payload.get('reading_block')), None)
        if index is None:
            raise HTTPException(422, '请选择要提问的段落')
        active = blocks[index]
        if mode == 'section':
            start = next((i for i in range(index, -1, -1) if blocks[i]['kind'] == 'heading'), 0)
            depth = blocks[start].get('level') or 10
            end = next((i for i in range(start + 1, len(blocks))
                        if blocks[i]['kind'] == 'heading' and blocks[i]['level'] <= depth), len(blocks))
            for part in blocks[start:end][:6]:
                add(part['text'], part.get('page'), part['id'])
        else:
            for part in [active, *blocks[max(0, index-1):index], *blocks[index+1:index+2]]:
                add(part['text'], part.get('page'), part['id'])
    elif mode == 'region':
        rect = checked_rect(payload.get('reading_rect'))
        snippet, png = page_region(doc, page, rect)
        if model.get('vision_model') and model.get('api_key'):
            image_input = 'data:image/png;base64,' + b64encode(png).decode('ascii')
            add(snippet or '此处附有用户框选的原页图像。', page, rect=rect)
        elif snippet:
            add(snippet, page, rect=rect)
        else:
            from io import BytesIO
            from PIL import Image
            import pytesseract
            from .tasks import OCRUnavailableError, ocr_languages
            try:
                with Image.open(BytesIO(png)) as image:
                    recognized = pytesseract.image_to_string(image, lang=ocr_languages(), timeout=15).strip()
            except (OCRUnavailableError, pytesseract.TesseractError, RuntimeError):
                recognized = ''
            if not recognized:
                raise HTTPException(422, '选区未提取到文字，图像讲解需要接入支持读图的模型')
            add('以下为框选区域的 OCR 文字，公式与图形关系可能缺失。\\n' + recognized, page, rect=rect)
    elif mode in ('page', 'selection', 'range'):
        end = page
        if mode == 'range':
            try:
                end = int(payload.get('reading_end'))
            except (TypeError, ValueError):
                raise HTTPException(422, '请选择结束页') from None
            if not page <= end <= page + 5:
                raise HTTPException(422, '每次可讲解连续 1–6 页')
            if not doc.preview_path:
                raise HTTPException(409, '预览未准备好')
            with fitz.open(doc.preview_path) as pdf:
                if end > len(pdf):
                    raise HTTPException(422, '结束页超出范围')
        rows = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == doc.id,
                                                      DocumentChunk.page.between(page, end)).order_by(DocumentChunk.page))
        for row in rows:
            snippet = row.text
            selection = str(payload.get('selected_text', ''))[:2000]
            if mode == 'selection' and selection:
                if normalized(selection) in normalized(snippet):
                    add(selection, row.page)
            add(snippet, row.page)
            if len(entries) >= 6:
                break
    else:
        raise HTTPException(422, '阅读范围无效')
    return entries[:6], image_input


async def related_evidence(db,uid,doc,page,anchors,question,history,model,*,notes=''):
    from sqlalchemy import select
    from . import course803,course803_search,learning_agent
    from .models import Document
    from .database import SessionLocal
    from .streaming import progress
    import asyncio
    import re

    meta=course803.detail(db,doc)
    subject=meta.get('course_module')
    if subject not in course803.MODULES:
        return [],{'status':'no_course_scope','queries':[]}
    docs={}
    for item in db.scalars(select(Document).where(Document.user_id==uid,Document.status=='ready')):
        detail=course803.detail(db,item)
        if detail.get('course_module')==subject and not detail.get('archived') and detail.get('course_role') in ('lecture','book'):
            docs[item.id]=item
    if not docs:
        return [],{'status':'no_indexed_course','queries':[]}
    anchor=' '.join(str(a.get('text','')).strip()[:160] for a in anchors[:2])[:260]
    query=(question[:450]+' '+notes[:180]+' '+anchor).strip()
    if not query:
        return [],{'status':'empty_query','queries':[]}
    if re.search(r'这[里个段页张]|它|刚才|为什么|关系|区别|分别|哪些|怎么推',question) or question.count('？')+question.count('?')>1:
        await progress('analyze','正在理解本页和你的问题')
        recent=[h for h in history if not getattr(h,'subject',None) or h.subject==subject]
        plan,policy=await learning_agent.plan_question(
            question[:430]+ ('\n笔记片段：'+notes[:220] if notes else '')+'\n本页：'+anchor,
            query,recent,model)
        queries=[q for q in plan['queries'][:min(5,policy['max_queries'])] if q.strip()]
    else:
        queries=[query]
    await progress('recall','正在查找同科相关资料')
    gate=asyncio.Semaphore(2)
    async def find(q):
        async with gate:
            try:
                with SessionLocal() as search_store:
                    result,trace=await course803_search.search(search_store,docs,q,None,owner=uid,top_k=8)
                return result,trace.get('engine')
            except Exception as exc:
                return [],getattr(exc,'code',type(exc).__name__)
    groups=await asyncio.gather(*(find(q) for q in dict.fromkeys(queries)))
    seen={(doc.id,page)}
    seen.update((a.get('document_id'),a.get('physical_page')) for a in anchors)
    seen_text={normalized(a['text']) for a in anchors}
    related=[]
    for i in range(5):
        for rows,_ in groups:
            if i>=len(rows):continue
            item=rows[i]
            key=(item.get('document_id'),item.get('physical_page'))
            text=normalized(item['text'])
            if key in seen or text in seen_text:continue
            seen.add(key);seen_text.add(text)
            related.append({**item,'source':'reader_related'})
            if len(related)==(4 if len(queries)==1 else 8):break
        if len(related)>=(4 if len(queries)==1 else 8):break
    return related,{'status':'ready' if related else 'no_related_evidence','queries':queries,
                   'engines':[engine for _,engine in groups],'subject':subject}
