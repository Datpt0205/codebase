# Tổ chức code để sửa một chỗ không hỏng chỗ khác

> **Đây là điểm nghẽn lớn nhất đã gặp, và là luật số một khi viết code.**
> Mỗi câu hỏi nghiệp vụ chỉ có một nơi trả lời. Trước khi viết một điều kiện,
> một phép so sánh hay một phép làm tròn: nói ra câu hỏi, tìm chủ của nó, gọi
> chủ đó. Nếu nhiều nơi đang trả lời, gộp lại rồi mới sửa.
>
> Luật cho agent: `.claude/rules/00-one-answer-per-question.md`. Phép kiểm:
> `scripts/check_structure.py`. Sổ câu hỏi: `docs/questions.yaml` của từng
> nghiệp vụ.

Dành cho người và agent viết code ở mọi dự án có quy trình nghiệp vụ dài: hồ sơ
đi qua nhiều bước, nhiều bên, nhiều ngày. Rút ra từ một dự án thật (tháng
12/2026): 290 nghìn dòng Python viết trong ba tháng, đúng kiến trúc phân lớp,
dùng OOP, có test, mà sửa mãi vẫn ra lỗi mới.

## Bài học chính

Phân lớp đúng (domain, application, adapters) chỉ quyết định **ai được gọi ai**.
Nó không quyết định **ai được trả lời câu hỏi nào**. Khi một câu hỏi nghiệp vụ
("hồ sơ này đang chờ ai", "hai đơn này có giống nhau không") được trả lời ở
nhiều nơi, mỗi lần sửa chỉ đúng ở một nơi.

Class cũng vậy. Một class 7.600 dòng với 388 hàm vẫn là OOP về hình thức, nhưng
mọi hàm trong nó đọc và sửa được mọi dữ liệu của nó, nên không có gì được bao
gói.

## Dấu hiệu nhận ra sớm

| Dấu hiệu                                                      | Cách đo                                           |
| ------------------------------------------------------------- | ------------------------------------------------- |
| Cùng vài tệp bị sửa trong hầu hết các lần sửa lỗi             | `git log --name-only`, đếm theo tệp               |
| Điều kiện theo trạng thái nằm rải rác                         | đếm phép so sánh `status` ngoài tệp chủ của nó    |
| Màn hình tự suy ra bước tiếp theo                             | đếm phép so sánh `status` trong code giao diện    |
| Câu SQL hoặc màn hình viết lại một hàm của domain             | tìm chú thích kiểu "giống hàm X, nhưng đọc thẳng" |
| Nhiều hàm tên `same_`, `compare_`, `differs` cho cùng một thứ | tìm theo tên hàm                                  |
| Lỗi đã sửa quay lại dưới số khác                              | sổ lỗi                                            |
| Hai câu trên cùng một trang nói ngược nhau                    | chạy thử theo kịch bản                            |

Từ hai dấu hiệu trở lên thì dừng thêm tính năng và tìm nguyên nhân chung. Sửa
từng lỗi lúc này làm số điều kiện tăng thêm.

## Bảy quy tắc

1. **Một câu hỏi nghiệp vụ có một hàm trả lời.** Trang, danh sách, thư nhắc,
   báo cáo và job nền đều gọi hàm đó. Trước khi viết một điều kiện, tìm xem câu
   hỏi đã có chủ chưa.
2. **Trạng thái là các dữ kiện, không phải một nhãn.** "Đã hỏi khách", "đã ghi
   lên hệ thống ngoài", "đã gửi thư" là các dữ kiện độc lập, mỗi dữ kiện có
   thời điểm riêng. Một nhãn trạng thái không chứa nổi chúng, nên người viết sẽ
   thêm điều kiện quanh nhãn. Nhãn chỉ để hiển thị và được tính ra từ dữ kiện.
3. **Dữ kiện nằm đúng cấp của nó.** Nếu mỗi dòng hàng có thể chờ một người khác
   nhau thì việc chờ thuộc về dòng, không thuộc về đơn.
4. **Một kiểu cho mỗi giá trị nghiệp vụ.** Đơn giá, số lượng kèm đơn vị, ngày
   giao, số dòng, tên công ty: mỗi thứ là một kiểu nhỏ, giữ luôn cách làm tròn,
   đổi đơn vị và so sánh. Không so sánh số trần hay chuỗi trần ở nơi gọi.
