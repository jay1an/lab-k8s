"""Check the actual PDF, including text a reader can search and copy."""

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from local.browser_env import font_source


def remove_radical_aliases(font):
    # Chromium can map a shared glyph back to its lower-numbered radical in ToUnicode.
    # Keep distinct radicals and the ordinary ideographs used by the printed text.
    ideographs = {name for code, name in font.getBestCmap().items() if 0x3400 <= code < 0xA000}
    for table in font['cmap'].tables:
        if table.isUnicode():
            for code in list(table.cmap):
                if 0x2E80 <= code < 0x2FE0 and table.cmap[code] in ideographs:
                    del table.cmap[code]


def print_font(folder):
    from fontTools.ttLib import TTFont

    with TemporaryDirectory(dir=folder) as scratch:
        source = font_source(Path(scratch))
        if source is None:
            raise ValueError('请指定 LAB_TEST_CJK_FONT 或准备离线 Nextcloud 包')
        path = folder / 'guide.ttf'
        with TTFont(source, recalcTimestamp=False) as font, path.open('xb') as output:
            remove_radical_aliases(font)
            font.save(output)
        return path


def check_page(page, spec, urls):
    text = ''.join(page.extract_text().split())
    if (
        '实验室门户' not in text
        or ''.join(spec['title'].split()) not in text
        or any(0x2E80 <= ord(char) < 0x2FE0 for char in text)
    ):
        raise ValueError(f'请复核 PDF 中文搜索和复制效果 {spec["title"]}')
    links = set()
    for annotation in page.get('/Annots', []):
        link = annotation.get_object()
        if '/A' in link and '/URI' in link['/A']:
            links.add(link['/A']['/URI'])
    if urls[spec['link']] not in links or links.difference(urls.values()):
        raise ValueError(f'请复核 PDF 入口 {spec["title"]}')


def check_pdf(data, pages, urls):
    from pypdf import PdfReader

    pdf = PdfReader(BytesIO(data))
    if len(pdf.pages) != len(pages):
        raise ValueError('PDF 页数与目录不一致')
    for page, spec in zip(pdf.pages, pages, strict=True):
        check_page(page, spec, urls)
