"""OCR behind a small interface. Tesseract 5 is the default: it covers every language we serve, runs on a CPU in
about a second a page, and ships as a system package, so documents never leave the server."""

from __future__ import annotations

import io
import os
import shutil
from dataclasses import dataclass, field

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

Image.MAX_IMAGE_PIXELS = 40_000_000  # decompression bombs raise instead of exhausting memory
TARGET_WIDTH = 1800
# Tesseract's own threads speed up one page a little on an idle machine and stall it on a busy one
os.environ.setdefault("OMP_THREAD_LIMIT", "1")


@dataclass
class Word:
    text: str
    confidence: float  # 0..1
    line: int


@dataclass
class OCRResult:
    text: str
    words: list[Word] = field(default_factory=list)

    @property
    def confidence(self) -> float:
        return sum(w.confidence for w in self.words) / len(self.words) if self.words else 0.0


class OCRError(ValueError):
    pass


def open_image(data: bytes) -> Image.Image:
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as exc:
        raise OCRError("this image could not be read") from exc
    return ImageOps.exif_transpose(image).convert("RGB")


def preprocess(image: Image.Image) -> Image.Image:
    """Greyscale, upscale small photos, remove uneven lighting, stretch contrast."""
    grey = ImageOps.grayscale(image)
    if grey.width < TARGET_WIDTH:
        scale = min(3.0, TARGET_WIDTH / grey.width)
        grey = grey.resize((int(grey.width * scale), int(grey.height * scale)), Image.Resampling.LANCZOS)
    import numpy as np

    pixels = np.asarray(grey, dtype=np.float32)
    background = np.asarray(grey.filter(ImageFilter.GaussianBlur(grey.width / 40)), dtype=np.float32)
    flat = np.clip(pixels / np.maximum(background, 1) * 235, 0, 255).astype("uint8")
    return ImageOps.autocontrast(Image.fromarray(flat), cutoff=1)


class TesseractOCR:
    def __init__(self, languages: str = "eng+hin+ben") -> None:
        import pytesseract

        available = set(pytesseract.get_languages())
        wanted = [code for code in languages.split("+") if code in available]
        if not wanted:
            raise RuntimeError(f"none of the Tesseract languages {languages} are installed")
        self._tesseract = pytesseract
        self.languages = "+".join(wanted)
        self.name = f"tesseract-{str(pytesseract.get_tesseract_version()).split()[0]}[{self.languages}]"

    def read(self, image: Image.Image, languages: str | None = None) -> OCRResult:
        try:
            data = self._tesseract.image_to_data(
                preprocess(image),
                lang=languages or self.languages,
                config="--psm 6",
                output_type=self._tesseract.Output.DICT,
                timeout=60,
            )
        except RuntimeError as exc:  # how pytesseract reports a timeout
            raise OCRError("reading this page took too long") from exc
        words, lines = [], {}
        for i, raw in enumerate(data["text"]):
            token = raw.strip()
            if not token or float(data["conf"][i]) < 0:
                continue
            key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
            lines.setdefault(key, []).append(token)
            words.append(Word(token, float(data["conf"][i]) / 100, list(lines).index(key)))
        return OCRResult("\n".join(" ".join(ws) for ws in lines.values()), words)

    def read_bytes(self, data: bytes) -> OCRResult:
        return self.read(open_image(data))


def get_ocr(languages: str) -> TesseractOCR | None:
    if shutil.which("tesseract") is None:
        return None
    try:
        return TesseractOCR(languages)
    except (ImportError, RuntimeError):
        return None
