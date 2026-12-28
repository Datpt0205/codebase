---
updated: 2026-12-28
specs: [NP-01]
---

# Giao diện: đơn xin nghỉ phép

## Người dùng và việc họ mở màn hình để làm

Trưởng nhóm mở vài phút mỗi ngày để trả lời đơn đang chờ. Nhân sự mở khi có đơn cần hỏi lại.

## Bản đồ màn hình

| Màn hình        | Đường dẫn       | Vai                  | Việc chính (một việc)   | Spec  |
| --------------- | --------------- | -------------------- | ----------------------- | ----- |
| Đơn chờ trả lời | /leave          | Trưởng nhóm, Nhân sự | chọn đơn cần trả lời    | NP-01 |
| Một đơn         | /leave/[id]     | Trưởng nhóm, Nhân sự | duyệt hoặc từ chối      | NP-01 |

## Từng màn hình

**Đơn chờ trả lời.** Đứng đầu là số đơn chờ mình. Trống: "Không có đơn nào chờ bạn." Lỗi: "Chưa tải được danh sách, thử lại."

**Một đơn.** Đứng đầu là số ngày xin và số ngày còn lại. Ngày do máy đọc có nhãn "Đọc từ thư" và câu gốc bên cạnh. Chờ ghi sổ: "Đã duyệt, đang chờ ghi sổ. Hệ thống sẽ thử lại."

## Dùng lại và làm mới

| Thành phần          | Có sẵn trong @dw/ui hoặc antd | Làm mới vì sao |
| ------------------- | ----------------------------- | -------------- |
| Khung, bảng, nhãn   | có                            |                |

## Token cần thêm hoặc đổi

Không có.
