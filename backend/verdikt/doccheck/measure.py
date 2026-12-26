"""What code can measure about an uploaded file, without AI.

Pages as images, image quality (size, sharpness, light, glare, blank) and,
for born-digital PDFs, the text layer: a second, independent reading that
the AI's answers are checked against.
"""
import io
from dataclasses import dataclass

import numpy as np
import pymupdf
from PIL import Image, ImageOps

MAX_PAGES = 4        # pages checked per file
PDF_DPI = 150
AI_MAX_SIDE = 2000   # images sent to the AI are at most this many pixels on the long side


@dataclass
class Page:
    image: Image.Image
    text_layer: str      # "" for photos and scanned PDFs
    from_photo: bool     # True for JPG/PNG/HEIC uploads (camera or scanner image)


@dataclass
class Quality:
    width: int
    height: int
    sharpness: float     # variance of the Laplacian at a fixed width: lower = blurrier
    brightness: float    # mean light level, 0-255
    glare: float         # how far the brightest area stands out from the rest, 0-255
    blank: bool          # almost no contrast at all


def load_pages(content: bytes, mime: str) -> tuple[list[Page], int]:
    """Return up to MAX_PAGES pages, and the total page count."""
    if mime == "application/pdf":
        doc = pymupdf.open(stream=content, filetype="pdf")
        pages = []
        for page in list(doc)[:MAX_PAGES]:
            pix = page.get_pixmap(dpi=PDF_DPI)
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            pages.append(Page(img, page.get_text("text") or "", from_photo=False))
        return pages, doc.page_count
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(content))).convert("RGB")
    return [Page(img, "", from_photo=True)], 1


def _luma(img: Image.Image, width: int) -> np.ndarray:
    scale = width / img.width
    small = img.convert("L").resize((width, max(1, int(img.height * scale))), Image.BILINEAR)
    return np.asarray(small, dtype=np.float32)


def quality(img: Image.Image) -> Quality:
    g = _luma(img, min(1000, img.width))
    lap = g[1:-1, 1:-1] * -4 + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:]
    # glare: a large blurred area much brighter than the typical light level
    coarse = _luma(img, 40)
    glare = float(np.percentile(coarse, 99) - np.median(coarse)) if coarse.max() >= 245 else 0.0
    return Quality(
        width=img.width,
        height=img.height,
        sharpness=float(lap.var()),
        brightness=float(g.mean()),
        glare=glare,
        blank=float(g.std()) < 6,
    )


def edges_off(img: Image.Image) -> list[str]:
    """Sides where the document runs off the picture, for a photo of a document on a surface.

    Paper is split from the background by its light level (Otsu's method). If the
    background shows on at least two sides, a side covered by paper means the
    document continues past the edge of the photo. A scan with no background
    visible tells us nothing (empty list): the AI judges those.
    """
    g = _luma(img, 400)
    hist = np.histogram(g, 256, (0, 256))[0].astype(np.float64)
    levels = np.arange(256)
    best, threshold = -1.0, 128
    for t in range(1, 255):
        w0, w1 = hist[:t].sum(), hist[t:].sum()
        if w0 == 0 or w1 == 0:
            continue
        m0, m1 = (hist[:t] * levels[:t]).sum() / w0, (hist[t:] * levels[t:]).sum() / w1
        if (v := w0 * w1 * (m0 - m1) ** 2) > best:
            best, threshold = v, t
    paper = g > threshold
    b = 6
    share = {"top": paper[:b].mean(), "bottom": paper[-b:].mean(), "left": paper[:, :b].mean(), "right": paper[:, -b:].mean()}
    background_sides = sum(v <= 0.10 for v in share.values())
    return [side for side, v in share.items() if v >= 0.5] if background_sides >= 2 else []


def photo_background(img: Image.Image) -> tuple[float, float]:
    """Light level and colourfulness of the outer border (where the background is)."""
    a = np.asarray(img.convert("RGB").resize((200, 200)), dtype=np.float32)
    border = np.concatenate([a[:12].reshape(-1, 3), a[-12:].reshape(-1, 3),
                             a[:, :12].reshape(-1, 3), a[:, -12:].reshape(-1, 3)])
    return float(border.mean()), float((border.max(axis=1) - border.min(axis=1)).mean())


def for_ai(img: Image.Image) -> bytes:
    """JPEG bytes for the AI: big enough to read small print, small enough to send."""
    if max(img.size) > AI_MAX_SIDE:
        s = AI_MAX_SIDE / max(img.size)
        img = img.resize((int(img.width * s), int(img.height * s)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90)
    return buf.getvalue()
