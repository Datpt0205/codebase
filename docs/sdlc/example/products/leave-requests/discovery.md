---
title: Đơn xin nghỉ phép
status: approved
updated: 2026-12-28
approved_by: Người ký trong ví dụ
approved_on: 2026-12-28
---

# Khảo sát: đơn xin nghỉ phép

Ví dụ hư cấu, để thấy một bộ tài liệu đầy đủ trông thế nào.

## Bài toán

Nhân viên xin nghỉ qua thư. Nhân sự đọc từng thư, tra số ngày phép còn lại rồi chuyển trưởng nhóm. Đơn hay bị quên khi trưởng nhóm đi vắng.

## Thành công là gì

- Đơn có câu trả lời trong 1 ngày làm việc. Hôm nay: chưa có số, sẽ đo trên 30 đơn gần nhất.

## Người tham gia

| Vai         | Làm gì trong quy trình | Được quyết gì      | Người thật để hỏi |
| ----------- | ---------------------- | ------------------ | ----------------- |
| Nhân viên   | gửi đơn                | rút đơn của mình   | Nhân viên A       |
| Trưởng nhóm | đọc và trả lời đơn     | duyệt hoặc từ chối | Trưởng nhóm B     |
| Nhân sự     | giữ số ngày phép       | sửa số ngày phép   | Nhân sự C         |

## Quy trình hiện tại

```mermaid
flowchart LR
    A[Nhân viên gửi thư] --> B[Nhân sự đọc, tra ngày phép]
    B --> C[Nhân sự chuyển trưởng nhóm]
    C --> D{Trưởng nhóm trả lời?}
    D -- có --> E[Nhân sự ghi sổ]
    D -- quên --> C
```

## Quy trình mong muốn

```mermaid
flowchart LR
    A[Nhân viên gửi thư] --> B[Digital Worker đọc đơn, tra ngày phép]
    B -- thư thiếu ngày đi hoặc ngày về --> F[Digital Worker soạn câu hỏi lại, nhân sự gửi]
    B -- đủ --> C{Trưởng nhóm duyệt?}
    C -- duyệt --> D[Digital Worker ghi sổ, báo nhân viên]
    C -- từ chối --> G[Digital Worker báo nhân viên]
```

## Trường hợp ngoại lệ

| Trường hợp            | Tần suất      | Hôm nay xử lý thế nào |
| --------------------- | ------------- | --------------------- |
| Thư không ghi ngày về | thường gặp    | nhân sự hỏi lại       |
| Trưởng nhóm vắng      | vài lần/tháng | đơn nằm chờ           |

## Quy tắc nghiệp vụ

| Mã    | Quy tắc                                                        | Ví dụ bằng số                               | Nguồn                           |
| ----- | -------------------------------------------------------------- | ------------------------------------------- | ------------------------------- |
| BR-01 | Đơn cần ngày bắt đầu và ngày kết thúc                          | "nghỉ từ 5/3" chưa đủ                       | Quy chế nghỉ phép, mục 2        |
| BR-02 | Không duyệt quá số ngày phép còn lại                           | còn 3 ngày, xin 4 ngày thì không duyệt được | Quy chế nghỉ phép, mục 4        |
| BR-03 | Chỉ trưởng nhóm của nhân viên được duyệt                       | trưởng nhóm khác không duyệt thay           | Nhân sự C, phỏng vấn 2026-12-20 |
| BR-04 | Số ngày xin là số ngày làm việc, tính cả ngày đầu và ngày cuối | thứ Năm 5/3 đến thứ Sáu 6/3 là 2 ngày       | Quy chế nghỉ phép, mục 3        |

## Dữ liệu và hệ thống

| Hệ thống     | Đọc gì          | Ghi gì       | Cách nối cho phép | Ai cấp quyền |
| ------------ | --------------- | ------------ | ----------------- | ------------ |
| Sổ nghỉ phép | số ngày còn lại | đơn đã duyệt | API               | Nhân sự C    |

## Quyết định

| Mã    | Ngày       | Ai        | Nội dung                                                           |
| ----- | ---------- | --------- | ------------------------------------------------------------------ |
| QD-01 | 2026-12-21 | Nhân sự C | Digital Worker ghi sổ sau khi trưởng nhóm đã duyệt                 |
| QD-02 | 2026-12-21 | Nhân sự C | Digital Worker tự gửi thư báo kết quả, vì thư chỉ đi trong công ty |
| QD-03 | 2026-12-21 | Nhân sự C | Nhân viên rút đơn để đợt sau, trước mắt nhắn nhân sự               |

## Câu hỏi còn mở

| Mã    | Câu hỏi                             | Hỏi ai    | Chặn? | Trả lời |
| ----- | ----------------------------------- | --------- | ----- | ------- |
| CH-01 | Trưởng nhóm vắng thì ai duyệt thay? | Nhân sự C | không |         |
