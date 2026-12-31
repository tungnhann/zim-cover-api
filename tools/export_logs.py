"""Xuất log các lần chạy sang logs/, lược phần nội dung sách (bản quyền của ZIM). Chạy: python tools/export_logs.py"""
import json, pathlib
R = pathlib.Path(__file__).resolve().parent.parent; D, O = R / "data", R / "logs"; O.mkdir(exist_ok=True)
MARK = "NỘI DUNG:\n"

def trim(p):
    head, sep, user = p.partition("\n---\n")
    if MARK not in user: return p
    a, _, book = user.partition(MARK)
    return f"{head}{sep}{a}{MARK}[đã lược {len(book)} ký tự nội dung sách]"

rows = [json.loads(l) for l in (D / "runs.jsonl").read_text("utf8").split("\n") if l]
for r in rows: r["prompt"] = trim(r["prompt"])
dump = lambda f, xs: (O / f).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in xs), "utf8")
dump("runs.jsonl", rows)
(O / "ledger.jsonl").write_text((D / "ledger.jsonl").read_text("utf8"), "utf8")
jobs = [json.loads(p.read_text("utf8")) for p in (D / "jobs").glob("*.json")]
dump("jobs.jsonl", [{k: j.get(k) for k in ("id", "name", "mode", "n", "status", "error", "log", "covers")} for j in sorted(jobs, key=lambda j: j["log"][0][0] if j["log"] else "")])
print(len(rows), "lượt gọi AI,", len(jobs), "lượt tạo bìa")
