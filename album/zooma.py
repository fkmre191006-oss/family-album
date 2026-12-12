"""Export a finished book for Zooma (zooma.co.il, Fujifilm Israel).

Zooma takes no ready PDF: albums are made in its web editor. So we turn every page of the engine's book.pdf
into one full-page JPG at the product's exact size. In Zooma: open the "אלבום ריק" (blank album) theme in the same
size, choose the one-photo full-page layout, and drop the images in order (001, 002...). Every word, map and
frame is already inside the images, so nothing has to be designed there.

    python -m album zooma --work WORK --product deluxe-30 --cover hard [--dpi 300] [--bleed 3]

The page counts and sizes come from Zooma's price list (Dec 2026). The exact pixel size and bleed of the editor's
page are to be confirmed with one test page in the editor (docs/zooma.md): pass --bleed accordingly.
"""
import os
import sys

from .util import save_json, wpath

# size key -> (Hebrew name, width mm, height mm, covers it is sold with)
PRODUCTS = {
    'notebook-landscape': ('מחברת רוחב', 210, 150, ('soft', 'hard')),
    'notebook': ('מחברת', 150, 210, ('soft', 'hard')),
    'pocket-22': ('כיס', 220, 220, ('soft', 'hard', 'premium')),
    'classic-landscape': ('קלאסי רוחב', 300, 220, ('soft', 'hard', 'premium')),
    'classic': ('קלאסי', 220, 300, ('soft', 'hard', 'premium')),
    'deluxe-30': ('מהודר', 300, 300, ('soft', 'hard', 'premium')),
}
COVERS = {'soft': ('כריכה רכה', 24, 140), 'hard': ('כריכה קשה', 24, 140), 'premium': ('כריכת פרימיום', 24, 80)}
# the engine's styles are made for square and portrait pages
RECOMMENDED = ['deluxe-30', 'pocket-22', 'classic']


def engine_format(product):
    """The size to give the engine's layout step: --w/--h in mm."""
    _, w, h, _ = PRODUCTS[product]
    return {'w': w, 'h': h, 'size': f'zooma-{product}'}


def check_pages(product, cover, inside_pages):
    """Problems with this page count for this product, as plain sentences (empty list = fine)."""
    probs = []
    if cover not in PRODUCTS[product][3]:
        probs.append(f'{COVERS[cover][0]} is not sold in the size {PRODUCTS[product][0]}.')
    lo, hi = COVERS[cover][1], COVERS[cover][2]
    if not lo <= inside_pages <= hi:
        probs.append(f'{inside_pages} pages: {COVERS[cover][0]} takes {lo}-{hi} pages.')
    if inside_pages % 4:
        probs.append(f'{inside_pages} pages: Zooma adds pages in steps of 4 (in some sizes 8).')
    return probs


def px(mm, dpi):
    return round(mm / 25.4 * dpi)


def export(work, product, cover='hard', dpi=300, bleed=0.0, pdf='book.pdf', out=None, reverse=False, quality=95):
    import pymupdf as fitz
    from PIL import Image
    if product not in PRODUCTS:
        raise ValueError(f'Unknown product {product}. One of: {", ".join(PRODUCTS)}')
    name, w_mm, h_mm, _ = PRODUCTS[product]
    pdf_path = pdf if os.path.isabs(pdf) else wpath(work, pdf)
    doc = fitz.open(pdf_path)
    n = doc.page_count
    if n < 4:
        raise ValueError('The PDF needs a front cover, inside pages and a back cover.')
    inside = n - 2
    problems = check_pages(product, cover, inside)
    W, H = px(w_mm + 2 * bleed, dpi), px(h_mm + 2 * bleed, dpi)
    out = out or os.path.join(os.path.dirname(os.path.abspath(work)), 'לזומה')
    pages_dir = os.path.join(out, 'עמודים')
    os.makedirs(pages_dir, exist_ok=True)
    for f in os.listdir(pages_dir):  # a re-export must not leave pages of an older, longer version behind
        if f.lower().endswith('.jpg'):
            os.remove(os.path.join(pages_dir, f))
    warnings = []
    order = list(range(1, n - 1))
    if reverse:
        order.reverse()

    def render(i, path):
        page = doc[i]
        pw, ph = page.rect.width / 72 * 25.4, page.rect.height / 72 * 25.4  # mm
        if abs(pw / ph - (w_mm + 2 * bleed) / (h_mm + 2 * bleed)) > 0.01:
            warnings.append(f'page {i}: the PDF page is {pw:.0f}x{ph:.0f} mm, not the shape of {name} ({w_mm}x{h_mm} mm)')
        zoom = max(W / page.rect.width, H / page.rect.height)
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False, colorspace=fitz.csRGB)
        im = Image.frombytes('RGB', (pix.width, pix.height), pix.samples)
        if im.size != (W, H):
            im = im.resize((W, H), Image.LANCZOS)
        im.save(path, 'JPEG', quality=quality, subsampling=0, dpi=(dpi, dpi), optimize=True)

    render(0, os.path.join(out, 'כריכה-קדמית.jpg'))
    render(n - 1, os.path.join(out, 'כריכה-אחורית.jpg'))
    for k, i in enumerate(order, 1):
        render(i, os.path.join(pages_dir, f'{k:03d}.jpg'))
    info = {'product': product, 'name': name, 'cover': cover, 'trim_mm': [w_mm, h_mm], 'bleed_mm': bleed, 'dpi': dpi,
            'px': [W, H], 'inside_pages': inside, 'reversed': reverse, 'problems': problems, 'warnings': warnings}
    save_json(os.path.join(out, 'zooma.json'), info)
    with open(os.path.join(out, 'הוראות.txt'), 'w', encoding='utf-8') as f:
        f.write(guide(info))
    return out, info


def guide(info):
    return f"""הזמנת האלבום ב־Zooma
=====================
המוצר: {info['name']} ({info['trim_mm'][0] / 10:g}×{info['trim_mm'][1] / 10:g} ס"מ), {COVERS[info['cover']][0]}, {info['inside_pages']} עמודים.

1. נכנסים ל־zooma.co.il > עיצוב אלבום > נושא "אלבום ריק".
2. בוחרים את אותו גודל ואותה כריכה, ומעדכנים את מספר העמודים ל־{info['inside_pages']}.
3. מעלים את כל הקבצים מהתיקייה "עמודים" ואת שתי תמונות הכריכה.
4. בכל עמוד בוחרים פריסה של תמונה אחת על כל הדף, וגוררים את התמונות לפי המספרים: 001 לעמוד הראשון, 002 לשני, וכן הלאה.
5. הכריכה: "כריכה-קדמית" לחזית, "כריכה-אחורית" לגב.
6. לפני התשלום: עוברים על התצוגה המקדימה, בודקים שאף עמוד לא נחתך ושהסדר נכון, ומזינים את קוד הקופון.

{'שימו לב: ' + ' '.join(info['problems']) if info['problems'] else 'מספר העמודים מתאים למוצר.'}
"""


def main(a):
    out, info = export(a.work, a.product, a.cover, a.dpi, a.bleed, a.pdf, a.out, a.reverse)
    print(f"Zooma files: {out}  ({info['inside_pages']} pages, {info['px'][0]}x{info['px'][1]} px each)")
    for p in info['problems'] + info['warnings']:
        print('  ! ' + p)
    if info['problems']:
        sys.exit(1)
