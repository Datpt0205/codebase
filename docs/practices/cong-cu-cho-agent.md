# Ba công cụ giúp agent viết code gọn hơn

Dùng được ngay sau khi tải repo về, không phải cài plugin và không cần Claude
Code. Máy chỉ cần `uv`, `make` và Git.

| Công cụ                                                                     | Để làm gì                                                                                    | Dùng thế nào                             |
| --------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------- | ---------------------------------------- |
| [Karpathy guidelines](https://github.com/multica-ai/andrej-karpathy-skills) | Nhắc agent: nói rõ giả định, viết ít code nhất, chỉ sửa phần được giao, có cách chứng minh   | Agent tự đọc                             |
| [graphify](https://github.com/Graphify-Labs/graphify)                       | Bản đồ code: hàm nằm đâu, file nào dùng nó                                                   | `make graph`, rồi hỏi bằng lệnh bên dưới |
| [deslop-please](https://github.com/deterministic-machines/deslop-please)    | Chỉ ra chỗ nhánh của bạn làm code rối thêm: chép lại phép tính đã có, hai phần gọi vòng nhau | `make slop` trước khi mở pull request    |

Claude Code đọc các skill trong `.claude/skills/`. Codex, Cursor, Copilot và
công cụ khác bắt đầu từ `AGENTS.md` ở thư mục gốc. File này chỉ tới đúng các
skill đó, nên không có bản chép thứ hai.

## Hỏi bản đồ code

```bash
make graph
uvx --from graphifyy==0.9.140 graphify callers effective_scopes    # ai gọi hàm này
uvx --from graphifyy==0.9.140 graphify importers <đường-dẫn-file>  # file nào dùng file này
```

Mở `graphify-out/graph.html` để xem bằng mắt. Code được đọc ngay trên máy,
không gửi đi đâu.

Bản đồ có chỗ thiếu: lệnh gọi đi qua port hoặc container không hiện ra. Trước
khi xoá hay đổi một hàm, tìm thêm tên hàm bằng `git grep`.

## Đọc kết quả `make slop`

Lệnh so nhánh của bạn với `main` và chỉ in phần mới thêm, lỗi cũ không tính. Có
dòng nào thì sửa nguyên nhân, hoặc ghi lý do giữ lại trong pull request. Lệnh này
chưa chặn việc gộp code.

Trên Windows cần mở Docker trước, vì công cụ chưa có bản cho Windows.

## Nâng phiên bản

Cả ba đều ghim phiên bản để ai chạy cũng ra cùng kết quả:

- Karpathy: `npx skills@1.10.1 add multica-ai/andrej-karpathy-skills --skill karpathy-guidelines -a claude-code -y`, rồi đọc phần thay đổi trước khi commit.
- graphify: tìm `graphifyy==` trong repo và sửa mọi chỗ.
- deslop-please: sửa `VERSION` và ba mã kiểm trong `scripts/check_slop.py`.
