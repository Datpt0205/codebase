# Làm Digital Worker với một đội agent

Tài liệu này cho người mới. Đọc xong bạn biết ba điều: một Digital Worker được làm ra thế nào, đội agent làm phần nào, và phần nào là của bạn.

## 1. Hiểu nhanh trong hai phút

**Digital Worker** là phần mềm làm việc như một nhân viên: đọc thư, đọc hồ sơ, tra dữ liệu, soạn sẵn kết quả, rồi đưa người có quyền duyệt. Khách hàng dùng nó.

**Đội agent** là các AI giúp bạn xây ra Digital Worker. Mỗi agent đóng một vai trong đội làm phần mềm. Chúng chạy trong Claude Code, và đọc sổ tay nghề (skill) của từng vai để làm đúng cách. Bạn dùng chúng.

**Bạn** là người dẫn đội. Bạn mang thông tin thật về, trả lời câu hỏi và ra quyết định. Agent viết tài liệu, viết code và kiểm tra lẫn nhau.

| Từ hay gặp        | Nghĩa là                                                                                                  |
| ----------------- | --------------------------------------------------------------------------------------------------------- |
| BA, PO            | Người phân tích nghiệp vụ. Người chịu trách nhiệm yêu cầu có đúng và đủ không                             |
| UX, SA            | Người thiết kế màn hình. Người chọn cách làm về kỹ thuật                                                  |
| Tech lead, DevOps | Người dẫn đội dev. Người lo máy chủ và đưa phần mềm lên chạy                                              |
| SRS               | Bản yêu cầu để khách đọc và ký                                                                            |
| Spec              | Cũng những yêu cầu đó, chia nhỏ và đánh số để agent làm theo                                              |
| Ticket            | Một phần việc nhỏ, giao được cho một agent                                                                |
| Model             | Bộ não AI. Mỗi hãng có vài loại, mạnh và đắt khác nhau                                                    |
| API               | Cửa để hai phần mềm nói chuyện với nhau                                                                   |
| OWASP Top 10      | Danh sách lỗ hổng bảo mật hay gặp nhất, cả ngành dùng chung                                               |
| Codebase          | Bộ khung có sẵn: đăng nhập, phân quyền, duyệt, nhật ký, chạy AI. Digital Worker nào cũng xây tiếp trên đó |

## 2. Xem một việc đi từ đầu đến cuối

Ví dụ hư cấu: công ty muốn một Digital Worker xử lý thư xin nghỉ phép.

1. **Bạn gặp khách,** ghi âm, xin quy chế và vài đơn thật. Đưa hết cho agent BA.
2. **Agent BA vẽ quy trình và hỏi lại** chỗ chưa rõ: "Trưởng nhóm đi vắng thì ai duyệt?" Bạn hỏi khách, mang câu trả lời về.
3. **Agent BA viết yêu cầu.** Một dòng trong đó: khi còn 3 ngày phép mà xin 4, nút Duyệt bị từ chối với câu "Còn 3 ngày phép, đơn xin 4 ngày".
4. **Agent PO soát lại,** chỉ ra chỗ thiếu, agent BA sửa. **Bạn và khách đọc, khách ký yêu cầu.**
5. **Agent UX vẽ màn hình, agent SA chọn cách làm, agent tech lead chia thành ba ticket.** **Người phụ trách kỹ thuật duyệt cách làm.**
6. **Agent dev viết code từng ticket.** Ba agent khác đối chiếu với yêu cầu, xem test, soát bảo mật.
7. **Agent DevOps chuẩn bị bản chạy thử,** người giữ máy chủ bấm lệnh đưa lên.
8. **Khách tự bấm thử:** duyệt một đơn xin 4 ngày khi còn 3, thấy đúng câu báo. **Khách ký nghiệm thu.** Đúng bản đó được đưa vào chạy thật.

Mỗi dòng khách ký đều tra ngược được về câu khách đã nói lúc đầu.

## 3. Mười bước và ba lần duyệt

![Mười bước từ khảo sát đến bài học](images/quy-trinh.png)

