# ZIM Cover Studio (bản API)

Đưa file PDF bản đọc thử của sách vào, hệ thống đọc nội dung, tìm ý tưởng, vẽ hình, ghép chữ và logo, tự kiểm tra rồi xuất PNG 1240×1754.

Chạy thử: https://zim-cover-c6ccb3.azurewebsites.net (cần mật khẩu). Thuyết minh: [docs/thuyet-minh.pdf](docs/thuyet-minh.pdf).

## Chạy trên máy khác

Cần Docker.

```bash
cp .env.example .env    # điền 2 key bên dưới
docker compose up -d --build
```

Mở http://localhost:8000. Không dùng Docker: `uv venv -p 3.12 .venv && uv pip install -p .venv -r requirements.txt && .venv/bin/uvicorn app.main:app`.

| Biến trong `.env` | Dùng để | Lấy ở đâu |
|---|---|---|
| `DEEPSEEK_API_KEY` | Đọc sách, tìm ý tưởng, soi lỗi hình | platform.deepseek.com/api_keys |
| `OPENAI_API_KEY` | Vẽ và sửa hình (`gpt-image-2`) | platform.openai.com/api-keys |
| `BUDGET_USD` | Trần chi tiêu tổng, mặc định 1 USD | tự đặt |
| `APP_PASSWORD` | Mật khẩu vào trang, bắt buộc khi mở ra internet | tự đặt (tên đăng nhập gõ gì cũng được) |

Chưa có key: đặt `PROVIDER=demo` để thử toàn bộ giao diện với hình mẫu, không tốn tiền. Hình mẫu không phải kết quả AI.

## Sơ đồ

```mermaid
flowchart LR
  U[Bộ phận làm sách, trình duyệt] -->|file PDF| W
  subgraph VPS[Máy chủ, Docker]
    W[FastAPI + giao diện] --> R[Đọc PDF, tự loại trang bìa]
    R --> Q[Hàng đợi, 2 luồng]
    B[(brand/ logo, font, màu)] --> C
    F[(references/ bìa ZIM, loại cuốn đang làm)] --> Q
    Q --> K[Tách nền] --> C[Dựng bìa bằng code]
    C --> T[Kiểm tra: OCR, tương phản, chồng lấn]
    T --> D[(data/ bìa, phiên bản, log)]
    D --> W
  end
  Q -.->|chữ trong sách| DS[DeepSeek API]
  DS -.->|ý tưởng JSON| Q
  Q -.->|prompt + 1 bìa mẫu| OA[OpenAI Images API]
  OA -.->|hình nền trơn, không chữ| K
```

## Nguyên tắc

- **AI chỉ vẽ hình.** Chữ, logo, màu nền do code dựng từ `brand/brand.json`, nên chữ không thể bị AI viết sai.
- **Sửa một chỗ, chỗ khác giữ nguyên.** Sửa chữ, màu, bố cục không gọi AI. Đổi một mảng trong hình: code tách và xoá mảng cũ, AI chỉ vẽ riêng mảng mới, code đặt vào đúng chỗ và không ghi điểm ảnh nào ngoài khung; số điểm ảnh thay đổi ngoài vùng sửa được đo và hiện trên giao diện.
- **Nhận diện ở một nơi.** Trang Nhận diện ghi vào `brand/`. Mỗi phiên bản bìa lưu kèm nhận diện lúc tạo.
- **Không dùng bìa cũ của cuốn đang làm.** Trang bìa trong PDF được nhận ra và bỏ trước khi ghi đĩa (PDF không có bìa thì giữ đủ trang), bìa cùng bộ và cùng kỳ bị loại khỏi thư viện tham chiếu.

## Hai cách vẽ hình

- **Vẽ liền một hình:** AI vẽ trọn khối. Sửa bằng cách khoanh vùng.
- **Ghép mảng:** AI vẽ một tờ gồm 4-6 mảng cùng phong cách trong một lần gọi, code tách rời, AI gợi ý ba cách xếp, code kéo các mảng lơ lửng lại cho liền khối. Người dùng kéo thả, đổi cỡ, nhân bản, thay từng mảng ngay trên bìa. Logo, font, màu vẫn khoá theo nhận diện, và bìa có mảng đứng rời thì không được phát hành.

Khung kéo thả dùng [Konva](https://konvajs.org) (MIT, kèm trong `app/static/vendor/`). Kiểm thử: `tests/e2e_parts.py`.

## Thư mục

- `prompts/`: prompt nguyên văn. `data/runs.jsonl`: log mọi lần gọi AI. `data/ledger.jsonl`: chi phí từng lần. `data/rejected/`: bản nháp bị loại.
- `logs/`: log các lần chạy thật, xuất bằng `tools/export_logs.py`. `runs.jsonl` là prompt và kết quả từng lần gọi AI (nội dung sách đã lược vì là bản quyền của ZIM), `ledger.jsonl` là chi phí từng lần, `jobs.jsonl` là các bước của từng lượt tạo bìa.
- `tools/eval_qc.py`: đo bộ kiểm tra. `tools/sync_refs.py`: cập nhật bìa tham chiếu.

`brand/logo.png` đang là chữ ZIM ACADEMY dựng từ font, chưa phải file logo gốc. Thay ở trang Nhận diện.

## Bìa mẫu

`samples/` có bìa do hệ thống tạo từ AI thật: sách 1 trước và sau khi đổi một mảnh đất, một phương án khác, và sách 2.

## Nhận diện tiêu đề khi tải file

AI đọc tối đa 6 trang đầu (đã bỏ trang bìa) và điền 4 dòng chữ, kèm một câu nói rõ dựa vào đâu. Kỳ phát hành chỉ được điền khi tháng-năm đó có thật trong các trang AI đã đọc; không có thì để trống cho người dùng nhập. AI lỗi thì quay về cách đếm từ khoá. Prompt: `prompts/title.md`.

## Triển khai trên Azure

Đang chạy trên Azure App Service (Linux, B1) từ image trong Azure Container Registry. Máy chủ lấy image bằng managed identity, không dùng mật khẩu kho. Cấu hình cần có: các biến trong `.env.example`, cùng `DATA_DIR=/home/data`, `BRAND_DIR=/home/brand`, `WEBSITES_PORT=8000`, `WEBSITES_ENABLE_APP_SERVICE_STORAGE=true` để bìa và bộ nhận diện không mất khi khởi động lại. Ở lần chạy đầu, app tự chép `brand/` gốc sang `BRAND_DIR`.
