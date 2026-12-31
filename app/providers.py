"""Mọi lời gọi AI đi qua đây. PROVIDER=api (DeepSeek + OpenAI) hoặc demo (hình vẽ mẫu, không tốn tiền)."""
import os, json, base64, io, time, threading, pathlib, re, math
import httpx
from PIL import Image, ImageDraw
from .core import ROOT

DATA = pathlib.Path(os.getenv("DATA_DIR", ROOT / "data")); DATA.mkdir(exist_ok=True, parents=True)
# USD cho 1 triệu token, tra ngày 31/12/2026. DeepSeek lấy giá giờ cao điểm để không tính thiếu.
PRICE = {"text_in": .30, "text_out": 1.20, "img_text_in": 5.0, "img_in": 8.0, "img_out": 30.0}
_l = threading.Lock()

class BudgetError(RuntimeError): pass

class Ledger:
    f = DATA / "ledger.jsonl"
    reserved = 0.0
    @classmethod
    def spent(c): return sum(json.loads(x)["usd"] for x in c.f.read_text().splitlines()) if c.f.exists() else 0.0
    @classmethod
    def limit(c): return float(os.getenv("BUDGET_USD", "1"))
    @classmethod
    def reserve(c, usd):
        with _l:
            if c.spent() + c.reserved + usd > c.limit(): raise BudgetError(f"Đã chạm trần chi tiêu ${c.limit():.2f} (đã dùng ${c.spent():.3f}). Tăng BUDGET_USD trong .env nếu muốn chạy tiếp.")
            c.reserved += usd
    @classmethod
    def settle(c, reserved, **row):
        with _l:
            c.reserved = max(0, c.reserved - reserved)
            if row: c.f.open("a").write(json.dumps({"t": time.strftime("%F %T"), **row}, ensure_ascii=False) + "\n")

def log_call(kind, prompt, result, job=None):
    with _l: (DATA / "runs.jsonl").open("a").write(json.dumps({"t": time.strftime("%F %T"), "job": job, "kind": kind, "prompt": prompt, "result": result}, ensure_ascii=False) + "\n")

def parse_json(s):
    m = re.search(r"\{.*\}", s, re.S)
    if not m: raise ValueError("AI không trả về JSON")
    return json.loads(m[0])

def post(url, key, what, **kw):
    """Thử lại khi quá tải. Không bao giờ đưa key vào thông báo lỗi hay log."""
    for i in range(3):
        try: r = httpx.post(url, headers={"Authorization": f"Bearer {key}"}, timeout=240, **kw)
        except httpx.TransportError as e:
            if i == 2: raise RuntimeError(f"{what}: mất kết nối ({type(e).__name__})")
        else:
            if r.status_code < 400: return r.json()
            try: msg = r.json()["error"]["message"]
            except Exception: msg = r.text[:200]
            msg = re.sub(r"sk-[\w*\-]+", "[key]", msg)
            if r.status_code not in (429, 500, 502, 503) or "quota" in msg.lower() or i == 2: raise RuntimeError(f"{what} báo lỗi {r.status_code}: {msg}")
        time.sleep(3 * 2 ** i)