| Bước                       | Agent đóng vai     | Để lại gì                         | Ai soát                                   |
| -------------------------- | ------------------ | --------------------------------- | ----------------------------------------- |
| 1. Khảo sát                | BA                 | Quy trình, quy tắc, câu hỏi       | Bạn                                       |
| 2. Viết yêu cầu            | BA                 | SRS, spec                         | PO, ở bước 3                              |
| 3. Soát yêu cầu            | PO                 | Biên bản rà soát                  | **Duyệt lần 1: bạn và khách**             |
| 4. Thiết kế màn hình       | UX                 | Bản giao diện, bản nháp bấm thử   | Người dùng thử                            |
| 5. Chọn cách làm           | SA                 | Phương án kỹ thuật                | Tech lead                                 |
| 6. Chia việc               | Tech lead, tester  | Ticket, test case                 | **Duyệt lần 2: người phụ trách kỹ thuật** |
| 7. Viết code               | Dev                | Code và test                      | Agent review code                         |
| 8. Kiểm tra                | Tester, bảo mật    | Biên bản đối chiếu, test, bảo mật | Ba agent độc lập                          |
| 9. Đưa lên máy, nghiệm thu | DevOps, triển khai | Bản chạy thử, biên bản nghiệm thu | **Duyệt lần 3: khách ký**                 |
| 10. Rút bài học            | Cả đội             | Luật hoặc bài kiểm tra mới        | Bạn                                       |

**Trước bước 1 còn một việc:** khảo sát trước khi ký hợp đồng, để biết có nên nhận và báo giá bao nhiêu (phần 6).

**Người luôn giữ thêm bốn việc nhỏ:** trả lời câu hỏi của agent, gộp code vào bản chung, bấm lệnh đưa lên máy chủ, cấp quyền và mật khẩu. Còn lại agent tự chạy.

Bốn nguyên tắc giữ chất lượng:

- **Người làm và người soát là hai agent khác nhau.** Agent soát chỉ được đọc, và không biết người làm đã nghĩ gì.
- **Mọi thứ tra ngược được.** Lời khách, yêu cầu, ticket, test và dòng nghiệm thu nối với nhau bằng mã số.
- **Máy nhắc chỗ sót.** Một lệnh báo ngay yêu cầu nào chưa ai làm, chưa có test, hoặc chưa ai duyệt mà đã bắt đầu làm.
- **Mỗi điều chỉ ghi một nơi.** Bản SRS do máy ghép từ các spec, nên hai bản không lệch nhau.

**Cần nhanh để cho khách xem trước?** Chọn đúng một phần nhỏ nhất, đi hết các bước với riêng phần đó, rồi mới mở rộng. Đừng làm tắt bước cho cả dự án.

## 4. Buổi đầu tiên

1. **Nhờ một dev cài sẵn** Claude Code và mở codebase trên máy bạn. Danh sách cần cài nằm ở `docs/sdlc/README.md`.
2. **Để tài liệu của khách trong một thư mục riêng,** ngoài codebase, vì codebase dùng chung cho nhiều khách.
3. **Gõ `/sdlc`** rồi viết như nói chuyện: "Tôi muốn làm Digital Worker xử lý thư xin nghỉ phép. Ghi âm và quy chế ở thư mục này."
4. **Agent hỏi, bạn trả lời.** Không biết thì nói chưa biết, nó sẽ ghi thành câu hỏi để bạn mang đi hỏi khách.
5. **Hôm sau quay lại, gõ `/sdlc`** lần nữa. Nó cho biết đang ở bước nào và đang chờ ai.

## 5. Bạn ở vai nào, làm gì

Một người có thể giữ hết các vai này. Nếu bạn không làm kỹ thuật, hãy chỉ định người phụ trách kỹ thuật ngay từ đầu.

### Kinh doanh, BA, người làm việc với khách

- **Trước hợp đồng:** khảo sát quy trình và phần mềm của khách để ra thời gian, giá và model.
- **Việc của bạn:** lấy thông tin thật, đọc và kiểm từng yêu cầu, dẫn buổi nghiệm thu.
- **Agent làm giúp:** đọc tài liệu, vẽ quy trình, soạn câu hỏi, viết SRS và kịch bản nghiệm thu.
- **Chỉ bạn quyết được:** khách thật sự muốn gì, việc nào máy được tự làm, thế nào là đạt.
- **Đọc tiếp:** phần 6 và phần 8.

