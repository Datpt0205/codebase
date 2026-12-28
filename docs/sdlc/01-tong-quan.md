# Tổng quan: một người dẫn một đội agent

Một người vẫn làm được việc của cả đội phát triển, nếu giữ ba điều: mỗi bước để lại tài liệu, người làm không tự chấm bài mình, và con người quyết ở ba chỗ quan trọng nhất.

## Vì sao cần làm có bài bản

Agent viết code rất nhanh. Vì vậy phần chậm và dễ sai đã chuyển sang chỗ khác:

- **Hiểu sai yêu cầu.** Agent không biết thì đoán, và đoán rất trôi chảy.
- **Sửa chỗ này hỏng chỗ kia.** Phiên làm việc sau không nhớ phiên trước đã chốt gì.
- **Tự khen mình.** Hỏi agent "xong chưa", nó thường trả lời là xong.

Model mạnh hơn giúp bớt chứ không chữa hết. Cách chữa là ghi ra giấy, có người khác soi, và có máy kiểm.

## Mười bước, ba lần người quyết

![Mười bước từ khảo sát đến bài học](images/quy-trinh.png)

| Bước                         | Vai               | Làm gì                                                      | Để lại gì                                  | Ai soi                 |
| ---------------------------- | ----------------- | ----------------------------------------------------------- | ------------------------------------------ | ---------------------- |
| 1. Khảo sát                  | BA                | Đọc tài liệu, nghe ghi âm, vẽ quy trình, tìm ngoại lệ       | Bản khảo sát                               | Người                  |
| 2. Viết yêu cầu              | BA                | Tách thành từng chức năng, viết từng yêu cầu kiểm tra được  | SRS cho khách, spec cho máy                | PO, ở bước 3           |
| 3. Soi yêu cầu               | PO                | Tìm chỗ thiếu, sai nguồn, hiểu được hai kiểu                | Biên bản rà soát                           | **Người duyệt, lần 1** |
| 4. Thiết kế màn hình         | UX/UI             | Chọn màn hình, trạng thái, câu chữ, làm bản nháp bấm thử    | Bản giao diện                              | Người dùng thử         |
| 5. Chọn hướng kỹ thuật       | SA                | So ít nhất hai phương án, chạy thử chỗ rủi ro nhất          | Phương án và các quyết định kỹ thuật (ADR) | Tech lead              |
| 6. Chia việc, viết test case | Tech lead, tester | Cắt thành việc nhỏ, viết test case trước khi có code        | Ticket, test case                          | **Người duyệt, lần 2** |
| 7. Viết code                 | Dev               | Mỗi ticket một agent, viết test trước                       | Code và test                               | Agent review code      |
| 8. Kiểm tra                  | Tester, bảo mật   | Đối chiếu code với spec, chạy test tự động, quét theo OWASP | Biên bản đối chiếu và bảo mật              | Ba agent độc lập       |
| 9. Nghiệm thu                | Triển khai        | Khách tự bấm thử theo kịch bản                              | Biên bản nghiệm thu                        | **Khách ký, lần 3**    |
| 10. Rút bài học              | Cả đội            | Biến mỗi lỗi thành một luật hoặc một bài kiểm tra           | Bộ dùng chung tốt hơn                      | Người                  |

Ngoài ba lần đó, đội agent tự chạy. Nó chỉ hỏi khi tài liệu không trả lời được.

## Bốn nguyên tắc giữ chất lượng

- **Người làm và người soi là hai agent khác nhau.** Agent soi bắt đầu từ trang giấy trắng, chỉ được đọc, không được sửa. Nó không biết người làm đã nghĩ gì nên không bị cuốn theo.
- **Mọi thứ lần được về gốc.** Khách nói một câu, câu đó thành quy tắc, thành yêu cầu, thành ticket, thành test, thành một dòng nghiệm thu. Mỗi mắt xích có mã số.
- **Máy kiểm dấu vết, không trông vào trí nhớ.** Một lệnh báo ngay yêu cầu nào chưa ai làm, chưa có test, hoặc được ghi "đã duyệt" mà chưa có tên người duyệt.
- **Mỗi điều chỉ ghi ở một nơi.** Bản SRS gửi khách do máy ghép từ các spec, nên không bao giờ lệch nhau.

## Giao diện: các Digital Worker phải trông như anh em

Khách không nhìn thấy công nghệ phía sau. Họ nhìn màn hình, và hai sản phẩm cư xử khác nhau làm họ mất tin ở cả hai.

- **Một bộ màu, chữ và khung dùng chung** cho mọi Digital Worker. Muốn đổi thì đổi ở một chỗ, mọi sản phẩm đổi theo.
- **Một cách nói cho một việc.** Cùng là "chờ duyệt" thì mọi sản phẩm viết giống nhau.
- **Xem bản nháp cùng người dùng thật trước khi viết code**, ở màn hình khó nhất.

## Làm nhiều dự án và làm với đối tác

- **Đối tác nhận ticket, không nhận lời nói.** Mỗi ticket ghi rõ làm gì, thế nào là xong, không làm gì.
- **Đối tác qua cùng cửa kiểm tra.** Code của họ cũng qua ba agent soi và cùng bộ test.
- **Giao diện và dữ liệu dùng chung do mình giữ.** Đối tác dùng lại, không tự làm bản riêng.
- **Nhìn một lệnh là biết đang ở đâu.** Người mới vào đọc trạng thái và spec, không cần hỏi lại từ đầu.

## Cái gì giữ nguyên, cái gì thay theo khách

| Giữ nguyên                                     | Thay theo khách                                |
| ---------------------------------------------- | ---------------------------------------------- |
| Mười bước và ba lần người quyết                | Quy trình, quy tắc, câu chữ nghiệp vụ          |
| Bộ mẫu tài liệu và lệnh kiểm tra               | Model, SDK, cách nối với hệ thống của khách    |
| Tách dữ liệu từng công ty, phân quyền, nhật ký | Màu thương hiệu, màn hình riêng                |
| Người duyệt trước khi gửi, trả tiền, ghi sổ    | Việc nào được tự chạy, việc nào phải chờ người |

## Điều cần nói thẳng

- **Bộ này mới dựng xong, chưa đi trọn một dự án thật.** Phần kiểm dấu vết đã có test. Phần hướng dẫn agent sẽ còn chỉnh sau dự án đầu.
- **Chưa có số đo nhanh hơn bao nhiêu.** Cần ghi lại ở dự án đầu: số ngày mỗi bước, số lỗi agent soi bắt đúng, số lỗi lọt tới khách.
- **Máy kiểm được dấu vết, không kiểm được ý nghĩa.** Yêu cầu viết sai ý khách thì chỉ có người đọc mới thấy.
- **Việc nhỏ không cần đi đủ mười bước.** Sửa một lỗi mà không đổi cách làm thì chỉ cần một ticket và một test.
