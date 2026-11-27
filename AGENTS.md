# Trát: hướng dẫn cho agent

Trát (repo `trat-ai`) đọc văn bản hành chính tiếng Việt bằng AI, chạy trên CPU và không cần mạng. Chữ *trát* (劄) là
từ Hán Việt, thời xưa dùng để chỉ văn bản hành chính.

Repo không chứa thông tin riêng: không tên công ty, sản phẩm, người, máy chủ hay URL nội bộ trong tệp được commit, issue,
commit message và log. Agent nào cần những thông tin đó thì giữ trong bộ nhớ riêng của nó, ngoài repo.

## Tìm gì ở đâu

- Hiện có gì: [ARCHITECTURE.md](ARCHITECTURE.md). Chỉ ghi sự thật, sửa cùng lúc với thay đổi làm nó đúng.
- Mục tiêu, các tác vụ cần phục vụ, câu hỏi còn mở: [docs/vision.md](docs/vision.md). Là ý định, chưa phải sự thật.
- Quy ước kỹ thuật: [docs/conventions.md](docs/conventions.md).
- Đã đo, đã tìm hiểu gì, kèm nguồn: [docs/research/](docs/research/README.md).
- Vì sao chọn cách này: [docs/decisions/](docs/decisions/README.md).
- Việc cần làm và tiến độ: issue trên GitLab. Không có tệp roadmap.

## Nói chuyện với chủ repo

- Trả lời bằng tiếng Việt có dấu, ngắn, chữ thường ngày, câu đầu là câu trả lời. Thuật ngữ giữ tiếng Anh.
- Đưa một đề xuất kèm lý do, không liệt kê mọi phương án. Mỗi lần hỏi một câu, và câu hỏi tự đứng được: hỏi về cái gì,
  hiện thế nào, vì sao hỏi, chọn mỗi phương án thì ra sao.
- Không gọi trống mã nội bộ: nói nó là gì ("issue #3, tác vụ tìm vị trí ký").
- Tách điều đọc được trong code hay đo được với điều suy ra; điều suy ra thì nói rõ là suy ra.

## Làm luôn hay hỏi trước

- **Hỏi trước** khi: viết code cho thiết kế chưa được duyệt; làm việc ra bên ngoài, dùng chung hay khó hoàn tác (commit,
  push, mở hay merge merge request, xoá dữ liệu hay model, tốn tiền thuê GPU); chọn giữa các thiết kế; nới phạm vi của
  một issue.
- **Làm luôn**: việc chủ repo đã duyệt trong cuộc trò chuyện và các việc kéo theo hiển nhiên (test, sửa CI, cập nhật tài
  liệu); đọc, tìm, chạy lab trên dữ liệu ở máy.
- Không ghi đè tệp trong `out/`, `datasets/`, `experiments/`, `app_data/` để thử: ghi ra thư mục tạm. Label trong đó có
  thể có chỗ người đã sửa tay mà không còn bản nào khác.

## Luật làm việc

- Tìm hiểu trước khi thiết kế: đọc dự án mã nguồn mở đã trưởng thành và bài báo từ nguồn gốc, so sánh, đề xuất một cách,
  rồi chờ duyệt.
- Mọi con số trong tài liệu hay issue đến từ một lần chạy lặp lại được: ghi lệnh, dữ liệu, model. Kết quả trên dữ liệu
  tự sinh hay giả lập thì nói rõ.
- Tập test chia theo văn bản, không chia theo dòng, và không bao giờ dùng để train. Chỉ so hai model trên cùng một tập
  test.
- Mọi thứ phải chạy được khi không có mạng, sau khi đã tải model. `python tools/offline_check.py <ảnh trang>` phải báo
  0 lần gọi ra mạng.
- Mỗi thay đổi code có một issue ghi thiết kế và kế hoạch. Nhánh `<issue>-<slug>`, commit `type(scope): tóm tắt
  (#<issue>)`, một merge request cho một issue, merge bằng merge commit khi CI xanh và chủ repo đã duyệt. Thay đổi chỉ
  ở tài liệu thì commit thẳng lên `main` với tiêu đề `docs: tóm tắt`, sau khi chủ repo đã đọc.
- Commit chỉ mang tên chủ repo: không dòng co-author hay "generated with".
- Không ghi bí mật vào Git, tài liệu, issue hay log. Cấu hình ở máy nằm trong `.env` (chép từ `.env.example`), cấu hình
  CI nằm trong CI/CD variables.
- Tài liệu và chú thích viết tiếng Việt có dấu. Tên tệp, tên biến, tên hàm, thuật ngữ, định nghĩa trong code giữ tiếng
  Anh. Một sự việc chỉ ghi ở một chỗ, chỗ khác thì dẫn link.