### Quản lý dự án

- **Mỗi đầu tuần:** gõ `/sdlc`, xem việc nào đang chờ ai và chờ từ bao giờ. Gọi người đó.
- **Khách xin thêm việc:** ghi thành yêu cầu mới, báo giá riêng, không chen vào phần đang làm.
- **Dấu hiệu sắp trễ:** câu hỏi cho khách chưa ai trả lời, việc mở quyền chưa ai nhận, cùng một yêu cầu bị trả lại hai lần.
- **Chỉ bạn quyết được:** làm phần nào trước, phần nào để sau, khi nào dừng để hỏi khách.

### Dev và tech lead

- **Việc của bạn:** duyệt cách làm, gỡ chỗ agent bị kẹt, đọc code ở phần rủi ro cao.
- **Agent làm giúp:** so các phương án, chia ticket, viết test trước rồi viết code, review chéo.
- **Chỉ bạn quyết được:** có rời khỏi cách làm mặc định của codebase không, có gộp code không.
- **Nhớ:** Digital Worker mới là một phần riêng gắn vào codebase, không sửa lõi. Muốn đổi cách chạy thì sửa spec trước, code sau.

### Tester

- **Việc của bạn:** đọc test case xem có giống đời thật không, tự bấm thử màn hình khó nhất.
- **Agent làm giúp:** viết test case từ yêu cầu khi chưa có code, chạy test tự động, đối chiếu từng yêu cầu.
- **Chỉ bạn quyết được:** lỗi nào phải sửa trước khi giao, lỗi nào để lại được.

### DevOps

- **Việc của bạn:** giữ máy chủ và mật khẩu, bấm lệnh triển khai, nhận cảnh báo khi có sự cố.
- **Agent làm giúp:** liệt kê thứ sẽ thay đổi, chuẩn bị lệnh và đường lui, xem lại hệ thống sau khi chạy, viết hướng dẫn vận hành.
- **Đường đi của code:** mỗi việc một nhánh, máy kiểm tự động, gộp vào bản chung, lên máy thử, khách ký, rồi đúng bản đã ký lên máy chạy thật.
- **Chỉ bạn quyết được:** lúc nào lên bản mới, lúc nào quay về bản cũ.

### Bảo mật

- **Việc của bạn:** quyết lỗi nào chặn việc phát hành, duyệt việc mở kết nối và cấp quyền, ký tên vào rủi ro được chấp nhận.
- **Agent làm giúp:** soát từng tính năng theo ba danh sách OWASP Top 10 (web, ứng dụng AI, và agent), quét thư viện lỗi và mật khẩu lộ, chỉ ra kẻ xấu khai thác thế nào.
- **Có sẵn trong codebase:** dữ liệu mỗi công ty tách nhau ngay trong cơ sở dữ liệu, máy chủ kiểm tra quyền, việc quan trọng phải có người duyệt, việc AI làm đều có nhật ký.
- **Hai rủi ro mới:** câu lệnh giấu trong thư hoặc file để lừa Digital Worker, và chính agent viết code, vì nó đọc file lạ và chạy được lệnh.

Dev, tester, DevOps và bảo mật mở tiếp `docs/sdlc/README.md` trong codebase: mỗi vai có sẵn file cần đọc và lệnh cần gõ.

## 6. Khảo sát và viết yêu cầu

### Trước khi ký hợp đồng

Khảo sát lúc này để trả lời ba câu: **làm mất bao lâu, giá bao nhiêu, dùng model nào.** Ký rồi mới khảo sát thì mọi điều bất ngờ đều do mình chịu.