class ApiProvider:
    name = "api"
    text_model = os.getenv("DEEPSEEK_MODEL", "deepseek-flash"); image_model = os.getenv("IMAGE_MODEL", "gpt-image-2"); quality = os.getenv("IMAGE_QUALITY", "medium")
    def status(self):
        return [{"name": f"DeepSeek ({self.text_model})", "ok": bool(os.getenv("DEEPSEEK_API_KEY")), "hint": "Điền DEEPSEEK_API_KEY vào file .env"},
                {"name": f"OpenAI ({self.image_model}, {self.quality})", "ok": bool(os.getenv("OPENAI_API_KEY")), "hint": "Điền OPENAI_API_KEY vào file .env"}]
    def _key(self, k):
        if not os.getenv(k): raise RuntimeError(f"Chưa có {k}. Điền vào file .env rồi khởi động lại.")
        return os.environ[k]
    def json(self, system, user, job=None, image=None, kind="text"):
        key = self._key("DEEPSEEK_API_KEY"); Ledger.reserve(.02); row = {}
        content = user
        if image is not None:
            b = io.BytesIO(); image.convert("RGB").save(b, "JPEG", quality=88)
            content = [{"type": "text", "text": user}, {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b.getvalue()).decode()}}]
        try:
            think = {} if kind == "concept" else {"thinking": {"type": "disabled"}}  # soi hình không cần suy luận dài, tránh hết token trước khi ra JSON
            r = post("https://api.deepseek.com/chat/completions", key, "DeepSeek", json={**think, "model": self.text_model, "response_format": {"type": "json_object"}, "max_tokens": 16000,
                     "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]})
            u = r["usage"]; row = dict(job=job, kind=kind, model=self.text_model, usd=(u["prompt_tokens"] * PRICE["text_in"] + u["completion_tokens"] * PRICE["text_out"]) / 1e6, usage={k: u[k] for k in ("prompt_tokens", "completion_tokens")})
        finally: Ledger.settle(.02, **row)
        out = r["choices"][0]["message"]["content"]; log_call(kind, system + "\n---\n" + user, out, job); return parse_json(out)
    def _img(self, url, job, kind, prompt, **kw):
        key = self._key("OPENAI_API_KEY"); est = {"low": .02, "medium": .08, "high": .26}.get(self.quality, .26); Ledger.reserve(est); row = {}
        try:
            r = post(url, key, "OpenAI", **kw); u = r.get("usage") or {}; d = u.get("input_tokens_details") or {}
            usd = (d.get("text_tokens", 0) * PRICE["img_text_in"] + d.get("image_tokens", 0) * PRICE["img_in"] + u.get("output_tokens", 0) * PRICE["img_out"]) / 1e6 if u else est
            row = dict(job=job, kind=kind, model=self.image_model, usd=usd, usage={"in": u.get("input_tokens"), "out": u.get("output_tokens")})
        finally: Ledger.settle(est, **row)
        log_call(kind, prompt, f"[ảnh] ${row['usd']:.4f}", job)
        return Image.open(io.BytesIO(base64.b64decode(r["data"][0]["b64_json"])))
    def generate(self, prompt, key_rgb, refs=(), job=None):
        if not refs: return self._img("https://api.openai.com/v1/images/generations", job, "image", prompt, json={"model": self.image_model, "prompt": prompt, "size": "1024x1024", "quality": self.quality})
        return self.edit(refs[0], None, prompt, job, "image")
    def edit(self, im, mask, prompt, job=None, kind="image_edit"):
        def f(i): b = io.BytesIO(); i.save(b, "PNG"); return b.getvalue()
        files = [("image[]", ("a.png", f(im), "image/png"))] + ([("mask", ("m.png", f(mask), "image/png"))] if mask else [])
        return self._img("https://api.openai.com/v1/images/edits", job, kind, prompt, data={"model": self.image_model, "prompt": prompt, "size": "1024x1024", "quality": self.quality}, files=files)

class DemoProvider:
    """Chạy thử giao diện khi chưa có key. Hình là khối vẽ bằng code, KHÔNG phải kết quả AI."""
    name = "demo"
    def status(self): return [{"name": "Chế độ chạy thử (hình mẫu, không gọi AI)", "ok": True, "hint": ""}]
    def json(self, system, user, job=None, image=None, kind="text"):
        if kind == "title": return {}
        if kind == "inspect": return {"ok": True, "issues": []}
        if kind == "components": return {"components": [{"name": f"Mảng {i}", "desc": "block"} for i in range(1, 5)]}
        if kind == "arrange": return {"name": "Cách xếp mẫu", "why": "", "names": {}, "parts": [{"n": 1, "x": 430, "y": 850, "w": 420}, {"n": 2, "x": 700, "y": 700, "w": 200}, {"n": 3, "x": 150, "y": 1000, "w": 180}, {"n": 4, "x": 640, "y": 960, "w": 160}]}
        q = max(re.findall(r"[^\n]{40,160}", user.split("NỘI DUNG:")[-1]) or [""], key=len)
        return {"summary": "Bản chạy thử, chưa phân tích thật.", "concepts": [{"name": f"Ý tưởng mẫu {i+1}", "idea": "Hình mẫu để thử giao diện", "evidence": q, "page": 0, "scene": "demo", "objects": ["khối A", "khối B"]} for i in range(3)]}
    def generate(self, prompt, key_rgb, refs=(), job=None):
        im = Image.new("RGB", (1024, 1024), key_rgb); d = ImageDraw.Draw(im)
        def cube(cx, cy, r, h, c):
            k = r * .58; sh = lambda f: tuple(int(v * f) for v in c)
            d.polygon([(cx - r, cy), (cx, cy + k), (cx, cy + k + h), (cx - r, cy + h)], fill=sh(.8)); d.polygon([(cx + r, cy), (cx, cy + k), (cx, cy + k + h), (cx + r, cy + h)], fill=sh(.6)); d.polygon([(cx, cy - k), (cx + r, cy), (cx, cy + k), (cx - r, cy)], fill=c)
        if "COMPONENT SHEET" in prompt:
            for x, y, r, h, c in ((300, 300, 230, 60, (240, 238, 230)), (760, 260, 130, 90, (246, 190, 60)), (260, 760, 120, 50, (120, 190, 230)), (740, 740, 110, 130, (250, 250, 250))): cube(x, y, r, h, c)
            return im
        if "ONE new separate piece" in prompt: cube(512, 460, 330, 160, (230, 110, 90)); return im
        cube(512, 560, 420, 70, (240, 238, 230))
        for x, y, h in ((330, 440, 120), (560, 330, 220), (690, 500, 90), (480, 560, 60)): cube(x, y, 80, h, (246, 190, 60))
        return im
    def edit(self, im, mask, prompt, job=None, kind="image_edit"):
        im = im.convert("RGB").copy(); bb = mask.getchannel("A").point(lambda v: 255 - v).getbbox(); d = ImageDraw.Draw(im)
        cx, cy, r = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2, min(bb[2] - bb[0], bb[3] - bb[1]) * .3; d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(220, 60, 50)); return im

def get(): return {"api": ApiProvider, "demo": DemoProvider}[os.getenv("PROVIDER", "api")]()
