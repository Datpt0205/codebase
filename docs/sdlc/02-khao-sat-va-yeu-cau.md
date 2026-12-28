# Khảo sát và viết yêu cầu

Tài liệu này dành cho người đi gặp khách. Làm xong, bạn có một bản SRS để khách ký, và bộ spec để agent làm theo, viết từ cùng một nguồn.

## Trước buổi gặp

- **Xin trước:** quy trình đang dùng, biểu mẫu, và ba hồ sơ thật gần nhất (che thông tin nhạy cảm nếu cần).
- **Xin gặp đúng người:** người trực tiếp làm việc đó hằng ngày, không chỉ trưởng phòng.
- **Xin phép ghi âm.** Bản ghi âm là nguồn tốt nhất cho agent BA.
- **Đưa tài liệu cho agent đọc trước.** Nó soạn sẵn những câu hỏi tài liệu chưa trả lời được.

## Trong buổi gặp: đi theo một hồ sơ thật

Đừng hỏi "quy trình của anh chị thế nào". Hãy mở một hồ sơ thật và đi từ đầu đến cuối.

| Hỏi                                                                   | Để biết             |
| --------------------------------------------------------------------- | ------------------- |
| Hồ sơ này bắt đầu từ đâu? Ai nhận đầu tiên?                           | điểm bắt đầu        |
| Anh chị mở phần mềm nào, nhìn vào ô nào?                              | dữ liệu cần đọc     |
| Dựa vào đâu để quyết như vậy? Con số đó từ đâu ra?                    | quy tắc và nguồn    |
| Lần gần nhất làm sai là khi nào? Sai thì sao?                         | rủi ro              |
| Thiếu giấy tờ, đến muộn, gửi hai lần, đổi ý sau khi duyệt thì làm gì? | ngoại lệ            |
| Người phụ trách đi vắng thì ai làm?                                   | quyền và ủy quyền   |
| Việc nào máy tự làm được, việc nào phải có người gật?                 | mức tự động         |
| Sau ba tháng, nhìn vào đâu để nói là đáng tiền?                       | thước đo thành công |

Hỏi thêm về kỹ thuật, vì câu trả lời quyết định cách làm: dữ liệu được phép đi tới đâu, phần mềm đang dùng có mở API không, ai duyệt việc mở và mất bao lâu. Danh sách đầy đủ ở tài liệu số 5.

## Sau buổi gặp: ghi lại thành bốn loại

| Loại            | Nghĩa là                           | Ví dụ                                                |
| --------------- | ---------------------------------- | ---------------------------------------------------- |
| Quy tắc (BR)    | điều khách đã xác nhận, có nguồn   | Không duyệt quá số ngày phép còn lại. Quy chế, mục 4 |
| Quyết định (QD) | điều đã chốt, có ngày và tên người | Ghi sổ sau khi trưởng nhóm duyệt. Chị C, 21/12       |
| Câu hỏi (CH)    | điều chưa ai trả lời               | Trưởng nhóm vắng thì ai duyệt thay?                  |
| Yêu cầu         | điều phần mềm phải làm             | xem phần dưới                                        |

**Không có nguồn thì đó là câu hỏi, không phải quy tắc.** Đây là chỗ hay sai nhất. Agent và cả con người đều thích điền vào chỗ trống bằng điều nghe hợp lý.

## Viết một yêu cầu: khi nào, thì sao, từ đâu

| Viết chưa được                      | Vì sao                             | Viết lại                                                                                    |
| ----------------------------------- | ---------------------------------- | ------------------------------------------------------------------------------------------- |
| Hệ thống xử lý đơn nhanh chóng      | "nhanh" mỗi người hiểu một kiểu    | Khi thư tới hộp thư, thì đơn hiện trên màn hình trong 5 phút                                |
| Kiểm tra số ngày phép hợp lệ        | không rõ thế nào là hợp lệ         | Khi còn 3 ngày mà xin 4, thì nút Duyệt bị từ chối với câu "Còn 3 ngày phép, đơn xin 4 ngày" |
| Gọi API cập nhật bảng leave_balance | nói cách làm, khách không đọc được | Khi trưởng nhóm đã duyệt, thì đơn được ghi vào sổ đúng một lần                              |

Năm điều cần nhớ:

1. **Dùng từ của người làm việc đó.** Khách đọc phải hiểu ngay.
2. **Mỗi dòng một kết quả.** Có chữ "và" nối hai việc thì tách đôi.
3. **Luôn có ví dụ bằng số.**
4. **Viết cả lúc hỏng:** thiếu giấy tờ, phần mềm kia không trả lời, model không chắc.
5. **Viết ai không được làm,** không chỉ ai được làm.

## SRS và spec khác nhau ở đâu

|          | SRS                                                                 | Spec                                 |
| -------- | ------------------------------------------------------------------- | ------------------------------------ |
| Ai đọc   | khách, người ký                                                     | agent, người sửa phần mềm            |
| Nội dung | phạm vi, người dùng, quy trình, yêu cầu chung, và mọi spec ghép vào | một chức năng, từng yêu cầu có mã số |
| Ai viết  | BA viết phần mở đầu, máy ghép phần còn lại                          | BA                                   |

Vì SRS được ghép từ spec, sửa một yêu cầu chỉ sửa một chỗ.

## Trước khi đưa khách ký

- [ ] Mỗi bước trong quy trình đều có yêu cầu, hoặc được ghi rõ là ngoài phạm vi.
- [ ] Agent PO đã soi và không còn điểm phải sửa.
- [ ] Không còn câu hỏi chặn nào chưa trả lời.
- [ ] Có mục "ngoài phạm vi". Đây là phần tránh tranh cãi nhiều nhất lúc nghiệm thu.
- [ ] Thống nhất luôn thế nào là đạt. Đừng để tới ngày nghiệm thu mới bàn.
