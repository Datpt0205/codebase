# Làm Digital Worker với một đội agent

Một người điều khiển, các agent làm việc của BA, PO, UX/UI, SA, tech lead, dev, tester và người soi bảo mật. Bộ này dùng chung cho mọi khách hàng.

| Tài liệu                                                   | Ai đọc                                | Trả lời câu hỏi gì                                     |
| ---------------------------------------------------------- | ------------------------------------- | ------------------------------------------------------ |
| [1. Tổng quan cách làm](01-tong-quan.md)                   | người quản lý, người mới vào đội      | Mười bước là gì, ai làm, người phải quyết ở đâu        |
| [2. Khảo sát và viết yêu cầu](02-khao-sat-va-yeu-cau.md)   | người làm việc với khách ở giai đoạn đầu | Hỏi khách gì, ghi thế nào để người và máy cùng hiểu |
| [3. Nghiệm thu và bàn giao](03-nghiem-thu-va-ban-giao.md)  | người dẫn buổi nghiệm thu             | Chuẩn bị gì, thế nào là đạt, bàn giao những gì         |
| [4. Bộ tài liệu cho agent](04-tai-lieu-cho-agent.md)       | người vận hành đội agent              | Agent đọc gì, sửa ở đâu khi nó làm sai                 |
| [5. Chọn công nghệ theo khách](05-chon-cong-nghe.md)       | SA, tech lead, người bán hàng         | Khi nào dùng API, computer use, model và SDK nào       |

**Bắt đầu:** mở Claude Code trong repo, gõ `/sdlc`. Hoặc:

```bash
make sdlc-new NAME=don-nghi-phep   # tạo bộ tài liệu trống
make sdlc-status                   # đang ở đâu, bước kế là gì
make sdlc-check                    # chỗ nào đứt dấu vết
```

Bản đã điền sẵn để xem: [example](example/). Luật cho agent: [.claude/rules/sdlc.md](../../.claude/rules/sdlc.md).
