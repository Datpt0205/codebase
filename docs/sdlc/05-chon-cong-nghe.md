# Chọn công nghệ theo khách

Cách làm thì giữ, công nghệ thì thay. Thứ chạy tốt ở khách này chỉ là một gợi ý cho khách sau, không phải câu trả lời.

## Hỏi bảy câu trước khi chọn

| Câu hỏi                                                           | Vì sao cần biết                                          |
| ----------------------------------------------------------------- | -------------------------------------------------------- |
| Dữ liệu được phép đi tới đâu?                                     | Loại ngay những model và chỗ đặt máy không dùng được     |
| Khách đang có sẵn model nào?                                      | Chọn bộ khung chạy agent (harness) hợp với model đó      |
| Phần mềm của khách có API không, và chủ của nó có chịu mở không?  | Quyết định cách nối                                      |
| Ai duyệt việc mở kết nối, mất bao lâu?                            | Thường là việc dài nhất trong kế hoạch                   |
| Máy chủ hoặc ngân sách mỗi tháng, và giờ cao điểm bao nhiêu việc? | Chọn cỡ model                                            |
| Ai vận hành sau bàn giao, họ quen gì?                             | Không để lại thứ không ai trông được                     |
| Chính sách cấm gì?                                                | Ví dụ cấm chụp màn hình thì không dùng computer use được |

## Nối với phần mềm của khách: bốn cách

| Cách                                                   | Chọn khi                                         | Đổi lại                             |
| ------------------------------------------------------ | ------------------------------------------------ | ----------------------------------- |
| **API**                                                | có API và chủ của nó chịu mở                     | phải chờ duyệt                      |
| **Đọc thẳng cơ sở dữ liệu** hoặc qua một cổng          | phần mềm đặt tại chỗ, không có API, khách đồng ý | phụ thuộc cấu trúc bên trong của họ |
| **Trao đổi file hoặc thư**                             | hai bên vốn đã làm vậy                           | chậm, định dạng hay đổi             |
| **Computer use**: agent nhìn màn hình và bấm như người | không có API, hoặc khách không muốn mở           | chậm nhất, màn hình đổi là hỏng     |

Dùng computer use thì cần thêm năm chốt an toàn: tài khoản riêng với quyền ít nhất, giới hạn số bước, chụp màn hình từng bước, đọc lại sau khi ghi, và có người duyệt trước mọi việc không quay lại được.

Dù chọn cách nào, phần còn lại của sản phẩm không cần biết. Sau này khách mở API thì chỉ thay một mảnh.

## Chọn model và bộ khung bằng cách chạy thử

1. Liệt kê những model môi trường của khách cho phép.
2. Lấy 10 đến 30 tình huống giống thật từ spec, dùng dữ liệu hư cấu. Có cả tình huống cài bẫy và tình huống thiếu thông tin.
3. Chạy mỗi model trong bộ khung hợp với nó nhất, và trong bộ khung mặc định của mình.
4. So bốn thứ: đúng bao nhiêu, biết từ chối đúng lúc không, mỗi việc mất bao lâu, mỗi việc tốn bao nhiêu.
5. Chọn cái rẻ nhất trong số đạt. Ghi lại con số và ngày đo, vì vài tháng sau có thể đã khác.

| Tình huống                                | Bắt đầu từ                                              |
| ----------------------------------------- | ------------------------------------------------------- |
| Các bước đã rõ, vài bước cần model đọc    | bộ khung mặc định của nền tảng, có sẵn duyệt và nhật ký |
| Việc mở, thao tác trên file hoặc màn hình | bộ khung agent hợp với model, chạy trong hộp cách ly    |
| Khách đã chuẩn hóa theo SDK của một hãng  | dùng SDK đó, bọc lại để sau này thay được               |
| Chỉ đọc hoặc phân loại một lần            | gọi model một lần, không cần agent                      |

## Khi nào ưu tiên nhanh, khi nào ưu tiên chắc

- **Ưu tiên nhanh** khi sai thì rẻ và thấy ngay: bản nháp, màn hình nội bộ, việc có người kiểm lại.
- **Ưu tiên chắc** khi sai thì đắt: tiền, hợp đồng, thư gửi ra ngoài, ghi vào sổ chính, dữ liệu giữa các công ty.

## Những thứ không đem ra đổi

Khách nào cũng cần, và nhanh rẻ đến đâu cũng không bỏ:

- dữ liệu công ty này không bao giờ lộ sang công ty khác;
- máy chủ kiểm tra quyền, không chỉ ẩn nút;
- việc quan trọng có người duyệt;
- mọi việc agent làm đều có nhật ký, và có nút dừng.

## Nói với khách thế nào

- **Bán kết quả và sự vừa vặn,** không bán tên công nghệ.
- **Nói rõ phần nào may đo:** quy trình, câu chữ, cách nối, model.
- **Nói rõ phần nào có sẵn:** đó là lý do mình nhanh và rẻ.
- **Không hứa điều chưa chạy thử.** Có một bản thử nhỏ trên đúng môi trường của họ thì thuyết phục hơn mọi slide.
