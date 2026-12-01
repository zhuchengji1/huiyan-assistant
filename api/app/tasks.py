"""Background document extraction, including OCR for scanned PDFs."""
from io import BytesIO
from pathlib import Path
import os
from shutil import which
import subprocess
from collections.abc import Iterator

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from docx import Document as WordDocument
import fitz
from PIL import Image
from pypdf import PdfReader
from pptx import Presentation
import pytesseract
from pytesseract import TesseractNotFoundError
from sqlalchemy import delete, update

from .config import settings
from .database import SessionLocal
from .models import Document, DocumentChunk

if os.getenv("REDIS_URL"):
    dramatiq.set_broker(RedisBroker(url=settings.redis_url))

MINIMUM_EMBEDDED_TEXT_CHARS = 30
OCR_SCALE = 1.5


class OCRUnavailableError(RuntimeError):
    """Raised when a scanned PDF needs OCR but its local engine is unavailable."""


def configure_tesseract() -> None:
    """Locate the normal Windows install even before a terminal is restarted."""
    if which("tesseract"):
        return
    if os.name == "nt":
        candidate = Path(os.environ.get("ProgramFiles", r"C:\\Program Files")) / "Tesseract-OCR" / "tesseract.exe"
        if candidate.exists():
            pytesseract.pytesseract.tesseract_cmd = str(candidate)
    data_dir = app_tessdata_dir()
    if data_dir:
        os.environ["TESSDATA_PREFIX"] = str(data_dir.resolve())


def app_tessdata_dir() -> Path | None:
    """Use a per-app language model when Windows cannot write Program Files."""
    data_dir = Path(os.environ.get("OCR_TESSDATA_DIR", str(settings.storage_root / "ocr")))
    if (data_dir / "chi_sim.traineddata").exists():
        return data_dir
    return None


def ocr_languages() -> str:
    """Require Chinese plus English so Chinese textbooks are not misread as English."""
    configure_tesseract()
    try:
        languages = set(pytesseract.get_languages(config=""))
    except TesseractNotFoundError as error:
        raise OCRUnavailableError("未找到 Tesseract OCR。请安装中文语言包 chi_sim 后重新处理资料。") from error
    missing = {"chi_sim", "eng"} - languages
    if missing:
        raise OCRUnavailableError("Tesseract 缺少简体中文语言包 chi_sim，无法可靠识别中文教材。")
    return "chi_sim+eng"


def ocr_pdf_page(pdf_page: fitz.Page, languages: str) -> str:
    """Render one image page at readable resolution and return its recognized text."""
    pixels = pdf_page.get_pixmap(matrix=fitz.Matrix(OCR_SCALE, OCR_SCALE), alpha=False)
    with Image.open(BytesIO(pixels.tobytes("png"))) as image:
        return pytesseract.image_to_string(image, lang=languages).strip()


def extract_pdf_pages(path: Path) -> Iterator[str]:
    """Yield PDF pages immediately, OCRing image pages one at a time."""
    languages: str | None = None
    fallback = None
    def readable(text):
        invalid=sum(ord(ch)<32 and ch not in '\n\t\r' or '\x7f'<=ch<='\x9f' or ch=='\ufffd' for ch in text)
        return bool(text) and invalid/max(1,len(text))<0.01
    with fitz.open(path) as pdf:
        for index,page in enumerate(pdf):
            # Some CID-font PDFs decode to UTF-16 bytes under pypdf. Prefer
            # MuPDF's Unicode map, and never index control-heavy text as evidence.
            embedded_text=page.get_text('text').strip()
            if not readable(embedded_text) or len(embedded_text)<MINIMUM_EMBEDDED_TEXT_CHARS:
                if fallback is None:fallback=PdfReader(path)
                other=(fallback.pages[index].extract_text() or '').strip()
                if readable(other) and len(other)>len(embedded_text):embedded_text=other
            if readable(embedded_text) and len(embedded_text)>=MINIMUM_EMBEDDED_TEXT_CHARS:
                yield embedded_text
                continue
            if languages is None:languages=ocr_languages()
            recognized=ocr_pdf_page(page,languages)
            yield recognized or (embedded_text if readable(embedded_text) else '')


def extract_pdf(path: Path) -> list[str]:
    """Convenience wrapper used by tests and non-streaming callers."""
    return list(extract_pdf_pages(path))


def extract(path: Path, suffix: str) -> list[str]:
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix == ".docx":
        return ["\n".join(p.text for p in WordDocument(path).paragraphs)]
    if suffix == ".pptx":
        deck = Presentation(path)
        return ["\n".join(shape.text for shape in slide.shapes if hasattr(shape, "text")) for slide in deck.slides]
    return []


def extract_pages(path: Path, suffix: str) -> Iterator[str]:
    """Stream pages to make a large scanned book searchable during OCR."""
    if suffix == ".pdf":
        yield from extract_pdf_pages(path)
        return
    yield from extract(path, suffix)


def make_preview(path: Path, suffix: str) -> Path:
    """Return the PDF the reader can safely render while preserving the original file."""
    if suffix == ".pdf":
        return path
    output_dir = path.parent / "preview"
    output_dir.mkdir(exist_ok=True)
    executable = os.getenv('HUIYAN_LIBREOFFICE') or which('libreoffice') or which('soffice')
    if not executable:
        candidate = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'LibreOffice' / 'program' / 'soffice.exe'
        if candidate.exists(): executable = str(candidate)
    if not executable:
        raise RuntimeError('PPTX/DOCX 已保存；缺少 LibreOffice PDF 转换组件。安装后或设置 HUIYAN_LIBREOFFICE，再点击重试。当前可先导入另存的 PDF。')
    subprocess.run(
        [executable, "--headless", "--convert-to", "pdf", "--outdir", str(output_dir), str(path)],
        check=True, capture_output=True, timeout=120,
    )
    preview = output_dir / f"{path.stem}.pdf"
    if not preview.exists():
        raise RuntimeError("阅读预览 PDF 未生成")
    return preview


def claim_document_processing(db, document_id: str) -> Document | None:
    """Atomically claim a queued document so retrying a page cannot OCR it twice."""
    claim = db.execute(
        update(Document)
        .where(Document.id == document_id, Document.status == "queued")
        .values(status="processing")
    )
    if claim.rowcount != 1:
        db.rollback()
        return None
    db.commit()
    return db.get(Document, document_id)


@dramatiq.actor(max_retries=1)
def process_document(document_id: str) -> None:
    db = SessionLocal()
    try:
        document = claim_document_processing(db, document_id)
        if not document:
            return
        original = Path(document.storage_path)
        suffix = Path(document.original_name).suffix.lower()
        document.preview_path = str(make_preview(original, suffix))
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        # Save the preview state before expensive OCR starts, so the original PDF
        # remains readable while text pages arrive.
        db.commit()
        # Persist small batches so a long scanned book becomes searchable before
        # the final page has finished OCR.
        for page, text in enumerate(extract_pages(original, suffix), start=1):
            if text:
                db.add(DocumentChunk(document_id=document.id, page=page, text=text, keywords=[]))
            if page % 10 == 0:
                db.commit()
        document.status = "ready"
        db.commit()
    except OCRUnavailableError:
        if 'document' in locals() and document:
            document.status = "needs_ocr"
            db.commit()
    except Exception:
        if 'document' in locals() and document:
            document.status = "failed"
            db.commit()
        raise
    finally:
        db.close()
