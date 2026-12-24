"""Render the specimen documents of the OCR benchmark. Needs Chromium or Chrome and the Noto fonts.

Usage: python scripts/build_ocr_dataset.py --browser /path/to/chromium

The people, numbers and offices are invented and every page says SPECIMEN. Each document is saved twice: as a clean
150 dpi scan, and as a phone photo (tilted, unevenly lit, blurred, noisy, JPEG).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "benchmarks" / "ocr"

# (id, language, document type, lines on the page, what a careful reader would enter)
DOCS = [
    ("en-income", "en", "income_certificate", [
        "Government of West Bengal", "Office of the Block Development Officer, Kalna II", "INCOME CERTIFICATE",
        "Memo No: 1182/INC/2026", "Dated: 14/08/2026",
        "This is to certify that Smt. Anjali Mondal, wife of Late Bikash Mondal, is a resident of village Baidyapur, "
        "Post Office Baidyapur, District Purba Bardhaman, West Bengal.",
        "Her annual family income from all sources is Rs. 84,000 (Rupees eighty four thousand only).",
        "This certificate is valid until 13/08/2027.",
    ], {"name": "Anjali Mondal", "annual_income": 84000, "issued_on": "2026-08-14", "valid_until": "2027-08-13", "state": "west_bengal"}),
    ("en-caste", "en", "caste_certificate", [
        "Government of Bihar", "Office of the Sub-Divisional Officer, Danapur", "CASTE CERTIFICATE",
        "Certificate No: BR/SC/2024/55731", "Name of the Applicant: Rakesh Kumar Paswan",
        "Father's Name: Shri Mahesh Paswan", "Address: Ward 7, Khagaul, District Patna, Bihar",
        "Category: Scheduled Caste (SC)", "Date of Issue: 03 March 2024",
    ], {"name": "Rakesh Kumar Paswan", "category": "sc", "issued_on": "2024-03-03", "certificate_number": "BR/SC/2024/55731", "state": "bihar"}),
    ("en-disability", "en", "disability_certificate", [
        "Government of Kerala", "District Medical Board, Kozhikode", "DISABILITY CERTIFICATE",
        "Certificate Number: KL-DMB-20418", "Name: Fathima Beevi", "Date of Birth: 21/05/1991", "Sex: Female",
        "Type of disability: Locomotor", "Percentage of Disability: 55%", "Date of issue: 09/11/2025",
    ], {"name": "Fathima Beevi", "date_of_birth": "1991-05-21", "gender": "female", "disability_percent": 55, "issued_on": "2025-11-09", "certificate_number": "KL-DMB-20418", "state": "kerala"}),
    ("en-school", "en", "enrolment_certificate", [
        "Shantipur Girls' High School (H.S.)", "District Nadia, West Bengal", "BONAFIDE CERTIFICATE",
        "This is to certify that Kumari Riya Biswas, daughter of Tapan Biswas, is a bonafide student of this school "
        "and is studying in Class IX in the session 2026.",
        "Her date of birth as per the admission register is 12/02/2012.", "Issued on 06/01/2026",
    ], {"name": "Riya Biswas", "class": 9, "date_of_birth": "2012-02-12", "issued_on": "2026-01-06", "state": "west_bengal"}),
    ("hi-income", "hi", "income_certificate", [
        "बिहार सरकार", "कार्यालय अंचल अधिकारी, फुलवारी", "आय प्रमाण पत्र", "प्रमाण पत्र संख्या: 20260417",
        "आवेदक का नाम: सुनीता देवी", "पता: ग्राम नवादा, जिला पटना", "वार्षिक आय: ₹ 72,000",
        "जारी करने की तिथि: 11/06/2026",
    ], {"name": "सुनीता देवी", "annual_income": 72000, "issued_on": "2026-06-11", "certificate_number": "20260417"}),
    ("hi-disability", "hi", "disability_certificate", [
        "उत्तर प्रदेश सरकार", "जिला अस्पताल, वाराणसी", "दिव्यांग प्रमाण पत्र", "नाम: मोहन लाल", "जन्म तिथि: 04/09/1985",
        "लिंग: पुरुष", "दिव्यांगता प्रतिशत: 45%", "जारी करने की तिथि: 18/03/2025",
    ], {"name": "मोहन लाल", "date_of_birth": "1985-09-04", "gender": "male", "disability_percent": 45, "issued_on": "2025-03-18"}),
    ("hi-caste", "hi", "caste_certificate", [
        "राजस्थान सरकार", "कार्यालय तहसीलदार, उदयपुर", "जाति प्रमाण पत्र", "प्रमाण पत्र संख्या: 88213",
        "आवेदक का नाम: कमला मीणा", "श्रेणी: अनुसूचित जनजाति", "जिला: उदयपुर", "जारी करने की तिथि: 22/01/2026",
    ], {"name": "कमला मीणा", "category": "st", "issued_on": "2026-01-22", "certificate_number": "88213"}),
    ("bn-income", "bn", "income_certificate", [
        "পশ্চিমবঙ্গ সরকার", "ব্লক উন্নয়ন আধিকারিকের কার্যালয়, আরামবাগ", "আয়ের শংসাপত্র", "শংসাপত্র নং: ৪৫১২",
        "আবেদনকারীর নাম: মালতী দাস", "ঠিকানা: গ্রাম মায়াপুর, জেলা হুগলি", "বার্ষিক আয়: ৬০,০০০ টাকা",
        "প্রদানের তারিখ: ০৫/০৭/২০২৬",
    ], {"name": "মালতী দাস", "annual_income": 60000, "issued_on": "2026-07-05", "certificate_number": "4512", "state": "west_bengal"}),
    ("bn-birth", "bn", "birth_certificate", [
        "পশ্চিমবঙ্গ সরকার", "স্বাস্থ্য ও পরিবার কল্যাণ বিভাগ", "জন্ম শংসাপত্র", "নাম: সোহিনী পাল", "জন্ম তারিখ: ১৭/১০/২০১১",
        "লিঙ্গ: মহিলা", "জেলা: বাঁকুড়া", "প্রদানের তারিখ: ০২/১১/২০১১",
    ], {"name": "সোহিনী পাল", "date_of_birth": "2011-10-17", "gender": "female", "issued_on": "2011-11-02", "state": "west_bengal"}),
    ("bn-land", "bn", "land_record", [
        "পশ্চিমবঙ্গ সরকার", "ভূমি ও ভূমি সংস্কার দপ্তর", "খতিয়ান", "নাম: গোপাল মাহাতো", "জেলা: পুরুলিয়া",
        "জমির পরিমাণ: ১.৫০ একর", "প্রদানের তারিখ: ২৮/০২/২০২৫",
    ], {"name": "গোপাল মাহাতো", "land_area": 0.607, "issued_on": "2025-02-28", "state": "west_bengal"}),
]  # fmt: skip

FONT = {"en": "'Noto Serif'", "hi": "'Noto Sans Devanagari'", "bn": "'Noto Sans Bengali'"}


def page_html(language: str, lines: list[str]) -> str:
    head, body = lines[:3], lines[3:]
    return (
        f"<style>body{{margin:0;width:1060px;padding:70px 80px;box-sizing:border-box;font:25px/1.75 {FONT[language]},"
        "'Noto Serif';color:#1c1c1c;background:#fff}.h{text-align:center}.h b{font-size:33px}p{margin:10px 0}"
        "small{display:block;margin-top:40px;text-align:center;font:18px 'Noto Serif'}</style>"
        + "".join(f"<p class=h>{f'<b>{t}</b>' if i == 2 else t}</p>" for i, t in enumerate(head))
        + "".join(f"<p>{t}</p>" for t in body)
        + "<small>SPECIMEN FOR TESTING. NOT A REAL DOCUMENT.</small>"
    )


def as_photo(scan: Image.Image, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    angle = float(rng.uniform(0.8, 2.2) * rng.choice([-1, 1]))
    photo = scan.rotate(angle, expand=True, fillcolor=(120, 104, 88), resample=Image.Resampling.BICUBIC)
    photo = photo.resize((int(photo.width * 0.8), int(photo.height * 0.8)), Image.Resampling.LANCZOS)
    pixels = np.asarray(photo.filter(ImageFilter.GaussianBlur(0.7)), dtype=np.float32)
    h, w = pixels.shape[:2]
    light = 1.0 - 0.45 * np.linspace(0, 1, w)[None, :, None] * np.linspace(0.4, 1, h)[:, None, None]
    pixels = pixels * light * np.array([1.0, 0.97, 0.9]) + rng.normal(0, 7, pixels.shape)
    return Image.fromarray(np.clip(pixels, 0, 255).astype("uint8"))


def render(browser: str, html: str, folder: Path) -> Image.Image:
    (folder / "page.html").write_text(f"<!doctype html><meta charset=utf-8>{html}", encoding="utf-8")
    shot = folder / "page.png"
    subprocess.run(
        [browser, "--headless", "--no-sandbox", "--hide-scrollbars", "--window-size=1060,1500", f"--screenshot={shot}",
         str(folder / "page.html")],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    page = Image.open(shot).convert("RGB")
    bottom = ImageChops.difference(page, Image.new("RGB", page.size, "white")).getbbox()[3]
    return page.crop((0, 0, page.width, bottom + 60))


def main(browser: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    labels = []
    with tempfile.TemporaryDirectory() as tmp:
        for seed, (doc_id, language, kind, lines, fields) in enumerate(DOCS):
            scan = render(browser, page_html(language, lines), Path(tmp))
            scan.convert("L").quantize(16).save(OUT / f"{doc_id}-scan.png", optimize=True)
            as_photo(scan, seed).save(OUT / f"{doc_id}-photo.jpg", quality=70)
            labels.append({"id": doc_id, "language": language, "doc_type": kind, "fields": fields,
                           "text": "\n".join([*lines, "SPECIMEN FOR TESTING. NOT A REAL DOCUMENT."])})  # fmt: skip
    (OUT / "labels.json").write_text(json.dumps(labels, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", default="chromium")
    main(parser.parse_args().browser)
