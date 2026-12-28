# Nghiệm thu và bàn giao

Buổi nghiệm thu tốt là buổi không có gì bất ngờ. Khách tự bấm, từng dòng có kết quả và tên người xác nhận, và mỗi dòng lần được về yêu cầu khách đã ký.

## Thống nhất trước, từ lúc ký yêu cầu

| Cần chốt                                 | Gợi ý                                                                              |
| ---------------------------------------- | ---------------------------------------------------------------------------------- |
| Thế nào là đạt                           | Mọi yêu cầu bắt buộc đạt. Lỗi nhỏ được để lại tối đa bao nhiêu, sửa trong mấy ngày |
| Ai ký                                    | Tên người, không chỉ tên phòng                                                     |
| Thử trên dữ liệu nào                     | Dữ liệu giống thật, khách đồng ý trước                                             |
| Phần AI đọc đúng bao nhiêu thì chấp nhận | Một tỷ lệ trên một bộ hồ sơ cố định, kèm việc phải làm khi AI không chắc           |
| Yêu cầu mới phát sinh                    | Ghi riêng, báo giá riêng, không chặn nghiệm thu                                    |

Phần AI cần nói rõ vì nó không đúng tuyệt đối. Khách yên tâm khi thấy hai điều: khi không chắc thì nó nói là không chắc, và việc quan trọng luôn có người duyệt.

## Trước buổi nghiệm thu một tuần

- [ ] Đối chiếu code với spec: mọi yêu cầu đều "Có".
- [ ] Test tự động đã chạy hết. Bài nào chưa chạy thì ghi là chưa chạy.
- [ ] Đã soi theo OWASP, không còn lỗi nghiêm trọng.
- [ ] Đã đi thử kịch bản nghiệm thu từ đầu đến cuối, bằng tài khoản như của khách.
- [ ] Mọi màn hình đã được nhìn tận mắt, cả lúc trống và lúc lỗi.
- [ ] Gửi kịch bản cho khách đọc trước.

## Trong buổi nghiệm thu

1. **Khách cầm chuột.** Mình đọc từng bước, khách bấm.
2. **Ghi kết quả ngay,** bằng lời của khách: đạt, hoặc không đạt và vì sao.
3. **Khách nói "không đúng ý tôi" thì mở yêu cầu ra xem.** Phần mềm khác yêu cầu là lỗi, mình sửa. Phần mềm đúng yêu cầu nhưng khách muốn khác là thay đổi, ghi vào danh sách riêng.
4. **Không sửa tại chỗ.** Ghi lại, sửa sau, thử lại.
5. **Ký trước khi rời phòng,** kể cả khi còn việc nhỏ. Việc còn lại ghi rõ ai làm, hạn nào.

| Mã     | Yêu cầu  | Các bước                                               | Phải thấy                 | Kết quả | Người xác nhận, ngày |
| ------ | -------- | ------------------------------------------------------ | ------------------------- | ------- | -------------------- |
| UAT-01 | NP-01.01 | Gửi thư xin nghỉ hai ngày, mở danh sách chờ sau 5 phút | Đơn hiện ra, đúng số ngày |         |                      |
| UAT-02 | NP-01.03 | Duyệt đơn xin 4 ngày khi còn 3                         | Bị từ chối, thấy lý do    |         |                      |

## Bàn giao những gì

| Món                                                                | Dành cho                        |
| ------------------------------------------------------------------ | ------------------------------- |
| SRS đã ký và biên bản nghiệm thu                                   | người quản lý bên khách         |
| Hướng dẫn sử dụng theo từng vai                                    | người dùng                      |
| Hướng dẫn vận hành: bật, tắt, xem lỗi, sao lưu, khôi phục          | IT của khách                    |
| Kiến trúc, bảo mật, dữ liệu đi đâu                                 | IT và bộ phận an toàn thông tin |
| Tài khoản và mật khẩu, gửi qua kênh an toàn, đổi ngay sau khi nhận | IT                              |
| Danh sách việc còn lại và người chịu trách nhiệm                   | cả hai bên                      |
| Gọi ai khi có sự cố, trả lời trong bao lâu                         | cả hai bên                      |

**Diễn tập khôi phục dữ liệu một lần trước mặt IT của khách.** Bản sao lưu chưa từng khôi phục thử thì chưa chắc dùng được.

## Sau nghiệm thu

- **Theo dõi thước đo thành công đã chốt lúc khảo sát** trong những tuần đầu. Đây là bằng chứng tốt nhất cho lần bán tiếp theo.
- **Rút bài học trong tuần.** Mỗi lỗi khách tìm ra phải thành một bài kiểm tra hoặc một luật, để dự án sau không gặp lại.
