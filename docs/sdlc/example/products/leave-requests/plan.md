---
status: approved
updated: 2026-12-28
specs: [NP-01]
adr: []
approved_by: Người ký trong ví dụ
approved_on: 2026-12-28
---

# Phương án kỹ thuật: đơn xin nghỉ phép

## Môi trường của khách

| Câu hỏi                     | Trả lời                         | Nguồn     |
| --------------------------- | ------------------------------- | --------- |
| Dữ liệu được đi tới đâu     | chỉ trong máy chủ của công ty   | Nhân sự C |
| Sổ nghỉ phép có API không   | có, đọc và ghi                  | Nhân sự C |
| Ai duyệt kết nối, mất bao lâu | IT của công ty, khoảng một tuần | Nhân sự C |
| Model đang có               | một model chạy tại chỗ          | Nhân sự C |
| Giờ cao điểm                | 200 thư trong 10 phút           | Nhân sự C |
| Ai vận hành, cấm gì         | IT của công ty; cấm gửi thư ra ngoài | Nhân sự C |

## Các lựa chọn

| Quyết định      | Phương án                           | Được gì                        | Mất gì                         | Bằng chứng                      |
| --------------- | ----------------------------------- | ------------------------------ | ------------------------------ | ------------------------------- |
| Cách ghi sổ     | API của sổ nghỉ phép                | nhanh, có mã lỗi rõ            | chờ cấp quyền                  | tài liệu API, xem 2026-12-22    |
| Cách ghi sổ     | computer use trên màn hình sổ       | không cần cấp API              | chậm, hỏng khi màn hình đổi    | chưa chạy thử vì đã có API      |

## Đã chọn

| Quyết định  | Chọn | Vì sao                          | ADR |
| ----------- | ---- | ------------------------------- | --- |
| Cách ghi sổ | API  | khách đã mở, có mã chống ghi trùng | không cần, đổi lại dễ |

## Ghép vào codebase

Một bounded context mới. Dùng lại phần duyệt, nhật ký, gọi model và khung màn hình của nền tảng. **Làm mới:** bộ nhận thư và gửi thư, vì nền tảng chưa có, đặt sau một port. Điều kiện "đúng trưởng nhóm" là một `decision_guards`; số ngày còn lại được tra lại ngay trước khi ghi sổ.

## Điểm kiểm thử

Máy chủ (duyệt, từ chối) với sổ giả lập, và bước đọc thư với bộ thư mẫu.

## Rủi ro

| Rủi ro                              | Ảnh hưởng              | Cách giảm                                              | Ai theo dõi |
| ----------------------------------- | ---------------------- | ------------------------------------------------------ | ----------- |
| Model đọc chậm lúc 200 thư cùng tới | trễ quá 5 phút         | đo thời gian một thư, rồi tính số luồng trước ticket 03 | SA          |
| Sổ đã ghi nhưng trả lời bị mất      | ghi hai lần khi thử lại | mã chống trùng lấy từ mã đơn                          | SA          |

## Thứ tự làm

Ticket 01 đi từ một thư mẫu tới sổ, có sẵn mọi chốt từ chối. Ticket 02 thêm phần hỏi lại và báo kết quả. Ticket 03 nối hộp thư thật và đo giờ cao điểm.
