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

## Ghép thêm tìm theo từ khoá

10/12/2026, issue #36. Lệnh `retrieve --bm25` chấm thêm mỗi đoạn bằng BM25, tức là đếm chữ của câu hỏi xuất hiện trong
đoạn và cho chữ hiếm nặng hơn chữ phổ biến. Chữ đếm gồm từng âm tiết, từng cặp âm tiết liền nhau và nguyên cả số hiệu
văn bản như "52/2026/QĐ-TTg". Hai bảng xếp hạng của e5 và BM25 được ghép bằng reciprocal rank fusion: mỗi đoạn được
cộng 1/(60 + hạng) ở từng bảng.

| Cách tìm | recall@3 | recall@5 |
|---|---|---|
| e5-small | 71% | 83% |
| e5-small ghép BM25 | 83% | 92% |
| chỉ BM25 | 83% | 90% |
| e5-small, mỗi văn bản tối đa 2 đoạn (`--per-doc 2`) | 68% | 71% |
| `related-e5-small-v5` | 56% | 66% |
| `related-e5-small-v5` ghép BM25 | 76% | 86% |

Bản `related-e5-small-v5` được train để so trích yếu của hai văn bản, và trên golden set nó tìm đoạn kém bản gốc.

Gemma trả lời lại với đoạn tìm bằng e5-small ghép BM25, cột oracle giữ như lượt đầu:

| Số đoạn đưa cho Gemma | Điểm trung bình | 1 điểm | 0,5 điểm | 0 điểm | -1 điểm |
|---|---|---|---|---|---|
| 3 đoạn, chỉ e5-small (lượt đầu) | +0,46 | 63 | 13 | 43 | 10 |
| 3 đoạn | +0,56 | 74 | 11 | 37 | 7 |
| 5 đoạn | +0,54 | 74 | 14 | 29 | 12 |

Đưa 5 đoạn thì Gemma ít trả "không tìm thấy" hơn nhưng lấy nhầm chi tiết của đoạn khác nhiều hơn, và có một câu không
có đáp án mà Gemma không từ chối. Vì thế cấu hình được giữ là e5-small ghép BM25, đưa 3 đoạn. Lệnh chạy:

```
python -m scripts.bench_rag retrieve --bm25 --tag _bm25
python -m scripts.bench_rag answer --tag _bm25 --k 3 --modes rag --llama <llama-server.exe> --out <tệp câu trả lời> -- <option như trên>
```

Điểm từng câu nằm ở `experiments/scores/rag_grades_gemma4e2b_e5small_bm25_k3.txt` và `..._bm25_k5.txt`. Câu trả lời nào
giống hệt lượt trước thì dùng lại điểm cũ; câu khác thì Claude đọc và chấm lại.

Câu hỏi của golden set được viết khi đang nhìn văn bản, nên dùng lại nhiều chữ của văn bản. Phần tăng nhờ BM25 vì thế
có thể cao hơn khi người dùng thật đặt câu hỏi bằng chữ của mình.

## Train e5 trên câu hỏi sinh tự động

11/12/2026, issue #36. e5-small chưa từng thấy câu hỏi về văn bản hành chính, nên bước này dạy nó bằng cặp câu hỏi và
đoạn văn. Đoạn văn lấy từ văn bản ngoài tập test và val của split-v5, đã bỏ những văn bản trùng nội dung với văn bản
test (`scripts/rag_pairs.py passages`), được 4.035 đoạn. Gemma 4 31B (GGUF Q4_0, llama-server trên 2 GPU T4 của Kaggle,
`scripts/kaggle_rag_gen.py`) đọc từng đoạn và viết một câu hỏi mà đoạn đó trả lời được.

Trước khi train, `scripts/train_rag_embed.py` bỏ những cặp mà e5 gốc không xếp đoạn nguồn vào 20 đoạn đầu, vì câu hỏi
như thế thường sai hoặc quá chung. Còn lại 3.494 cặp để train và 202 cặp để val. Mỗi câu hỏi kèm một đoạn khó, tức đoạn
của văn bản khác mà e5 gốc xếp hạng 5 tới 30. Lượt train chạy trên một GPU T4 của Kaggle (`scripts/kaggle_rag_train.py`):
2 epoch, 220 bước, batch 32, learning rate 2e-5. Trên tập val, recall@1 tăng từ 60% lên 67%, recall@5 từ 87% lên 91%
(`experiments/scores/rag_train_e5kaggle_report.json`).

Trên golden set, 115 câu có đáp án:

| Cách tìm | recall@3 | recall@5 |
|---|---|---|
| e5-small | 71% | 83% |
| e5 sau train | 79% | 87% |
| e5-small ghép BM25 | 83% | 92% |
| e5 sau train ghép BM25 | 84% | 93% |

Ghép BM25 thì e5 sau train chỉ hơn bản gốc một câu. Lượt Gemma trả lời với 3 đoạn tìm được cũng không khá hơn, điểm
trung bình +0,56 ở cả hai lượt; bản mới có 75 câu 1 điểm, 10 câu 0,5, 36 câu 0 và 8 câu -1. Có 79 câu Gemma trả lời giống hệt
lượt trước nên giữ điểm cũ; 50 câu còn lại Claude chấm tay, 9 câu đổi điểm, 5 câu lên và 4 câu xuống. Ở 5 trong 9 câu
đó, 3 đoạn đưa cho Gemma vẫn là 3 đoạn cũ, chỉ đổi thứ tự. Gemma trả lời khác đi chỉ vì đoạn nào đứng trước, nên chỗ
cần sửa tiếp nằm ở bước Gemma đọc. Chatbot giữ e5-small gốc.