| Phải biết trước khi ký        | Cách kiểm                                                                                                | Nếu chưa ổn                                                          |
| ----------------------------- | -------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| Quy trình đã chuẩn hóa chưa   | Lấy ba hồ sơ gần nhất của **ít nhất hai người** cùng làm, so từng bước. Mỗi người một kiểu là chưa chuẩn | Khách thống nhất trước, hoặc báo giá cho từng kiểu                   |
| Mỗi khách của họ có khác nhau | Xin hồ sơ của vài khách khác nhau nhất                                                                   | Đợt 1 chỉ làm kiểu hay gặp nhất, các kiểu còn lại ghi ngoài phạm vi  |
| Phần mềm đã sẵn sàng để nối   | **Đọc thử một bản ghi thật,** và ghi thử một bản ghi nếu phải ghi. Nghe nói "có API" thì chưa tính       | Ghi vào hợp đồng: khách mở quyền trước ngày nào                      |
| Hãng giữ phần mềm có hợp tác  | Hỏi thẳng hãng, xin trả lời bằng văn bản, hỏi luôn phí và thời gian                                      | Báo giá đường vòng thành một dòng riêng, vì đây là chỗ khó đoán nhất |
| Dữ liệu được đi tới đâu       | Hỏi IT và người chịu trách nhiệm bảo mật                                                                 | Loại ngay các model không được phép                                  |
| Model có đọc nổi không        | Chạy mười mẫu thật trên hai model                                                                        | Ghi là chưa thử, chưa báo giá phần máy                               |

Kết quả là một bản đề nghị: **ký, ký có điều kiện, bán gói khảo sát trước, hoặc không nhận.** Thời gian ghi theo khoảng (thấp, hay gặp, cao), không ghi một con số đẹp. Điều nào chưa biết thì thành điều kiện trong hợp đồng, ví dụ: tiến độ tính từ ngày khách mở quyền. Agent có sẵn mẫu cho bản này (`presale-survey`).

### Sau khi ký

**Trước buổi gặp,** xin quy trình đang dùng, biểu mẫu và ba hồ sơ thật gần nhất. Xin gặp người trực tiếp làm việc đó, không chỉ trưởng phòng. Xin phép ghi âm. Cho agent đọc trước để chỉ hỏi những gì chưa có câu trả lời.

**Trong buổi gặp,** đừng hỏi "quy trình của anh chị thế nào". Hãy mở một hồ sơ thật và đi từ đầu đến cuối.

| Hỏi                                                                   | Để biết                           |
| --------------------------------------------------------------------- | --------------------------------- |
| Hồ sơ này bắt đầu từ đâu? Mở phần mềm nào, nhìn vào ô nào?            | dữ liệu cần đọc                   |
| Dựa vào đâu để quyết như vậy? Con số đó từ đâu ra?                    | quy tắc và nguồn                  |
| Thiếu giấy tờ, đến muộn, gửi hai lần, đổi ý sau khi duyệt thì làm gì? | ngoại lệ                          |
| Người phụ trách đi vắng thì ai làm?                                   | quyền và ủy quyền                 |
| Hồ sơ dài nhất có bao nhiêu dòng?                                     | màn hình phải chịu được bao nhiêu |
| Việc nào máy tự làm được, việc nào phải có người gật?                 | mức tự động                       |
| Sau ba tháng, nhìn vào đâu để nói là đáng tiền?                       | thước đo thành công               |

**Phần lớn việc văn phòng có chung một khung:** nhận, nhận ra là của ai, đọc, hỏi phần thiếu, tra mã, kiểm quy tắc, duyệt, ghi vào phần mềm, báo lại, nhắc, và sửa khi có người đổi ý. Bước nào khách không nhắc tới thì hỏi. Agent BA có sẵn khung này cho việc bán hàng và mua hàng, và mỗi dự án xong lại bổ sung thêm.

**Sau buổi gặp,** mọi điều ghi lại thuộc một trong ba loại: **quy tắc** (có nguồn), **quyết định** (có ngày và tên người), **câu hỏi** (chưa ai trả lời). Cách kiểm nhanh: chỉ vào từng quy tắc và hỏi "ai nói, ngày nào, ở tài liệu nào". Không trả lời được thì đó là câu hỏi. Đây là chỗ hay sai nhất, vì cả người lẫn agent đều thích điền chỗ trống bằng điều nghe hợp lý.

**Agent viết yêu cầu, bạn kiểm từng dòng** theo mẫu "khi nào, thì sao, từ đâu":

