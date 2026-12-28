# Bộ tài liệu cho agent

Agent làm tốt hay dở phụ thuộc nhiều vào thứ nó được đọc. Tài liệu này giải thích, bằng lời thường, đội agent đang đọc gì và cần sửa ở đâu khi nó làm sai. Bản gốc agent đọc nằm trong repo và viết bằng tiếng Anh.

## Năm loại tài liệu

| Loại        | Giống như                        | Khi nào agent đọc                           | Nằm ở                  |
| ----------- | -------------------------------- | ------------------------------------------- | ---------------------- |
| Hiến pháp   | Nội quy công ty                  | Mọi phiên làm việc                          | `CLAUDE.md`            |
| Rule        | Quy định của phòng               | Mọi phiên, hoặc khi đụng vào phần liên quan | `.claude/rules/`       |
| Skill       | Sổ tay nghề của một vai          | Khi làm đúng việc đó                        | `.claude/skills/`      |
| Agent       | Một đồng nghiệp được mời vào soi | Khi được gọi                                | `.claude/agents/`      |
| Hồ sơ dự án | Hồ sơ của một khách              | Khi làm dự án đó                            | `docs/products/<tên>/` |

Ngoài ra có **từ điển thuật ngữ** (`CONTEXT.md`) để mọi agent gọi một thứ bằng một tên, và **ADR**, là sổ ghi các quyết định kỹ thuật kèm lý do.

## Mỗi vai có một skill hoặc một agent

| Vai                     | Tên                                                                  | Làm ra hay soi                       |
| ----------------------- | -------------------------------------------------------------------- | ------------------------------------ |
| Người điều phối         | `/sdlc`                                                              | cho biết đang ở đâu, gọi vai kế tiếp |
| BA                      | `ba-discovery`, `ba-spec`                                            | làm                                  |
| PO                      | `po-reviewer`                                                        | soi                                  |
| UX/UI                   | `ux-brief`, `product-design-engineering`                             | làm                                  |
| SA                      | `sa-plan`                                                            | làm                                  |
| Tech lead               | `plan-tickets` để làm, `tech-lead` để soi                            | cả hai, là hai agent khác nhau       |
| Dev                     | `dev-ticket`                                                         | làm                                  |
| Tester                  | `qa-test-design`, `quality-engineering` để làm, `qa-reviewer` để soi | cả hai                               |
| Đối chiếu code với spec | `spec-verifier`                                                      | soi                                  |
| Bảo mật                 | `security-owasp`, `security-reviewer`                                | soi                                  |
| Triển khai              | `uat-handover`                                                       | làm                                  |
| Rút bài học             | `sdlc-retro`                                                         | làm                                  |

## Dùng công cụ có sẵn nào

| Bộ công cụ            | Mạnh ở                                                                                 | Dùng thế nào                 |
| --------------------- | -------------------------------------------------------------------------------------- | ---------------------------- |
| Skill của Matt Pocock | Phỏng vấn, từ điển thuật ngữ, làm bản nháp, viết test trước, review code. Nhỏ, dễ ghép | **Cài và dùng làm nền**      |
| Spec Kit (GitHub)     | Trình tự spec, phương án, việc nhỏ, rồi đối chiếu lại                                  | Học cách làm, không cài      |
| BMAD                  | Chia vai rõ như một đội thật                                                           | Học cách chia vai, không cài |

Không cài cả ba vì mỗi bộ có chỗ lưu spec và ticket riêng. Có ba nơi ghi cùng một điều thì sớm muộn chúng nói khác nhau, và agent không biết tin nơi nào.

## Viết cho agent khác viết cho người

- **Ngắn.** Đọc càng nhiều thì càng loãng. Phần ít dùng để riêng, cần mới mở.
- **Nói rõ thế nào là xong.** "Kiểm tra kỹ" không giúp gì. "Mỗi yêu cầu có ít nhất một test case" thì có.
- **Nói điều nên làm,** hạn chế liệt kê điều cấm.
- **Kèm lý do.** Biết vì sao thì gặp tình huống mới nó vẫn xử lý đúng.
- **Dẫn tới chỗ có sẵn,** không chép lại. Bản chép sẽ cũ đi mà không ai hay.

## Khi agent làm sai thì sửa ở đâu

Sửa trong chat chỉ đúng được một lần. Muốn lần sau không lặp lại, đưa vào chỗ chắc nhất có thể, theo thứ tự:

1. **Một bài kiểm tra tự báo lỗi.** Chắc nhất, vì không cần ai nhớ.
2. **Một ô trong mẫu tài liệu,** để không ai quên điền.
3. **Một bước trong skill** của vai đó.
4. **Một rule** cho mọi phiên.

Và mỗi dự án nên bỏ bớt một luật không còn cần. Luật chỉ tăng không giảm thì cuối cùng không ai đọc, kể cả agent.

## An toàn khi cho agent làm việc

- **Agent làm phần mềm cũng là một rủi ro.** Nó đọc file lạ và chạy được lệnh. Không để mật khẩu hay dữ liệu thật của khách trong tầm với của nó.
- **Đẩy code, triển khai và ba lần duyệt là việc của người.**
- **Công cụ thêm vào phải ghim phiên bản** và được đọc qua trước khi dùng.
- **Repo dùng chung không chứa thông tin khách.** Có script chặn trước mỗi lần commit.

## Bộ tài liệu của một dự án

| File                 | Nội dung                              |
| -------------------- | ------------------------------------- |
| `discovery.md`       | khảo sát: quy trình, quy tắc, câu hỏi |
| `srs.md` và `specs/` | yêu cầu                               |
| `ux.md`              | màn hình                              |
| `plan.md`            | phương án kỹ thuật                    |
| `test-cases.md`      | test case                             |
| `uat.md`             | nghiệm thu                            |
| `reviews/`           | biên bản các agent soi                |
| `lessons.md`         | bài học                               |

Trong repo có một bộ mẫu để trống và một ví dụ đã điền, về đơn xin nghỉ phép.
