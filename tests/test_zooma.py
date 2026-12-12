import os

import pymupdf as fitz
from PIL import Image

from album.zooma import check_pages, export


def make_pdf(path, pages, w_mm=300, h_mm=300):
    doc = fitz.open()
    for i in range(pages):
        pg = doc.new_page(width=w_mm / 25.4 * 72, height=h_mm / 25.4 * 72)
        pg.insert_text((50, 100), f'page {i}', fontsize=40)
    doc.save(path)


def test_page_rules():
    assert check_pages('deluxe-30', 'hard', 24) == []
    assert any('4' in p for p in check_pages('deluxe-30', 'hard', 26))
    assert check_pages('deluxe-30', 'premium', 84)
    assert check_pages('notebook', 'premium', 24)  # premium is not sold in this size


def test_export(tmp_path):
    work = tmp_path / 'book' / 'work'; work.mkdir(parents=True)
    make_pdf(str(work / 'book.pdf'), 26)  # cover + 24 + back
    out, info = export(str(work), 'deluxe-30', 'hard', dpi=100, bleed=3)
    assert info['problems'] == [] and info['inside_pages'] == 24
    pages = sorted(os.listdir(os.path.join(out, 'עמודים')))
    assert pages[0] == '001.jpg' and pages[-1] == '024.jpg' and len(pages) == 24
    im = Image.open(os.path.join(out, 'עמודים', '001.jpg'))
    assert im.size == (round(306 / 25.4 * 100),) * 2
    assert os.path.isfile(os.path.join(out, 'כריכה-קדמית.jpg'))
    assert '24 עמודים' in open(os.path.join(out, 'הוראות.txt'), encoding='utf-8').read()
    # a shorter re-export leaves no stale pages
    make_pdf(str(work / 'book.pdf'), 22)
    out, info = export(str(work), 'deluxe-30', 'hard', dpi=50)
    assert len(os.listdir(os.path.join(out, 'עמודים'))) == 20 and any('24-140' in p for p in info['problems'])


def test_wrong_shape_warns(tmp_path):
    work = tmp_path / 'w'; work.mkdir()
    make_pdf(str(work / 'book.pdf'), 26, 210, 297)
    _, info = export(str(work), 'deluxe-30', 'hard', dpi=30)
    assert info['warnings']
