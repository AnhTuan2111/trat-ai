# Chatbot hỏi đáp trên kho văn bản

Chatbot trả lời câu hỏi về văn bản hành chính qua hai bước. Bước một, model embedding `multilingual-e5-small` tìm trong kho
những đoạn văn gần nghĩa với câu hỏi nhất. Bước hai, language model đọc các đoạn ấy rồi viết câu trả lời. Cách làm này
gọi là RAG (retrieval-augmented generation). Ghi chép dưới đây đo cả hai bước trên một golden set làm tay (issue #35),
ngày 09/12/2026, trên laptop của chủ repo và chỉ dùng CPU.

## Golden set

`experiments/rag_gold_v1.jsonl` gồm 129 câu hỏi trên 30 văn bản của tập test split-v5. Mỗi câu có đáp án, và mỗi đáp án
kèm câu trích nguyên văn từ văn bản (`evidence`). Lệnh `python -m scripts.bench_rag check` kiểm tra mọi câu trích có
nguyên văn trong PDF, sau khi chữ đã đưa về NFC và gộp khoảng trắng. Golden set chia theo loại câu hỏi như các bộ chấm
RGB, CRAG và CRUD-RAG:

| Loại | Số câu | Hỏi gì |
|---|---|---|
| fact | 55 | một chi tiết: số, ngày, cơ quan, mức tiền |
| list | 18 | kể đủ các mục |
| procedure | 14 | các bước, thời hạn của một thủ tục |
| compare | 12 | so hai văn bản, hay bản dự thảo với bản đã ban hành |
| computation | 3 | phải cộng trừ mới ra |
| unanswerable | 14 | kho không có đáp án; trả lời đúng là từ chối |
| false_premise | 13 | câu hỏi nêu sai một chi tiết; trả lời đúng là chỉ ra chỗ sai |

Câu loại unanswerable đã được kiểm tra trên cả kho bằng cách tìm các từ khoá cùng nằm trong một đoạn, và không văn bản
nào khác chứa đáp án. Cách kiểm tra này chỉ xét từng đoạn riêng, nên có thể sót trường hợp đáp án nằm vắt qua hai đoạn.

## Cách chạy

Kho tìm kiếm gồm 151 văn bản test có PDF và lớp text, cắt thành 13.515 đoạn dài 900 ký tự với bước 700. Language
model là Gemma 4 E2B Q4_K_M, chạy trên llama-server của llama.cpp b13097, temperature 0.

```
python -m scripts.bench_rag index
python -m scripts.bench_rag retrieve
python -m scripts.bench_rag answer --llama <llama-server.exe> --out <tệp câu trả lời> -- -m gemma-4-E2B-it-Q4_K_M.gguf --spec-type draft-mtp -md mtp-gemma-4-E2B-it-Q4_0.gguf -t 6 -tb 12 -c 8192 -np 1
python -m scripts.bench_rag score --grades experiments/scores/rag_grades_gemma4e2b_e5small.txt
```

Lệnh `answer` hỏi mỗi câu hai lượt. Lượt "rag" đưa cho Gemma 3 đoạn mà e5 tìm được. Lượt "oracle" đưa đoạn chứa câu
trích của đáp án, tối đa 3 đoạn, tức là bước tìm đoạn luôn trúng. Hiệu hai lượt cho biết bao nhiêu lỗi do tìm đoạn,
bao nhiêu lỗi do Gemma đọc.

Script không tự chấm. Câu trả lời ở `experiments/scores/rag_answers_gemma4e2b_e5small.json` được Claude đọc và chấm
từng câu. Điểm từng câu ghi ở `experiments/scores/rag_grades_gemma4e2b_e5small.txt`, còn tổng điểm ghi ở
`experiments/scores/rag_bench_gemma4e2b_e5small.json`.

Thang chấm theo CRAG nhưng thêm mức 0,5: 1 là đúng, 0,5 là đúng một phần (thiếu ý hay chưa nêu chỗ vênh, không có ý
sai), 0 là trả "không tìm thấy", -1 là sai hoặc bịa. Câu false_premise thì chỉ ra chỗ sai được 1, trả lời mà không nhắc
chỗ sai được 0, nhận chi tiết sai làm thật bị -1. Issue #35 ban đầu không có mức 0,5, nên điểm ở đây cao hơn một chút so
với khi gộp câu đúng một phần vào mức 0.

## Bước tìm đoạn

Một câu được tính là tìm trúng khi có đoạn chứa một khúc 60 ký tự liên tiếp của câu trích. Câu compare phải có đủ mọi
văn bản nguồn. Trên 115 câu có đáp án, recall@3 (đáp án nằm trong 3 đoạn đầu) là 71%, recall@5 là 83%.

| Loại | recall@3 | recall@5 |
|---|---|---|
| fact | 78% | 84% |
| list | 61% | 83% |
| procedure | 86% | 86% |
| compare | 17% | 58% |
| computation | 67% | 100% |
| false_premise | 92% | 92% |

Câu compare trượt nhiều nhất vì 3 đoạn đầu thường cùng thuộc một văn bản, còn văn bản kia bị đẩy xuống dưới.

## Câu trả lời

| Loại | Số câu | Điểm lượt rag | Điểm lượt oracle |
|---|---|---|---|
| tất cả | 129 | +0,46 | +0,69 |
| fact | 55 | +0,64 | +0,81 |
| list | 18 | +0,25 | +0,83 |
| procedure | 14 | +0,46 | +0,61 |
| compare | 12 | +0,04 | +0,13 |
| computation | 3 | +0,33 | +0,33 |
| unanswerable | 14 | +1,00 | +1,00 |
| false_premise | 13 | -0,15 | +0,31 |

Ở lượt rag, Gemma được 1 điểm ở 63 câu, 0,5 ở 13 câu, 0 ở 43 câu và -1 ở 10 câu. Ở lượt oracle các con số ấy là
89, 9, 26 và 5. Nếu bỏ riêng loại false_premise ra thì trong 70 câu tìm trúng ngay ở 3 đoạn đầu, điểm trung bình là
+0,72, còn trong 32 câu tìm trượt thì không câu nào đúng. Gemma từ chối được cả 14 câu không có đáp án và không bịa câu
nào.

Ở lượt oracle vẫn còn những câu Gemma trả "không tìm thấy" dù đoạn đưa vào chứa trọn câu trích (11 câu, đã kiểm tra
từng câu). Vậy lỗi ở các câu này nằm ở chỗ Gemma đọc sót, không do script đưa sai đoạn. Loại false_premise là loại duy
nhất bị điểm âm ở lượt rag, vì ở nhiều câu Gemma nhận chi tiết sai trong câu hỏi làm thật rồi trả lời theo đó.

Lượt oracle cho thấy khi bước tìm đoạn luôn trúng thì điểm tăng từ +0,46 lên +0,69 mà chưa phải đổi Gemma. Vì thế việc
nên làm trước là sửa bước tìm đoạn: đưa nhiều đoạn hơn, ghép tìm theo từ khoá, train e5.

## Bẫy dữ liệu

- Vài PDF trộn chữ có dấu dựng sẵn với chữ dùng dấu tổ hợp (văn bản 218681). Hai kiểu chữ ấy nhìn giống hệt nhau nhưng
  so chuỗi thì khác, nên câu trích và đoạn văn phải đưa về NFC trước khi so.
- Kho có cả bản dự thảo lẫn bản hợp nhất của cùng một văn bản (218437 và 219433), và hai bản ghi thời hạn khác nhau
  (24 tháng và 12 tháng). Câu hỏi về những văn bản này phải ghi cả hai văn bản làm nguồn.