Điểm từng câu ở `experiments/scores/rag_grades_gemma4e2b_e5kaggle_bm25_k3.txt`, đoạn tìm được ở
`experiments/scores/rag_retrieve_e5kaggle*.json`.

## Sửa bước Gemma đọc

Lượt oracle ở trên còn 40 câu Gemma trả sai hay thiếu dù đoạn có đáp án, nên lượt này sửa cách đưa đoạn cho Gemma (issue
#43). Đọc từng câu sai thì thấy ba nguyên nhân chính. Đoạn cắt giữa văn bản không còn số, ngày, tên văn bản, nên câu hỏi
gọi văn bản bằng số hay ngày thì Gemma không nối được. Prompt cũ đẩy Gemma về "không tìm thấy" cả khi câu trả lời nằm
nguyên văn trong đoạn. Câu so sánh hai văn bản thì Gemma chỉ đọc một bên.

`scripts/bench_rag.py` có thêm hai option. Option `--header` ghi một dòng loại, số, ngày, cơ quan, người ký, trích yếu
ở đầu mỗi đoạn, lấy từ đáp án của cổng. Option `--prompt v2` bắt Gemma trích câu trong đoạn trước rồi mới trả lời, chỉ
từ chối khi không đoạn nào nói tới, và đặt câu hỏi cả trước lẫn sau các đoạn. Prompt v2 viết sau khi đọc lỗi trên chính
golden set, nên điểm của nó có thể lạc quan.

Gemma 4 E2B Q4_K_M, e5-small ghép BM25, 3 đoạn, chấm tay đủ 129 câu:

| Cấu hình | Lượt rag | Lượt oracle |
|---|---|---|
| prompt v1, như mục trên | +0,562 | +0,686 |
| prompt v1, có dòng đầu văn bản | +0,605 | +0,721 |
| prompt v2, có dòng đầu văn bản | +0,624 | +0,783 |
| như trên, tìm đoạn cũng có dòng đầu văn bản, 1.024 token | +0,667 | chưa chạy |

Gắn dòng đầu văn bản vào đoạn trước khi tính vector e5 và trước khi chấm BM25 đưa recall@3 trên 115 câu có đáp án từ
95 lên 104, recall@5 từ 106 lên 110. Lượt tìm đoạn này chạy bằng script tạm trên Kaggle, chưa có option trong
`bench_rag.py`. Prompt v2 viết dòng Trích trước nên 512 token hay hết trước dòng Trả lời, vì vậy dòng cuối bảng dùng
`--max-tokens 1024`.

Fine-tune Gemma 4 E2B theo RAFT (LoRA, Unsloth, `scripts/rag_sft.py` dựng mẫu, `scripts/kaggle_rag_gemma.py` train trên
Kaggle) chưa lần nào hơn bản gốc:

| Bản | Dữ liệu | Lượt rag | Lượt oracle | So với bản gốc cùng prompt |
|---|---|---|---|---|
| RAFT v2 | 60 tờ câu hỏi Claude tự viết đáp án, prompt v1 | +0,543 | | +0,562 |
| RAFT na10 | như v2, mẫu không có đoạn nguồn giảm còn 10% | +0,570 | | +0,562 |
| RAFT v3 | mẫu theo prompt v2 và dòng đầu văn bản | +0,601 | +0,663 | +0,667, +0,783 |

RAFT v3 thua vì từ chối nhiều hơn: 31 câu lượt rag trả "không tìm thấy". Suy ra từ dữ liệu train: 10% mẫu không có
đoạn nguồn cộng 188 đáp án mẫu kiểu "đoạn bị cắt nên không thấy" đã dạy model từ chối. Gemma 4 E4B gốc thử trên 22 câu
đầu cũng từ chối nhiều và chậm gấp mấy lần E2B, nên dừng ở đó.

Cấu hình nên dùng: E2B gốc, prompt v2, dòng đầu văn bản ở cả bước tìm đoạn lẫn bước đọc. Câu trả lời và điểm từng câu ở
`experiments/scores/rag_answers_gemma4e2b_*.json` và `rag_grades_gemma4e2b_*.txt`; tên tệp có `header` là dòng 2 bảng
đầu, `v2h_e5small` là dòng 3, `v2h_e5h_bm25h` là dòng 4, `raftv2`, `raftna10`, `raftv3` là các bản RAFT.

## Bẫy dữ liệu

- Vài PDF trộn chữ có dấu dựng sẵn với chữ dùng dấu tổ hợp (văn bản 218681). Hai kiểu chữ ấy nhìn giống hệt nhau nhưng
  so chuỗi thì khác, nên câu trích và đoạn văn phải đưa về NFC trước khi so.
- Kho có cả bản dự thảo lẫn bản hợp nhất của cùng một văn bản (218437 và 219433), và hai bản ghi thời hạn khác nhau
  (24 tháng và 12 tháng). Câu hỏi về những văn bản này phải ghi cả hai văn bản làm nguồn.