| Trả lại cho agent viết lại          | Đạt                                                                                         |
| ----------------------------------- | ------------------------------------------------------------------------------------------- |
| Hệ thống xử lý đơn nhanh chóng      | Khi thư tới hộp thư, thì đơn hiện trên màn hình trong 5 phút                                |
| Kiểm tra số ngày phép hợp lệ        | Khi còn 3 ngày mà xin 4, thì nút Duyệt bị từ chối với câu "Còn 3 ngày phép, đơn xin 4 ngày" |
| Gọi API cập nhật bảng leave_balance | Khi trưởng nhóm đã duyệt, thì đơn được ghi vào sổ đúng một lần                              |

**Trước khi đưa khách ký:**

- [ ] Mỗi bước trong quy trình có yêu cầu, hoặc ghi rõ là ngoài phạm vi.
- [ ] Có cả lúc hỏng, và cả người không được làm.
- [ ] Không còn câu hỏi nào chặn việc. Chỗ nào agent tự chọn mặc định thì khách đã xem.
- [ ] Đã thống nhất thế nào là đạt. Đừng để tới ngày nghiệm thu mới bàn.

## 7. Giao diện thì giữ chung, công nghệ thì chọn theo khách

**Giao diện là thứ khách nhìn thấy đầu tiên.** Hai Digital Worker trông khác nhau thì khách mất tin ở cả hai, dù bên trong giống nhau. Vì vậy mọi Digital Worker dùng chung một bộ màu, một khung màn hình và một cách gọi tên. Màn hình khó nhất phải cho người dùng thật bấm thử trước khi viết code.

**Công nghệ thì không trói vào thứ gì.** Cách chạy tốt ở khách này chỉ là gợi ý cho khách sau. Hỏi trước: dữ liệu được phép đi tới đâu, khách có sẵn model nào, phần mềm có API không và chủ của nó có chịu mở không, ai duyệt và mất bao lâu, ngân sách bao nhiêu, ai vận hành, chính sách cấm gì.

| Cách nối với phần mềm của khách                        | Chọn khi                                      | Đổi lại                         |
| ------------------------------------------------------ | --------------------------------------------- | ------------------------------- |
| **API**                                                | có API và chủ của nó chịu mở                  | phải chờ duyệt                  |
| **Đọc cơ sở dữ liệu,** thẳng hoặc qua một cổng         | phần mềm đặt tại chỗ, không API, khách đồng ý | phụ thuộc cấu trúc bên trong    |
| **Trao đổi file hoặc thư**                             | hai bên vốn đã làm vậy                        | chậm, định dạng hay đổi         |
| **Computer use:** agent nhìn màn hình và bấm như người | không có API, hoặc khách không muốn mở        | chậm nhất, màn hình đổi là hỏng |

Computer use cần thêm năm chốt: tài khoản riêng với quyền ít nhất, giới hạn số bước, chụp màn hình từng bước, đọc lại sau khi ghi, có người duyệt trước việc không quay lại được.

**Chọn model bằng cách chạy thử.** Lấy 10 đến 30 tình huống giống thật, chạy từng model, so bốn thứ: đúng bao nhiêu, biết từ chối đúng lúc không, mất bao lâu, tốn bao nhiêu. Lấy cái rẻ nhất trong số đạt, ghi lại ngày đo.

**Ưu tiên nhanh** khi sai thì rẻ và thấy ngay, như bản nháp hay màn hình nội bộ. **Ưu tiên chắc** khi đụng tới tiền, hợp đồng, thư gửi ra ngoài, sổ chính và dữ liệu giữa các công ty.

## 8. Nghiệm thu và bàn giao

Buổi nghiệm thu tốt là buổi không có gì bất ngờ. **Chốt từ lúc ký yêu cầu:** thế nào là đạt, ai ký, thử trên dữ liệu nào, phần AI đọc đúng bao nhiêu thì chấp nhận.

**Trước đó một tuần:**

- [ ] Đã đối chiếu, mọi yêu cầu đều có trong phần mềm. Bài test nào chưa chạy thì ghi là chưa chạy.
- [ ] Đã đi thử trọn kịch bản bằng tài khoản như của khách, nhìn cả màn hình lúc trống và lúc lỗi.
- [ ] Các công tắc đang bật đúng như định bật, xem trên chính hệ thống đó.
- [ ] Đã gửi kịch bản cho khách đọc trước.