5. **Chia bên trong mỗi nghiệp vụ theo chủ đề.** Ví dụ một đơn hàng gồm đọc đơn,
   mã hàng, giá, ngày giao, ghi hệ thống ngoài, xác nhận, thay đổi. Mỗi chủ đề có
   dữ liệu riêng và một cửa vào. Ranh giới này được công cụ kiểm tra, như ranh
   giới giữa các lớp.
6. **Giao diện hiển thị, máy chủ quyết định.** Máy chủ trả về bước tiếp theo, ai
   làm, nút nào bấm được và lý do nút bị khóa. Giao diện không đọc trạng thái để
   tự suy ra.
7. **Quy tắc nào cũng có phép kiểm tự động.** Dự án rút ra bài này đã ghi sẵn
   "mỗi dữ kiện một chủ" trong hướng dẫn, nhưng không có gì đo nên vẫn bị vi
   phạm ở đúng những câu hỏi quan trọng nhất.

## Các phép kiểm cần có từ ngày đầu

- **Trần kích thước:** tệp 800 dòng, class 400 dòng, hàm 80 dòng. Code cũ vượt
  trần thì ghi mức hiện tại; CI chỉ cho giảm, không cho tăng.
- **Đếm điều kiện trạng thái** ngoài tệp chủ, ở cả máy chủ và giao diện: cũng chỉ
  cho giảm.
- **Ranh giới chủ đề** bằng công cụ kiểm tra import.
- **Kịch bản trọn luồng:** mỗi luồng người dùng thật là một test từ đầu vào tới
  kết quả cuối. Có nó trước khi có test từng mảnh thứ một trăm.
- **Kiểm chéo các nơi hiển thị:** với cùng một hồ sơ, trang, danh sách và thư nhắc
  phải nói cùng một bước tiếp theo.

Các con số trần là điểm khởi đầu, chưa được đo là tối ưu; dự án tự chỉnh.

- **Sổ câu hỏi:** mỗi nghiệp vụ có một tệp ghi câu hỏi, chủ của nó và những nơi
  còn trả lời thừa. CI báo lỗi khi một câu hỏi có thêm nơi trả lời, hoặc khi sổ
  chỉ tới một hàm không còn.
- **Chốt lúc commit:** máy hỏi thay đổi này trả lời câu hỏi nào, chủ ở đâu, trước
  và sau có bao nhiêu nơi trả lời.

## Khi sửa một lỗi

1. Viết câu hỏi nghiệp vụ mà code đã trả lời sai.
2. Tìm mọi nơi đang trả lời câu hỏi đó.
3. Nếu có hơn một nơi, gộp về một hàm rồi mới sửa. Không sửa riêng nơi bị báo.
4. Viết test ở hàm chung, và một kịch bản trọn luồng đi qua nó.
5. Trong mô tả thay đổi, ghi số nơi trả lời trước và sau. Số này không được tăng.

## Khi nhiều agent cùng viết

- Chia việc theo chủ đề, không theo số lỗi. Một chủ đề có một người viết tại một
  thời điểm.
- Phần lõi (trạng thái, quyết định) chỉ có một nhánh mở tại một thời điểm.
- Agent làm đúng yêu cầu trước mắt và không tự thấy những nơi khác đang trả lời
  cùng câu hỏi. Phiếu giao việc phải nêu chủ của câu hỏi, hoặc yêu cầu tìm ra chủ
  trước khi viết.
- Đặc tả viết theo từng trường hợp ("khi A thì B") cần kèm một bảng trạng thái
  chung. Thiếu bảng này, mỗi dòng đặc tả thành một điều kiện riêng trong code.

## Dọn một hệ thống đang chạy

Không viết lại từ đầu. Với từng câu hỏi:

1. Khóa hành vi hiện tại bằng kịch bản trọn luồng.
2. Viết hàm chung bên cạnh code cũ.
3. Chạy song song trên mọi hồ sơ đang có và ghi những hồ sơ hai bên trả lời khác
   nhau. Mỗi chỗ khác là một lỗi đang ẩn, hoặc một quy tắc chưa ai viết ra.
4. Chuyển từng nơi đọc sang hàm chung, xóa bản cũ ngay trong lần đó.
5. Hạ mức trần trong CI xuống con số mới.
