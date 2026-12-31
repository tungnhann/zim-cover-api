"""Nhận sách: link zim.vn/sach hoặc file PDF. Trang bìa của bản đọc thử bị bỏ NGAY TẠI ĐÂY, trước khi ghi đĩa."""
import re, html, io, threading
from urllib.parse import urlparse
import httpx, pypdfium2 as pdfium

_pdf = threading.Lock()  # pdfium không an toàn đa luồng
UA = {"User-Agent": "Mozilla/5.0"}
BOILER = ("GIÁO DỤC CÁ NHÂN HÓA TẠI ZIM", "/zi:/ là phiên âm")

def parse_title(t):
    """'IELTS Writing Task 2 Analysis November 2026 - ... tháng 11/2026' -> các dòng chữ trên bìa."""
    head = t.split(" - ")[0]; m = re.search(r"tháng\s*(\d{1,2})\s*/\s*(\d{4})", t)
    issue = f"{int(m[1])}-{m[2]}" if m else ""
    series = "speaking" if "Speaking" in head else "writing-task-1" if "Task 1" in head else "writing-task-2" if "Task 2" in head else ""
    if series: return {"title": "IELTS", "sub1": {"speaking": "Speaking", "writing-task-1": "Writing Task 1", "writing-task-2": "Writing Task 2"}[series], "sub2": "Analysis", "issue": issue}, series
    w = head.split(); return {"title": w[0] if w else "", "sub1": " ".join(w[1:4]), "sub2": " ".join(w[4:8]), "issue": issue}, series

def from_url(url):
    u = urlparse(url.strip())
    if u.scheme != "https" or u.hostname not in ("zim.vn", "www.zim.vn") or not u.path.startswith("/sach/"): raise ValueError("Link phải có dạng https://zim.vn/sach/ten-sach")
    with httpx.Client(headers=UA, follow_redirects=False, timeout=60) as c:
        r = c.get(f"https://zim.vn{u.path}")
        if r.status_code != 200: raise ValueError(f"Không mở được trang sách (mã {r.status_code})")
        t = html.unescape((re.search(r"<title>([^<]*)", r.text) or ["", ""])[1]).strip()
        mid = re.search(r'"name":"Đọc thử".{0,160}?"value":"([0-9a-f]{24})"', r.text)
        path = mid and re.search(re.escape(mid[1]) + r"/[\w.\-]+\.pdf", r.text)
        if not path: raise ValueError("Sách này không có bản đọc thử dạng PDF")
        p = c.get("https://media.zim.vn/" + path[0]); p.raise_for_status()
    return t, p.content

def read_pdf(data, thumbs_dir=None):
    """Trả về các trang nội dung. Trang 1 (bìa) không được đọc chữ, không được lưu ảnh."""
    if not data.startswith(b"%PDF"): raise ValueError("File không phải PDF")
    pages = []
    with _pdf:
        d = pdfium.PdfDocument(io.BytesIO(data)); n = len(d)
        if n < 2: raise ValueError("PDF cần ít nhất 2 trang (trang 1 là bìa và luôn bị bỏ)")
        for i in range(1, n):
            pg = d[i]; tx = pg.get_textpage().get_text_bounded().replace("\r", ""); tx = re.sub(r"[.…]{4,}", " ", tx)
            skip = any(b in tx for b in BOILER) or len(tx.strip()) < 40
            pages.append({"n": i + 1, "text": tx.strip(), "used": not skip})
            if thumbs_dir and i < 24: pg.render(scale=.45).to_pil().convert("RGB").save(thumbs_dir / f"p{i+1}.jpg", quality=75)
        d.close()
    return {"total": n, "removed": [1], "pages": pages}

def used_text(book, limit=26000):
    return "\n\n".join(f"[trang {p['n']}]\n{p['text']}" for p in book["pages"] if p["used"])[:limit]