**Trong buổi nghiệm thu,** khách cầm chuột, mình ghi kết quả bằng lời của khách. Khách nói "không đúng ý tôi" thì mở yêu cầu ra xem: phần mềm khác yêu cầu là lỗi, mình sửa. Phần mềm đúng yêu cầu mà khách muốn khác là thay đổi, ghi riêng và báo giá riêng. Không sửa tại chỗ.

**Đạt thì ký trước khi rời phòng,** việc nhỏ còn lại ghi rõ ai làm và hạn nào. **Chưa đạt thì hẹn luôn ngày thử lại,** và chỉ thử lại những dòng chưa đạt.

**Bàn giao:** SRS đã ký, biên bản nghiệm thu, hướng dẫn sử dụng theo vai, hướng dẫn vận hành, tài liệu kiến trúc và bảo mật, tài khoản gửi qua kênh an toàn, danh sách việc còn lại, và gọi ai khi có sự cố. Khôi phục thử bản sao lưu một lần trước mặt IT của khách: chưa khôi phục thử thì chưa tính là có sao lưu.

## 9. Làm với đối tác và nhiều dự án

- **Hãng giữ phần mềm của khách cũng là một đối tác.** Họ không ký hợp đồng với mình, nhưng họ không hợp tác thì mình phải đi đường vòng. Hỏi họ từ trước khi ký (phần 6).
- **Đối tác nhận ticket, không nhận lời nói.** Mỗi ticket ghi làm gì, thế nào là xong, không làm gì.
- **Code của đối tác qua cùng cửa kiểm tra** như code của mình.
- **Giao diện và dữ liệu dùng chung do mình giữ.** Đối tác dùng lại, không tự làm bản riêng.
- **Mỗi khách một repo riêng tư.** Khách muốn bao nhiêu Digital Worker thì đều nằm trong đó. Khách khác thì chép lại codebase từ đầu.
- **Bài học của dự án này phải tới được dự án sau.** Xong mỗi dự án, bài học được đưa vào sổ tay của agent, không để trong đầu ai.

## 10. Bài học từ dự án thật

Mỗi dòng là một chuyện đã xảy ra. Tên khách được bỏ đi. Cách làm mới đã nằm trong sổ tay của agent.

### Với khách và nghiệp vụ

| Bài học                                                 | Chuyện đã gặp                                                                                  | Từ nay làm thế nào                                                                        |
| ------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------- |
| **Khảo sát kỹ trước khi ký**                            | Hãng giữ phần mềm chính của khách không hợp tác, nên phải đi đường vòng rất khó và tốn công    | Hỏi hãng và nối thử một bản ghi thật trước khi báo giá. Đường vòng là một dòng giá riêng  |
| **Xem dữ liệu thật trước khi hỏi khách**                | Có hai câu định hỏi khách, mỗi câu chỉ cần một lần tra dữ liệu là ra                           | Đọc tài liệu và dữ liệu trước. Chỉ hỏi điều cả hai không trả lời được, kèm con số đã thấy |
| **Màn hình trống không có nghĩa là không có bước đó**   | Thấy màn hình chưa có dữ liệu nên đã rút một phần thiết kế, trong khi đó là bước duyệt có thật | Ghi "ngày đó chưa có dữ liệu" và giữ bước lại                                             |
| **Gửi yêu cầu thì nói cần gì, đừng dạy khách cách làm** | Bản gửi IT của khách kèm cả hướng dẫn, vừa dài vừa như lên lớp                                 | Mỗi thứ cần một dòng. Làm thế nào là việc của họ                                          |
| **Chốt sớm việc nào máy tự làm, và để thành công tắc**  | Việc gửi thư đổi từ tự gửi sang chờ người duyệt chỉ sau 12 ngày                                | Hỏi người trực tiếp làm, ghi ngày và tên. Đổi ý thì gạt công tắc, không viết lại          |
| **Viết yêu cầu trước, bằng lời nghiệp vụ**              | Có lúc làm xong mới viết yêu cầu, nên yêu cầu chỉ tả lại phần mềm và không còn gì để đối chiếu | Câu chữ được duyệt rồi mới bắt tay làm                                                    |

### Với người dùng

