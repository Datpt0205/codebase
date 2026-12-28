# Người điều phối bắt đầu ở đây

Cách làm, cách làm việc với khách và bài học: [huong-dan.md](huong-dan.md). Trang này chỉ nói cách điều khiển đội agent trong repo.

## Cần có, cài một lần

- Git (Windows: kèm Git Bash), GNU make, Docker có Compose, [uv](https://docs.astral.sh/uv/), Node 22 và pnpm, Claude Code.
- Bộ skill của Matt Pocock, cài riêng cho từng bản tải về của repo: `claude plugin install mattpocock-skills@claude-plugins-official --scope project`. Gõ `claude plugin list` phải thấy "enabled".
- Phần mềm chạy trên máy mình: làm theo "Getting started" trong [README](../../README.md), tới bước đăng nhập được bằng người dùng mẫu.

Chỉ khảo sát và viết yêu cầu thì cần Git, make, uv và Claude Code, chưa cần Docker.

## Bắt đầu

Mở Claude Code trong repo, gõ `/sdlc`. Hoặc:

```bash
make sdlc-new NAME=don-nghi-phep   # tạo bộ tài liệu trống
make sdlc-status                   # đang ở đâu, bước kế là gì
make sdlc-check                    # chỗ nào đứt dấu vết
```

Bản đã điền sẵn để xem: [example](example/). Luật cho agent, và ai làm ai soi ở từng bước: [.claude/rules/sdlc.md](../../.claude/rules/sdlc.md).

## Khách mới

Mỗi khách một repo riêng tư. Khách đó muốn bao nhiêu Digital Worker thì đều nằm trong repo ấy, mỗi con một lần `make sdlc-new`. Khách khác thì làm lại từ đầu các bước này. Đừng bấm Fork trên GitHub: bản fork của một repo công khai cũng công khai.

```bash
git clone https://github.com/Datpt0205/codebase dw-ten-khach && cd dw-ten-khach
git remote rename origin codebase
git remote set-url --push codebase no-push          # tài liệu khách không thể lỡ tay đẩy lên repo công khai
gh repo create TEN-TO-CHUC/dw-ten-khach --private --source . --remote origin --push
```

Lấy bản mới của bộ khung: `git fetch codebase && git merge codebase/main`. Bài học dùng chung thì viết lại không có tên khách, rồi mở pull request ở repo codebase.

## Bạn ở vai nào thì mở gì trước

| Vai            | Mở đầu tiên                                                                                                         | Lệnh hoặc skill hay dùng                                            |
| -------------- | ------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------- |
| Kinh doanh, BA | [huong-dan.md](huong-dan.md) phần 6, [bản khảo sát mẫu](example/products/leave-requests/discovery.md)               | `presale-survey`, `ba-discovery`, `ba-spec`, `make sdlc-srs NAME=…` |
| SA, tech lead  | [CLAUDE.md](../../CLAUDE.md), [phương án mẫu](example/products/leave-requests/plan.md)                              | `sa-plan`, `plan-tickets`                                           |
| Dev            | [README](../../README.md) "Getting started" và "Adding a bounded context", một ticket mẫu trong [example](example/) | `make new-context NAME=…`, `dev-ticket`, `make ci`                  |
| UX/UI          | [DESIGN.md](../../DESIGN.md), [bản giao diện mẫu](example/products/leave-requests/ux.md)                            | `ux-brief`, `product-design-engineering`                            |
| Tester         | [QUALITY.md](../../QUALITY.md), [test case mẫu](example/products/leave-requests/test-cases.md)                      | `qa-test-design`, `make qa-list`                                    |
| DevOps         | [README](../../README.md) "Environments", `infra/compose/`                                                          | `ops-release`, `scripts/deploy.sh`, `scripts/backup_postgres.sh`    |
| Bảo mật        | [CLAUDE.md](../../CLAUDE.md) "Tenancy and authorization", skill `security-owasp`                                    | `make qa-security`, agent `security-reviewer`                       |

Mỗi Digital Worker mới gồm hai phần: hồ sơ ở `docs/products/<tên>/` và code ở `packages/python/dw_<tên>/`. Tên đầu dùng gạch ngang, tên sau dùng gạch dưới: `don-nghi-phep` và `dw_don_nghi_phep`. Phần còn lại của repo là bộ khung dùng chung.

## Agent đọc gì

| Loại        | Giống như                        | Khi nào agent đọc                           | Nằm ở                  |
| ----------- | -------------------------------- | ------------------------------------------- | ---------------------- |
| Hiến pháp   | Nội quy công ty                  | Mọi phiên làm việc                          | `CLAUDE.md`            |
| Rule        | Quy định của phòng               | Mọi phiên, hoặc khi đụng vào phần liên quan | `.claude/rules/`       |
| Skill       | Sổ tay nghề của một vai          | Khi làm đúng việc đó                        | `.claude/skills/`      |
| Agent       | Một đồng nghiệp được mời vào soi | Khi được gọi                                | `.claude/agents/`      |
| Hồ sơ dự án | Hồ sơ của một khách              | Khi làm dự án đó                            | `docs/products/<tên>/` |

## Khi agent làm sai thì sửa ở đâu

Sửa trong chat chỉ đúng được một lần. Đưa vào chỗ chắc nhất có thể, theo thứ tự:

1. **Một bài kiểm tra tự báo lỗi.** Chắc nhất, vì không cần ai nhớ.
2. **Một ô trong mẫu tài liệu,** để không ai quên điền.
3. **Một bước trong skill** của vai đó. Viết ngắn, nói rõ thế nào là xong, kèm lý do.
4. **Một rule** cho mọi phiên.

Mỗi dự án nên bỏ bớt một luật không còn cần. Luật chỉ tăng thì cuối cùng không ai đọc, kể cả agent.

## An toàn

- Agent đọc file lạ và chạy được lệnh. Không để mật khẩu hay dữ liệu thật của khách trong tầm với của nó.
- Đẩy code, triển khai và ba lần duyệt là việc của người.
- Công cụ thêm vào phải ghim phiên bản và được đọc qua trước khi dùng.
- Repo dùng chung không chứa thông tin khách. Có script chặn trước mỗi lần commit.
