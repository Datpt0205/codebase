---
title: Đặc tả yêu cầu phần mềm, đơn xin nghỉ phép (ví dụ)
version: 0.1.0
updated: 2026-12-28
---

## Mục đích và phạm vi

**Trong phạm vi:** đọc đơn trong thư, tra ngày phép, trình trưởng nhóm, ghi sổ.

**Ngoài phạm vi:** duyệt thay khi trưởng nhóm vắng (đợt sau, chờ CH-01); nhân viên rút đơn (đợt sau, QD-03).

## Người dùng và quyền

Trưởng nhóm duyệt đơn của người trong nhóm mình. Nhân sự gửi câu hỏi lại và nhập đơn không đọc được. Nhân viên chỉ dùng thư.

## Danh sách chức năng

| Mã    | Chức năng         | Ai dùng              | Đợt |
| ----- | ----------------- | -------------------- | --- |
| NP-01 | Nhận và duyệt đơn | Trưởng nhóm, Nhân sự | 1   |

## Yêu cầu chung

| Mã     | Yêu cầu                                                                                  | Cách đo                                    |
| ------ | ---------------------------------------------------------------------------------------- | ------------------------------------------ |
| NFR-01 | Đơn hiện trên màn hình trong 5 phút sau khi thư tới, kể cả lúc 200 thư tới trong 10 phút | giờ thư tới so với giờ hiện đơn            |
| NFR-02 | Nội dung thư không rời máy chủ của công ty                                               | danh sách địa chỉ mà hệ thống gọi ra ngoài |

## Hệ thống bên ngoài

Hộp thư của nhân sự (đọc, gửi) và sổ nghỉ phép (đọc số ngày còn lại, ghi đơn đã duyệt).

## Điều kiện nghiệm thu

Mọi yêu cầu của NP-01 đạt. Lỗi nhỏ còn lại không quá hai, sửa trong một tuần.