| Bài học                                             | Chuyện đã gặp                                                             | Từ nay làm thế nào                                                                            |
| --------------------------------------------------- | ------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| **Đừng bắt người dùng xác nhận từng dòng**          | Đơn hàng 100 dòng thì không ai ngồi bấm đồng ý 100 lần                    | Một lần bấm cho cả đơn. Chỉ hỏi chỗ mâu thuẫn, hoặc chỗ người phải chọn                       |
| **Màn hình ít chữ**                                 | Màn hình nhiều lời giải thích và mã nội bộ, phải sửa đi sửa lại nhiều lần | Chỉ hiện thứ cần để làm việc. Chi tiết bấm mới mở. Đang chờ thì nói rõ chờ ai, ở màn hình nào |
| **Xong nghĩa là người dùng làm được trên màn hình** | Nhiều phần đã viết xong và qua kiểm tra, nhưng không ai mở ra dùng được   | Đăng nhập đúng vai đó, dùng dữ liệu thật, đi hết việc rồi mới báo xong                        |

### Khi làm và kiểm tra

| Bài học                                             | Chuyện đã gặp                                                                                     | Từ nay làm thế nào                                                                   |
| --------------------------------------------------- | ------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| **Sửa lỗi theo nhóm**                               | Vá từng lỗi thì lời dặn cho AI dài mãi, dặn thêm câu này lại lệch câu kia                         | Gom lỗi theo nguyên nhân, sửa một chỗ, thêm một bài kiểm tra cho cả nhóm             |
| **Thử như người thật**                              | Thử theo đường thẳng thì đạt hết mà vẫn sót lỗi. Người thật viết vòng vo, đổi ý, lẫn nhiều chuyện | Luôn có tình huống nói lòng vòng, sửa lời giữa chừng, nhắc nhầm việc khác            |
| **Báo đạt chưa chắc đã đúng**                       | Sáu ô dữ liệu không hề được lưu mà bài kiểm tra vẫn báo đạt, vì nó thử trên kho giả               | Lưu rồi đọc lại từ kho thật. Cố ý làm hỏng một lần xem bài kiểm tra có báo lỗi không |
| **Xem hết phần chạy ngầm trong phần mềm của khách** | Kết luận sai vì chỉ đọc chương trình chính, sót một đoạn tự chạy mỗi khi có dữ liệu mới           | Liệt kê mọi thứ tự chạy trước khi tin là đã hiểu                                     |

### Khi vận hành và khi nhiều agent cùng làm

| Bài học                                                | Chuyện đã gặp                                                                                      | Từ nay làm thế nào                                                              |
| ------------------------------------------------------ | -------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------- |
| **Cài đặt mới có thể không tới khách đã có bản riêng** | Vài chức năng mới bị tắt tới 9 ngày ở nơi có bản cài đặt riêng, trong khi báo cáo ghi là đang chạy | Sau mỗi lần lên bản mới, xem công tắc trên chính hệ thống đó                    |
| **Nhiều agent chạy song song phải tách phần việc**     | Hai agent làm chung một chỗ, một lần lưu cuốn theo 20 file của bên kia                             | Mỗi agent một bản làm việc riêng, chỉ lưu file của mình, ghép từng phần một     |
| **Người soát phải có điểm dừng**                       | Trong buổi tập dượt, agent soát trả lại yêu cầu ba lần, lần nào cũng tìm ra điều mới               | Chỉ lỗi làm sai việc hoặc gây hại mới chặn lại. Sau hai lần thì đưa người quyết |

## 11. Điều cần nói thẳng

- **Bộ này mới qua tập dượt,** chưa đi trọn một dự án mới với khách thật. Bài học thì lấy từ dự án thật.
- **Chưa có số đo nhanh hơn bao nhiêu.** Dự án đầu cần ghi số ngày mỗi bước, số lỗi agent bắt đúng, số lỗi lọt tới khách.
- **Máy chỉ thấy chỗ sót, không thấy chỗ sai ý.** Yêu cầu viết sai ý khách thì chỉ có người đọc mới nhận ra.
- **Việc nhỏ không cần đủ mười bước.** Sửa lỗi mà không đổi cách làm thì chỉ cần một ticket và một bài kiểm tra.
