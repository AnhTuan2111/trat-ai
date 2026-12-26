# Kiến trúc

Những gì đang có trên `main`. Chỉ ghi sự thật.

## Thư mục

```
trat-ai/
├── trat/          thư viện dùng chung, scripts/ và server/ đều import
├── scripts/       lệnh chạy tay hay chạy nền: python -m scripts.<tên> ...
├── server/        FastAPI: trang web, provider /v1, SQLite
├── web/           React 19, Vite, Tailwind 4
├── deploy/        Dockerfile, compose, manifest Kubernetes của Trát và của máy chủ llama.cpp
├── tools/         offline_check.py
├── docs/          vision, conventions, research, decisions
└── experiments/scores/   điểm đã chấm của mọi model
```

Mọi lệnh chạy từ thư mục gốc của repo.

## Một trang văn bản đi qua những gì

1. **Ảnh trang.** `trat/pdf_text.py` render PDF thành ảnh 150 DPI bằng pypdfium2. PDF có lớp text thì đọc thẳng chữ và
   toạ độ, không cần OCR.
2. **Nắn trang (tác vụ đọc chữ cả trang).** `trat/preprocess.py` nắn ảnh chụp về một trang phẳng, nhìn thẳng. Thấy
   mép giấy thì nắn theo bốn góc tờ giấy. Không thấy mép (ảnh chụp màn hình, giấy tràn khung) thì đo phối cảnh từ
   chính dòng chữ: lấy các khung dòng của bước 3 (trang vốn phẳng thì giữ luôn khung ấy, không dò lại; trang chụp xiên thì
   chuẩn bị lại từ ảnh gửi vào và dò dòng thêm một lượt trên ảnh thu nhỏ), lấy điểm chụm của các dòng làm hướng ngang, lấy điểm chụm của lề
   đoạn văn và các cạnh dài gần dọc (mép giấy, mép màn hình, đường kẻ bảng) làm hướng dọc, rồi nắn cả ảnh một lần. Bước
   này ghi phần trăm chiều sâu, tức chữ ở đầu xa nhỏ hơn chữ ở đầu gần bao nhiêu. Sau đó trang được cân sáng và phóng
   lên khi chữ quá nhỏ. Chiều xuôi hay lộn ngược của trang do model `PP-LCNet_x1_0_textline_ori` quyết trên 20 dòng dài
   nhất; khi model phân vân, VietOCR đọc thử cả hai chiều rồi chọn chiều nó tự tin hơn. Khung dòng trả về vẫn theo toạ
   độ ảnh gửi vào.
3. **Tìm dòng chữ.** Trước khi tìm dòng, `server/engine.py` bỏ mực màu (`trat/ink.py`, lấy kênh sáng nhất trong R, G, B)
   ở phần trang từ 35% trở xuống, để dấu đỏ đè lên tên người ký không làm bước tìm dòng cắt mất chữ đầu; phần trên giữ
   ảnh gốc vì số và ngày đọc kém đi khi bỏ mực. PaddleOCR `PP-OCRv6_small_det` tìm khung từng dòng, chạy bằng ONNX
   Runtime (`engine.onnx_options`), không có tệp ONNX thì chạy bằng Paddle. Khung nghiêng hơn
   10 độ (dấu đóng chéo như "HỎA TỐC") được xoay thẳng bằng phép biến đổi phối cảnh rồi mới đọc (`PP-LCNet_x1_0_textline_ori`
   quyết dòng ấy xuôi hay ngược, phân vân thì VietOCR đọc cả hai chiều), và đứng riêng một
   hàng khi `trat/textlines.py` ghép chữ của trang. Khung nào cũng nới ra hai phía 6% bề dày dòng (`LINE_PAD`) trước khi cắt, vì khung của
   PP-OCRv6 bám sát nét chữ nên hay cắt mất dấu thanh ("hướng" còn "huớng"); `scripts/pdf_lines.py` nới cùng mức ấy.
4. **Đọc chữ trong dòng.** Model nhỏ `trat/litereader.py` đọc mọi dòng trước, mỗi dòng vài chục phần nghìn giây; dòng nào nó gán
   cho chuỗi chữ xác suất dưới ngưỡng (`sure` trong tệp weights) thì VietOCR `vgg_seq2seq` đọc lại, tối đa 8 khung cùng lúc, mỗi
   khung một nhân (`trat/threads.py`). Trên bản scan rõ khoảng ba phần tư số dòng chỉ cần model nhỏ. Bản `trat-ocr` không kèm phần
   `lite` thì VietOCR đọc cả. Model nhỏ đọc rất chắc ít nhất bốn dòng dài thì trang đang xuôi, khỏi đoán chiều trang. `trat/recognizer.py` lưu cấu hình và weights gốc vào
   `model/vietocr/base/` ngay lần đầu, từ đó không tải gì khi chạy. Bản fine-tune nằm ở `model/vietocr/`.
   Cạnh mỗi tệp `<tên>.pth` có tệp `<tên>.pth.json` ghi các dataset đã dùng để train.
5. **Luật bố cục.** `trat/layout_rules.py` lấy Quốc hiệu làm mốc để tìm dòng số ("Số: .../...") và dòng ngày ("<địa
   danh>, ngày ... tháng ... năm ..."), rồi tìm chỗ điền. `trat/reader.py` gom bước 1, 3, 4 cho phần đầu trang.
6. **Con dấu.** `server/engine.py` lọc vùng màu đỏ và chạy thêm `PP-DocLayout-M`, để bản scan không màu vẫn tìm
   được con dấu.

## Thư viện trat/

| Tệp | Làm gì |
|---|---|
| `__init__.py` | `ROOT` của repo; trỏ PaddleX vào `model/paddlex` và tắt bước hỏi máy chủ model, để chạy được khi không có mạng |
| `pdf_text.py` | mở PDF, render trang, lấy chữ và toạ độ từ lớp text; `open_pdf(forms=True)` vẽ cả ô chữ ký của văn bản ký số |
| `ink.py` | bỏ mực màu (dấu đỏ, chữ ký mực xanh) trên ảnh trang, giữ nguyên một phần phía trên nếu cần |
| `preprocess.py` | nắn ảnh trang trước khi tìm dòng: cắt trang khỏi nền, nắn nghiêng, nắn phối cảnh đo từ dòng chữ (`estimate_perspective`), cân sáng, phóng chữ nhỏ; ghi phép biến đổi để trả khung theo ảnh gốc |
| `augment.py` | làm xấu ảnh dòng khi train VietOCR (`scripts/finetune.py --augment ugly`): mờ, JPEG, nhiễu, bóng, nghiêng nhẹ |
| `layout_rules.py` | gom chữ thành hàng, tìm dòng số, dòng ngày và chỗ điền |
| `textlines.py` | ghép các dòng OCR cùng hàng thành chữ của trang theo thứ tự trên trang |
| `docmodel.py` | hai bản BamiBERT của `trat-extract`, `trat-classify`: phân loại loại văn bản và gắn nhãn token; `signing_page`, `signing_part` tìm trang ký, đoạn quanh khối ký; thư mục model có `model.onnx` thì chạy bằng ONNX Runtime (`onnx_session`) |
| `heading.py` | luật đọc cơ quan ban hành, cơ quan chủ quản và chức vụ người ký; đọc trích yếu theo vị trí khi model để trống; bỏ chữ của dấu "ĐẾN" khỏi phần đầu bản OCR; nắn chức vụ OCR đọc nhiễu về chức vụ chuẩn |
| `formmodel.py` | e5-small của `trat-form` gắn nhãn từng trường trong chữ của tờ khai hoạt động báo chí; phần luật đọc ngày, mã nước, tên tỉnh, ghép lại email OCR đọc hỏng và xếp kết quả vào khuôn client gửi |
| `provenance.py` | `snapshot()` ghi bản đang dùng của từng model `trat-*` kèm md5 weights và commit vào tệp kết quả chấm; `compare()` tìm chỗ hai lần chấm khác môi trường |
| `threads.py` | chạy nhiều việc nhỏ của torch cùng lúc, mỗi việc một hai nhân (đọc dòng, chấm cặp văn bản); số nhân lấy từ `OMP_NUM_THREADS` |
| `recognizer.py` | nạp VietOCR từ `model/vietocr/base/` hay từ tệp fine-tune |
| `litereader.py` | model đọc dòng cỡ nhỏ (CNN nhẹ, attention, CTC), đọc lượt đầu cho `trat-ocr`; trả chữ kèm xác suất của cả chuỗi chữ để biết dòng nào phải đưa VietOCR đọc lại |
| `reader.py` | đọc phần đầu trang (lớp text hay OCR), vẽ chỗ điền lên ảnh |
| `scan.py` | giả lập bản scan từ ảnh sạch; `user_variant` đổi trang thành ảnh xem trước, ảnh JPEG độ phân giải thấp hay ảnh chụp nghiêng, kèm phép đổi toạ độ khung |
| `fieldmodel.py` | e5-small chấm độ gần giữa trích yếu và từng tên lĩnh vực, giữ sẵn vector các tên đã gặp |
| `search.py` | luật của `trat-search`: đổi câu hỏi tra cứu thành loại sổ văn bản, bộ lọc, từ khoá; so khớp trên chữ đã bỏ dấu cùng độ dài với câu gốc |
| `route.py` | phần chọn của `trat-route`: ghép câu văn bản đến và câu ứng viên, lấy ba ứng viên điểm cao nhất, mục đầu chủ trì |
| `routemodel.py` | bi-encoder e5-base của `trat-route`: mã hoá văn bản đến và từng ứng viên thành vector, điểm là softmax của cosine; giữ vector ứng viên trong bộ nhớ đệm theo chữ mô tả |
| `summary.py` | phần luật của `trat-summary`: dọn chữ văn bản, rút gọn cho Gemma, câu mở dựng từ dữ liệu hệ thống gửi, tách việc cần làm và thời hạn bằng luật, ghép kết quả không quá 600 ký tự |
| `papers.py` | lấy thông tin người từ giấy tờ đính kèm không phải tờ khai cho `trat-form`: lời nhắc ngắn cho Gemma, bỏ giá trị không có trong chữ của giấy |
| `passport.py` | đọc trang hộ chiếu bằng luật cho `trat-form`: hai dòng mã máy có số kiểm tra, và giá trị in dưới các nhãn song ngữ |
| `draft.py` | phần luật của `trat-draft`: tách ý chính người soạn đưa, câu mở và dàn ý, lời gọi Gemma cho từng ý, bỏ đoạn lệch ý gốc; lối viết cả bài khi không có ý chính |
| `retention.py` | phần chọn của `trat-retention`: trộn điểm cross-encoder với điểm trùng từ IDF trên mục chuyên môn, không đạt ngưỡng thì chọn mục chung theo hình thức văn bản, tìm theo tên mục |
| `relatedmodel.py` | cross-encoder của `trat-related` chấm từng cặp (văn bản đang xem, ứng viên); `choose` lấy tối đa 5 ứng viên từ ngưỡng trở lên và loại quan hệ theo chữ đứng trước số ký hiệu |
| `fieldeval.py` | dữ liệu lĩnh vực: bỏ nhãn, chia train, calib, test theo docid, ca chấm và cách tính điểm |
| `signzone.py` | nhãn vùng ký của trat-sign-layout (sign, seal, number, date, initial, ref, seam, mark, day, month, year, place, symbol); seam là dấu giáp lai, mark là dấu mức độ khẩn, mật; năm loại cuối là từng chỗ trống trên dòng số, dòng ngày (issue #54), chỉ trang khoanh tay mang `"slots": true` mới tính loss cho chúng; sáu loại đầu có trong model trước v5 |
| `signnet.py` | model tìm vùng ký trên ảnh trang: ConvNeXt-Tiny cộng đầu DETR nhỏ, mỗi loại khung có query riêng (số query và ngưỡng từng loại ghi trong model), bỏ khung trùng cùng loại |
| `signlayout.py` | vùng ký của `trat-sign-layout` theo phần trăm trang: chạy `signnet.py` trên ảnh từng trang, bộ chấm dòng của `initial.py` trên dòng chữ hệ thống gửi |
| `checkpoint.py` | lưu và nạp checkpoint train (optimizer, scheduler, bước, trạng thái random), đẩy lên và tải về từ repo private trên Hugging Face để chạy tiếp ở nền tảng khác |
| `initial.py` | đoán ký nháy theo dòng chữ của lớp text: đặc trưng mỗi dòng, ghép ký nháy với dòng mang nó, đặt khung ngay cuối dòng |
| `fill.py` | ghi số, ngày ban hành (issue #52): hàng chữ của trang (lớp text kèm phông, toạ độ, đường chân chữ từng ký tự; dòng OCR kèm khung từng từ và đường chân chữ đọc từ vết mực), tách dòng số, dòng ngày thành từng chỗ trống (số, ký hiệu in dở, địa danh, ngày, tháng, năm), chữ in sẵn giữ nguyên, chữ ghi vào đặt trên đường chân chữ của hàng, số 0 theo Nghị định 30, gợi ý thể thức; không có dòng thì đặt cả dòng ở chỗ giấy trắng gần chỗ Nghị định 30 quy định; ghi lên PDF (pypdfium2, PDF đã ký số thì ghi nối cuối tệp) hay lên ảnh, trên ảnh chỉ xoá dấu chấm trong ô |
| `fill_defaults.json` | chỗ đặt mặc định khi văn bản không có dòng số, dòng ngày: trung vị trên golden dataset, dựng bằng `scripts/fill_defaults.py` |
| `fonts/` | phông Tinos (đo chữ như Times New Roman, đủ chữ Việt, giấy phép OFL trong `OFL.txt`) để ghi số, ngày khi không có mạng |

## Lệnh trong scripts/

| Lệnh | Làm gì |
|---|---|
| `read_page` | OCR một trang, ghi ảnh từng dòng và dataset nháp vào `out/<trang>/` |
| `make_lines` | sinh ảnh dòng chữ kèm label |
| `pdf_lines` | cắt dòng thật từ PDF có lớp text, chia train, val, test theo văn bản |
| `finetune` | fine-tune VietOCR trên dataset train và val; `--init` đi từ một bản fine-tune có sẵn, `--ckpt` lưu checkpoint để chạy tiếp khi phiên GPU bị cắt; `--augment ugly` làm xấu ảnh theo `trat/augment.py` (mờ, JPEG, bóng tay, nghiêng) |
| `bench_ocr_pages` | đo trat-ocr trên ảnh cả trang qua đường chạy của máy chủ (nắn trang, tìm dòng, đọc dòng), so với chữ người đọc gõ lại; ghi số giây từng bước |
| `hw_data` | gom dòng chữ viết tay (Cinnamon, HenryBui, ảnh web đã gắn nhãn) cùng dòng chữ in thành bộ train VietOCR, ảnh cao 64 px |
| `score` | tính CER của một model trên một dataset |
| `find_fields`, `eval_fields` | tìm chỗ điền số và ngày; đo trên PDF sạch và bản scan giả lập |
| `seal_check` | đo việc tìm con dấu trên PDF đã ký số |
| `inspect_pdf`, `plot_log` | xem nhanh PDF; vẽ đường loss từ log train |
| `run_all.sh` | train lần lượt nhiều cấu hình rồi chấm mọi model trên cùng các tập test |
| `gov_docs` | tải văn bản kèm đáp án (số, ngày, loại, trích yếu, người ký) từ cổng văn bản Chính phủ vào `datasets/docs`; `fields` thu lĩnh vực qua form tìm kiếm vào `datasets/docs/fields.jsonl` |
| `doc_text` | lấy chữ trang đầu và trang ký (`docmodel.signing_page`) của từng văn bản, từ lớp text hay OCR, kèm ô chữ ký |
| `train_doc` | fine-tune BamiBERT cho phân loại (cả văn bản hay chỉ trích yếu) và trích thông tin |
| `export_onnx` | xuất một bản BamiBERT sang `model.onnx` để cụm chạy bằng ONNX Runtime, so độ lệch với bản gốc |
| `bench_doc` | chấm trat-extract, trat-classify theo từng loại chữ đầu vào |
| `number_lines` | cắt dòng số ký hiệu của bản scan trong tập train, val làm dữ liệu train trat-ocr, label là số trên cổng |
| `signer_lines` | cắt dòng tên người ký của bản scan làm dữ liệu train trat-ocr, label là tên trên cổng: OCR trang theo thứ tự điểm khung chữ ký, con dấu của `trat/signnet.py`, giữ dòng chỉ gồm chữ cái, cùng số từ và giống tên; `--for-test` dựng bộ chấm trên tập test |
| `bench_number_ocr` | so các bản trat-ocr trên dòng số ký hiệu của bản scan trong tập test, trang vẽ kèm lớp form; `--jobs` chia cho nhiều tiến trình |
| `sign_labels`, `sign_negatives` | dựng nhãn vùng ký từ PDF đã ký số của `datasets/docs`; thêm trang giữa văn bản không có vùng ký |
| `sign_review`, `sign_gold` | vẽ nhãn lên trang để soát bằng mắt; áp kết quả soát (`experiments/signzone_gold_review.json`) để dựng golden dataset |
| `sign_forms` | label vùng ký cho trang mẫu biểu chưa ký: chọn trang, dựng khung đề xuất bằng luật, áp kết quả soát bằng mắt thành thư mục train; ô số, ô ngày theo quy ước golden dataset, bỏ trang gần trùng golden |
| `sign_signed` | nhãn trang đã ký: trang có lớp text vẽ kèm ô ký số và ảnh chữ ký; trang scan xét mọi trang tới trang 30, tìm con dấu, dấu treo, dấu giáp lai, dấu mức độ khẩn theo vết mực đỏ, và chữ ký đè nửa phải con dấu |
| `sign_real` | bộ test trang chưa ký (mẫu biểu, dự thảo) và bốn dạng ảnh của chúng: scan, ảnh chụp, ảnh xem trước, JPEG nén |
| `train_signzone`, `predict_signzone` | train `trat/signnet.py` trên một hay nhiều thư mục nhãn (cùng trang ở nhiều thư mục thì lấy dòng của thư mục sau), train tiếp từ model cũ (`--init`, `--queries` thêm query), chọn epoch theo tỉ lệ khung trúng trên val, chọn ngưỡng từng loại khung trên val; chạy model trên một tệp nhãn |
| `kaggle_signzone` | chạy trên Kaggle: `train_signzone` trên một GPU T4 rồi chạy model gốc và model mới trên các bộ test; code, cấu hình, model khởi đầu lấy từ dataset có `config.json` mới nhất; không chạy ở máy |
| `signzone_coco`, `predict_signzone_paddle` | đổi nhãn vùng ký sang dạng COCO để fine-tune PP-DocLayout-M bằng PaddleX; chạy model đó |
| `train_initial`, `predict_initial` | train bộ chấm dòng cho ký nháy (HistGradientBoosting của scikit-learn, ngưỡng chọn bằng chấm chéo 5 phần theo văn bản); đoán ký nháy ở trang có lớp text, `--base` ghép với dự đoán của model nhìn ảnh |
| `predict_sign_layout` | chạy `trat/signlayout.py` trên một tệp nhãn (golden dataset, bộ trang chưa ký) theo đường đi của request (dòng theo phần trăm trang, ảnh JPEG 100 dpi) cho `bench_signzone` |
| `sign_layout_gold` | dựng golden dataset của trat-sign-layout (`datasets/signlayout`): tệp như người dùng tải lên trang Chạy thử (PDF có lớp text, mẫu biểu, scan, ảnh, ảnh chụp, tệp đã thử), đáp án đề xuất, tờ soát bằng mắt, áp kết quả soát |
| `bench_sign_layout` | chấm trat-sign-layout trên `datasets/signlayout` theo đường đi của trang Chạy thử: văn bản đặt đúng chữ ký, từng loại khung, các dòng chữ, theo loại tệp; `--scores` ghi điểm cho bản phát hành |
| `bench_signzone` | bộ chấm cũ: chấm luật (`--rule`) hay một tệp dự đoán (`--pred`) trên golden dataset vùng ký cũ (chỉ trang có lớp text), theo từng loại khung |
| `bench_layout` | bộ chấm cũ của trat-sign-layout: dòng số, dòng ngày, dòng họ tên người ký, đáp án lấy từ cổng |
| `bench_abstract` | chấm trat-classify khi chỉ có trích yếu, lúc soạn văn bản đi chưa có dự thảo |
| `train_field` | fine-tune multilingual-e5-small trên cặp trích yếu, tên lĩnh vực; chọn ngưỡng `min_cosine` trên calib |
| `bench_field` | chấm gợi ý lĩnh vực với danh sách đủ, danh sách nhỏ có tên đúng và danh sách không có tên đúng |
| `train_route` | fine-tune multilingual-e5-base thành bi-encoder trên 908 công văn gắn bộ chủ trì (`datasets/route/gov`) và 442 văn bản gắn phòng chủ trì trong 12 phòng của một ngân hàng (`datasets/route/dept`), chọn epoch theo dev cấp bộ cộng dev cấp phòng |
| `form_synth` | sinh chữ của tờ khai hoạt động báo chí theo mẫu 01/BC-BNG kèm nhãn từng trường: song ngữ hay không, dạng bảng hay từng người, lẫn lỗi OCR hay gặp |
| `train_lite` | train model đọc dòng cỡ nhỏ `trat/litereader.py`; `--init` học tiếp, `--more` trộn thêm bộ dòng tự sinh, `--wide` bản lớn hơn |
| `synth_lines` | sinh ảnh dòng chữ cho loại dữ liệu train còn thiếu: email, số quốc tế, tên nước ngoài, ký tự hiếm |
| `passport_synth` | sinh người, mã máy và trang hộ chiếu giả (có chữ SPECIMEN) để dạy OCR và thử `trat/passport.py` |
| `train_form` | fine-tune multilingual-e5-small gắn nhãn từng trường trên tờ khai do `form_synth` sinh |
| `train_related` | fine-tune bge-reranker-v2-m3 trên cặp văn bản gắn nhãn tay ở `datasets/related`, chọn epoch và ngưỡng `min_score` trên val, cắt bảng từ vựng |
| `bench_search` | chấm trat-search trên câu hỏi viết tay ở `datasets/search`: câu đúng trọn, loại sổ, bộ lọc, từ khoá |
| `bench_route` | chấm trat-route trên bộ nhãn tự gắn ở `datasets/route`: phòng chủ trì đứng đầu, nằm trong ba mục, số phòng đã gắn nằm trong ba mục |
| `bench_summary` | đo trat-summary qua llama.cpp trên văn bản gắn tay ở `datasets/summary`: thời hạn đúng, sai, sót, số token, thời gian; câu chữ đọc bằng mắt trong tệp kết quả |
| `bench_draft` | đo trat-draft qua llama.cpp trên tám ca ở `datasets/draft`: số token, thời gian, ô trống còn lại; bản nháp đọc bằng mắt |
| `bench_retention` | chấm trat-retention trên bộ nhãn tự gắn ở `datasets/retention`, gửi 80 mục đầu bảng như hệ thống hay cả bảng |
| `bench_related` | chấm trat-related: AP trên mọi cặp, độ chính xác và tỉ lệ bắt được ở ngưỡng `min_score`; `--tune` chọn lại ngưỡng trên val |
| `golden_run` | gọi Trát qua `/v1` cho mọi ca của golden dataset sáu tác vụ tra cứu, nơi xử lý, văn bản liên quan, thời hạn lưu trữ, tóm tắt, soạn thảo (thư mục golden nằm ngoài repo), ghi kết quả thô và số giây từng ca |
| `golden_score` | chấm kết quả thô của `golden_run` so với nhãn gõ tay, `-v` in từng ca sai; bản nháp soạn thảo phải đọc bằng mắt |
| `bench_rag` | chấm chatbot hỏi đáp trên golden set `experiments/rag_gold_v1.jsonl`: kiểm tra câu trích, lập chỉ mục e5, recall@3 và recall@5 (có thể ghép BM25), lấy câu trả lời qua llama-server, cộng điểm chấm tay |
| `rag_pairs` | chọn đoạn văn ngoài tập test và val (bỏ bản trùng văn bản test, chữ hỏng phông, biểu mẫu), gửi từng đoạn tới llama-server để sinh câu hỏi, in đoạn kèm câu hỏi để chấm tay |
| `kaggle_rag_gen` | chạy trên Kaggle: tải llama.cpp và model GGUF, bật llama-server trên 2 GPU T4 rồi gọi `rag_pairs generate`; không chạy ở máy |
| `kaggle_rag_train` | chạy trên Kaggle: train e5 bằng `train_rag_embed` trên một GPU T4, có Hugging Face token thì cất checkpoint lên đó; không chạy ở máy |
| `train_rag_embed` | fine-tune multilingual-e5-small trên cặp câu hỏi, đoạn văn: lọc cặp và lấy đoạn khó bằng e5 gốc, loss InfoNCE, lưu checkpoint định kỳ và chạy tiếp được |
| `release` | phát hành một phiên bản model trat-* lên máy chủ (`model/releases/`, `model/releases.json`), rồi in các dòng của `docs/vision.md` còn ghi bản khác bản đang chạy |
| `fill_defaults` | tính chỗ đặt mặc định của dòng số, dòng ngày từ golden dataset của trat-sign-layout, ghi `trat/fill_defaults.json` |
| `test_fill` | test của `trat/fill.py`: tách chỗ trống, chữ ghi vào mỗi chỗ, ngày không có thật, ô đã có chữ chỉ ghi khi bấm Đổi, cả dòng khi thiếu dòng, mỗi gợi ý thể thức một ca có và một ca không; chạy trong CI |
| `test_search` | test luật của trat-search: ngày tương đối qua mốc năm, loại sổ, tên cơ quan, người ký, câu không dấu, câu gõ tắt, hai giá trị cùng loại; chạy trong CI |
| `test_route` | test phần chọn của trat-route với điểm giả lập: câu ghép, thứ tự, vai trò, độ tin cậy, lịch sử chủ trì; chạy trong CI |
| `test_text_tasks` | test phần luật của trat-summary, trat-draft, trat-retention: tách việc, thời hạn, câu mở, cắt độ dài, ô trống, JSON bị cắt, chọn mục với điểm giả lập; chạy trong CI |
| `test_related` | test phần chọn ứng viên của trat-related với điểm giả lập: ngưỡng, tối đa 5 gợi ý, thứ tự, loại quan hệ, lý do; chạy trong CI |
| `bench_fill` | chấm chỗ ghi số, ngày trên golden dataset của trat-sign-layout theo loại tệp và nguồn của ô (model, dòng chữ, mặc định) |
| `bench_slots` | chấm từng chỗ trống ngày, tháng, năm, địa danh, ký hiệu trên `datasets/signlayout/slots.jsonl`: khung model đoán, và ô `trat/fill.py` dùng để ghi |
| `live_models` | in bản model đang chạy trên máy chủ (`--kube trat`), vì `model/releases.json` ở máy cá nhân lạc hậu |
| `cmp_scores` | so hai tệp kết quả chấm của một model; dừng khi một model khác model đang so có bản khác nhau giữa hai lần chấm |
| `rag_sft`, `kaggle_rag_gemma` | dựng mẫu train RAFT cho Gemma 4 E2B; train LoRA trên Kaggle |
| `test_form` | test của `trat/formmodel.py`: ngày, email, mã nước, tên tỉnh, một từ một nhãn, xếp vào khuôn; nhãn của `form_synth` khớp chữ; chạy trong CI |
| `test_papers` | test của `trat/papers.py`: giấy nào đi đường này, bỏ giá trị model tự nghĩ ra, số thẻ không thành số hộ chiếu |
| `test_passport` | test của `trat/passport.py`: số kiểm tra, mã máy, trang đọc hỏng mã máy, nhiều hộ chiếu trong một tệp, không nhận nhầm tờ khai; chạy trong CI |
| `test_llm` | test của `server/llm.py` (`trat-form`, `trat-chat`) |
| `test_server` | test quyền của key, lịch sử lượt gọi, báo lỗi `/v1`, đổi bản, tạm dừng, lần chạy thử; cần đủ thư viện của máy chủ và `httpx` nên chạy ở máy, không có trong CI |

## Web

- `server/` dùng FastAPI, `web/` dựng bằng React; lệnh `npm run build` của web build ra `web/dist/`, và FastAPI phục vụ
  luôn trang này. `start.ps1` nạp `.env` rồi bật server.
- Bốn trang: Chạy thử (`/try/<model>/<tệp hay đầu vào>`, `web/src/pages/try`, `server/api_try.py`), Model và API key
  (`web/src/pages/admin`, `server/api_admin.py`), Docs (`web/src/pages/docs`: chữ của từng model ở `content.ts`, code mẫu ở
  `code.ts`, viết theo `server/provider.py`; điểm và thời gian lấy từ `/api/models`, `/api/stats` chứ không chép vào web).
- Chạy thử có đủ 12 model, mỗi model một màn nhập và một màn kết quả riêng. `trat-ocr`, `trat-extract`, `trat-summary`,
  `trat-sign-layout`, `trat-form` chạy trên kho tệp dùng chung; các model còn lại nhận dữ liệu người thử nhập, mỗi model một danh sách
  (bảng `inputs`). Danh mục, nơi nhận, bảng thời hạn, tiêu chí, khuôn biểu mẫu, công cụ của trò chuyện dùng chung cho mọi lần thử,
  sửa trên web thì lưu ở bảng `settings`, chưa sửa thì lấy bộ mẫu trong `server/samples`.
- Mỗi lần chạy thử là một dòng trong bảng `trials`, chạy trên luồng nền (`server/trials.py`, hai lần cùng lúc): trang hỏi lại nửa giây
  một lần để hiện từng bước, dừng được giữa hai bước, xong thì giữ cả kết quả nên mở lại, so hai lần và chấm (bảng `marks`) được.
  Máy chủ khởi động lại thì lần đang chạy thành "đã dừng". Chạy thử không ghi vào `api_calls` và vẫn chạy khi model bị tạm dừng.
- `server/playground.py` dựng đầu vào như hệ thống quản lý văn bản dựng rồi gọi chính các hàm của provider. Chữ OCR của mỗi trang cất
  cạnh tệp theo bản `trat-ocr` (`ocr-<trang>-<bản>.json`), model khác dùng lại chứ không đọc lần nữa. `trat-summary` trên tệp chạy
  `trat-extract` trước để có số, ngày, cơ quan cho câu mở. Kết quả có `regions`: các vùng tô lên trang theo phần trăm trang, mỗi vùng
  mang key trùng với dòng kết quả bên phải. Model không trả vị trí của giá trị, nên `playground.locate`, `find_value` dò dòng chữ chứa giá
  trị ấy; provider `/v1` không trả thêm gì.
- Trang Model và API key tính số liệu từ bảng `api_calls` (`server/calls.py`): theo giờ trong hôm nay hay theo ngày trong 7, 30 ngày,
  chia theo model, theo key, kèm lịch sử từng lượt lọc được và tải được CSV. Đổi bản đang chạy (`releases.set_active`) chỉ được với bản còn
  tệp trên ổ và khác tệp với bản đang chạy; `trat-chat` không đổi trên web được vì phải khởi động lại pod llama.cpp. Tạm dừng một model
  thì `/v1` trả 503.
- Component và token màu của web khớp một-một với file Figma Trat-AI: `web/src/tokens.css` là bộ biến "Trát" (chỉ có
  bản sáng) và ba effect style Elevation/1, /2, /3; `web/src/components/ui.tsx`, `kit.tsx` là các component cùng tên ở trang
  Components, `Paper.tsx` là trang giấy có vùng tô, `Json.tsx` là khung JSON. Sửa một bên thì sửa cả bên kia.
- Phông: chữ thường Be Vietnam Pro, số và mã JetBrains Mono, chữ xem trước khi ghi lên văn bản Tinos. Cả ba đóng gói qua
  `@fontsource` nên chạy không cần mạng. Chữ Trát cạnh con dấu là hình SVG vẽ từ nét phông bút lông Comforter Brush
  (`web/src/components/TratWordmark.tsx`, dựng bằng `tools/make_logo.py`, tệp chỉ có ở máy tôi, không có trong Git): gõ bằng phông
  ấy thì nét ngang của chữ T đè mất dấu sắc, nên hình vẽ nâng dấu sắc lên trên nét ngang.
- Chuyển động theo kiểu iOS: mục đang chọn ở menu trên, Tabs và mục lục Docs có lớp nền trượt
  sang mục mới (`web/src/components/useSlidePill.ts`, chạy bằng `clip-path`), nội dung mới hiện lên từ thấp 6px
  (`.page-enter`); bật giảm chuyển động thì chỉ còn mờ dần.
- Danh sách model, key, tệp và số liệu hôm nay được tải sẵn ngay khi vào app và giữ trong bộ nhớ của tab
  (`web/src/cache.ts`); mở một trang thì `useLoad` vẽ bản đã có rồi hỏi lại máy chủ ngầm. Địa chỉ trang giữ đủ chỗ đang xem
  (model, tệp, lần chạy, tab, lượt gọi), nên tải lại hay gửi link vẫn về chỗ cũ.
- Ghi số, ngày ở Chạy thử khi chọn `trat-sign-layout` (issue #52, `web/src/pages/try/fill.tsx`): kết quả có thêm `fill`, tính
  trên tệp gốc nên đọc được phông từng ký tự của PDF. Ô model, các hàng chữ của trang đầu lưu cùng lần chạy (`fill_state`);
  mỗi lần người dùng đổi số, ngày, ký hiệu, địa danh hay kéo ô thì trang gọi `/api/fill/check` để tính lại chữ sẽ ghi và gợi
  ý. Ngày, tháng, năm chọn từ bảng (bảng ngày chỉ có những ngày tháng đó có), ô nào in sẵn thì khoá riêng ô ấy; thiếu một trong ba thì
  chưa ghi dòng ngày.
  `/api/fill` ghi ra `filled.pdf` (hay `filled.png` với ảnh) cạnh tệp gốc, ảnh trang của bản đó lấy qua
  `/api/files/<id>/pages/<n>.png?filled=1`, tải về ở `/api/files/<id>/filled`, Hoàn tác là `DELETE /api/fill/<id>`. Chạy
  lại model thì bỏ bản đã ghi. Chữ xem trước trên trang vẽ bằng Tinos (`@fontsource/tinos`) cùng cỡ, kiểu, màu với chữ sẽ ghi.
- Tệp tải lên, lần chạy thử, API key (bản băm SHA-256) và lịch sử gọi `/v1` lưu trong SQLite ở `app_data/` (`server/store.py`);
  database tạo bởi bản cũ được thêm cột còn thiếu lúc mở.
- `TRAT_HOME` trỏ `model/` và `app_data/` sang thư mục khác, để thử bản mới trên bản sao dữ liệu. `TRAT_UPSTREAM_URL` cho máy thiếu model
  hay thiếu RAM mượn model của một Trát khác qua `/v1` (`server/upstream.py`); mặc định chỉ `trat-ocr`, `trat-sign-layout`, `trat-search` chạy
  tại chỗ.
- Đặt `TRAT_ADMIN_PASSWORD` thì mọi đường `/api` cần đăng nhập (`server/auth.py`): một tài khoản lấy từ biến môi trường,
  cookie phiên ký bằng HMAC, không lưu ở server. Để trống thì không cần đăng nhập.
- Train và chấm điểm không có trên web: chạy các lệnh trong `scripts/` ở máy train
  ([docs/decisions/0002-web-for-users.md](docs/decisions/0002-web-for-users.md)).

## Provider cho hệ thống quản lý văn bản

- `server/provider.py` mở `/v1/models` và `/v1/chat/completions` theo chuẩn API của OpenAI. Hệ thống thêm Trát làm
  một kết nối model rồi chọn model `trat-*` cho từng tác vụ. Key là `TRAT_API_TOKEN` hay key tạo trên trang API key;
  mỗi request ghi một dòng vào bảng `api_calls` (giờ, key, model, bản model, địa chỉ gọi, thời gian, mã lỗi kèm lý do, không có
  nội dung).
- Mỗi key đặt được: các model được gọi, số lượt mỗi ngày (chỉ đếm lượt đã chạy), ngày hết hạn, địa chỉ được gọi, tạm khoá; đổi chuỗi key
  thì chuỗi cũ còn dùng 24 giờ (`server/access.py`). Địa chỉ gọi lấy từ `X-Real-IP` khi `TRAT_PROXY=1`. Key bật "lưu nội dung"
  thì request và response giữ 7 ngày ở bảng `api_contents`, ảnh thay bằng chuỗi giữ chỗ; mặc định tắt.
- Lỗi trả về theo khuôn OpenAI (`error.message`, `type`, `code`): 400 cho tên model sai, JSON hỏng, ảnh không mở được hay ảnh gửi bằng
  địa chỉ web; 401, 403, 429 cho key; 500 khi model lỗi; 503 khi model tạm dừng. Thiếu thẻ `<du_lieu>` ở model cần dữ liệu thì vẫn trả
  200 kèm trường `warning`, vì hệ thống gọi tới kiểm tra kết nối bằng một câu chào.
- Request có JSON giữa thẻ `<du_lieu>` thì Trát trả JSON theo khuôn tác vụ. Request không có thẻ đó, như client gọi
  một model OCR thường (prompt cộng ảnh), thì `trat-ocr` trả chữ thuần trong `content`, các trang cách nhau một dòng
  trống.
- `trat-form` với tờ khai hoạt động báo chí (`trat/formmodel.py`, issue #58): multilingual-e5-small đã fine-tune
  (`scripts/train_form.py`, dữ liệu do `scripts/form_synth.py` sinh) gắn nhãn từng mẩu chữ là họ tên, ngày sinh, số hộ
  chiếu... và chỗ bắt đầu thông tin của mỗi người; luật đổi ngày, tên nước, tên tỉnh rồi xếp vào khuôn client gửi. Mỗi tờ
  mất dưới một giây, giá trị là chữ cắt từ tờ khai. Chỉ đi đường này khi khuôn không có trường nào ngoài các trường model
  biết và chữ gửi lên đúng là tờ khai (`FormModel.supports`, `provider.quick_form`); biểu mẫu khác thì theo đường dưới.
  Bản chụp hộ chiếu đính kèm hồ sơ cũng được gửi lên với khuôn ấy, và được đọc bằng luật (`trat/passport.py`). Giấy tờ khác có
  thông tin về người (thị thực, căn cước, lý lịch, thẻ nhà báo, giấy đặt phòng) thì Gemma đọc bằng lời nhắc riêng chỉ hỏi về người
  (`trat/papers.py`): mỗi tờ khoảng 10 giây, còn để Gemma điền cả khuôn tờ khai thì mất 91-123 giây. Giấy không nói về ai (vé, danh mục
  thiết bị) thì trả trống ngay.
- `trat-form` với biểu mẫu khác và `trat-chat` không dùng model train sẵn mà chuyển tiếp tin nhắn của
  client sang máy chủ llama.cpp đang chạy Gemma 4 E2B (`server/llm.py`, địa chỉ lấy từ biến `TRAT_LLM_URL`, trên cụm
  là Service `trat-llm` ở `deploy/k8s/trat-llm.yaml`).
- `trat-form`: client mô tả khuôn cần điền bằng `response_format` của chuẩn API OpenAI, llama.cpp dựng grammar từ
  khuôn ấy nên câu trả lời không hỏng khuôn và không điền được mã ngoài danh sách client liệt kê trong `enum`. Dùng
  cho biểu mẫu, mỗi loại một khuôn trường khác nhau, nên khuôn do client gửi.
- Client tắt phần suy nghĩ của model bằng `chat_template_kwargs: {"enable_thinking": false}`, khoá đi thẳng vào
  template Jinja của Gemma. Việc cần chính xác như điền biểu mẫu thì nên để model suy nghĩ. Đo ngày 18/12/2026 trên
  bảy tờ khai có đáp án đọc tay, để suy nghĩ thì điền đúng 288/288 trường trong 244 giây, tắt đi thì xong trong 194
  giây nhưng chỉ đúng 281/288. Ngày 23/12/2026 đo lại trên cụm với lời nhắc hiện tại của client: tắt suy nghĩ đúng 283/288,
  năm chỗ sai đều ở quốc tịch (bốn chỗ ghi mã nước vào ô tên nước), và tờ khai một phóng viên mất 58 giây thay vì
  197 giây. `reasoning_budget` của llama.cpp chỉ nhận ở dòng lệnh, gửi trong thân request thì model
  vẫn suy nghĩ như thường.
- `trat-chat`: client mô tả các công cụ nó cho model gọi trong `tools`, cũng theo chuẩn API OpenAI. Model cần dữ liệu
  thì trả `tool_calls`, client chạy công cụ rồi hỏi tiếp lượt sau, nên vòng lặp gọi công cụ nằm ở client. Client gửi
  `stream: true` thì Trát chuyển tiếp từng mẩu SSE của llama.cpp, chỉ đổi tên model trong mẩu thành `trat-chat`.
  Bản v2 cộng thêm adapter LoRA train trên câu hỏi tự viết để model gọi công cụ ngay, không viết đoạn suy nghĩ khoảng 500 token
  trước đó: golden 70 câu đúng 66, bản v1 để suy nghĩ đúng 62, tắt suy nghĩ chỉ đúng 54. Pod llama.cpp tải adapter từ
  `/v1/models/trat-chat/files/lora` lúc khởi động; request có `tools` thì `server/llm.py` bật adapter và tắt suy nghĩ, các tác vụ
  khác vẫn dùng Gemma gốc. Pod chưa có adapter thì chạy như v1.
  Client để luật trả lời ở tin nhắn `system` riêng thì Trát ghép nó vào câu hỏi đầu tiên (`llm.merge_system`), vì để riêng thì Gemma
  bỏ sót nhiều câu cần tra: đo ngày 24/12/2026 với adapter của v2 trên 70 câu, để riêng đúng 61, ghép vào đúng 65; với Gemma gốc ngày
  18/12/2026 thì để riêng không gọi công cụ nào, ghép vào đúng 73/80 câu. `llm.prime` cho llama.cpp đọc trước luật ấy cùng mô tả công
  cụ, nên câu hỏi đầu tiên không phải chờ; máy mới cài thì lấy phần đọc trước ở `head` của bản model đang chạy, nếu có. Câu trả lời lặp
  mãi một đoạn thì `llm.stream` dừng ngay (`llm.looping`). Luật viết càng dài thì điểm càng tụt: thêm
  ba dòng dặn cách dựng liên kết làm tụt từ 76/80 xuống 73/80. Cuộc trò chuyện đã có lịch sử cũng khó hơn hẳn, chỉ
  22/30 câu trên 10 ca, vì model hay hiểu sai câu rút gọn kiểu "thẻ của người này".
- `trat-ocr` OCR cả trang bằng VietOCR; `trat-sign-layout` dùng luật bố cục trên các dòng hệ thống gửi kèm, cộng model
  tìm vùng ký (mục dưới);
  `trat-extract`, `trat-classify` dùng hai bản BamiBERT (`trat/docmodel.py`). Hệ thống gửi chữ cả văn bản liền một
  chuỗi; `split_text` đưa riêng đoạn quanh khối ký (`docmodel.signing_part`) để model thấy người ký.
- `trat-classify` chọn loại văn bản theo thứ tự: trích yếu mở đầu bằng tên một loại trong danh mục hệ thống gửi kèm
  thì lấy loại đó; chưa có dự thảo thì "V/v" là Công văn, còn lại hỏi model chỉ đọc trích yếu (`model/doc/type-abstract`,
  phát hành ở phần `abstract` của `trat-classify`), độ tin cậy dưới `min_confidence` trong `report.json` thì trả `null`;
  có dự thảo thì dùng model đọc cả văn bản như `trat-extract`.
- `trat-related` chọn văn bản liên quan trong `candidates` hệ thống gửi (issue #62). Hệ thống tự tìm văn bản được nhắc
  số ký hiệu, rồi gửi tới 12 ứng viên có trích yếu giống nhất theo trigram. `trat/relatedmodel.py` chấm từng cặp
  "trích yếu (cơ quan)" bằng cross-encoder bge-reranker-v2-m3 đã fine-tune, lấy tối đa 5 ứng viên có điểm từ
  `min_score` trong `report.json` trở lên. Các cặp chạy song song, mỗi cặp hai nhân. Loại quan hệ là REPLY, REPLACE, AMEND hay BASIS khi văn bản đang xem nhắc số
  ký hiệu của ứng viên sau chữ "trả lời", "thay thế", "sửa đổi", "bổ sung" hay "căn cứ"; còn lại là RELATED. Hai
  quyết định khen thưởng trùng trích yếu ("Về việc tặng Bằng khen ...") là khen hai nơi khác nhau, nên chỉ gợi ý khi văn
  bản đang xem nhắc số ký hiệu của quyết định kia. Model
  nằm ở `model/related/related-bge-m3`, phát hành ở phần `model` của `trat-related`. Bảng từ vựng đã cắt còn token chữ
  Latin và token gặp trong văn bản tiếng Việt, tokenizer gốc giữ nguyên và id đổi qua `remap.npy`; weights lưu fp16,
  nạp lên chạy fp32 chiếm khoảng 1,7 GB RAM.
- `trat-route` gợi ý nơi xử lý văn bản đến (issue #64). `trat/route.py` ghép "<loại> của <cơ quan gửi>: <trích yếu>"
  và "<tên>: <chức năng nhiệm vụ>" của từng ứng viên hệ thống gửi; `trat/routemodel.py` mã hoá hai phía thành vector
  bằng bi-encoder multilingual-e5-base đã fine-tune (`scripts/train_route.py`), điểm là softmax của cosine chia nhiệt
  độ 0,05, nên các ứng viên cộng lại bằng 1. Vector ứng viên giữ trong bộ nhớ đệm theo chữ mô tả, nên mỗi văn bản chỉ
  mã hoá trích yếu, khoảng 0,06 giây trên CPU laptop; lần đầu gặp một danh sách thì mã hoá thêm các ứng viên, khoảng
  0,3 giây mỗi ứng viên có chức năng nhiệm vụ dài. Trả ba ứng viên điểm cao nhất, mục đầu là chủ trì; hơn 40 ứng viên
  thì giữ 40 ứng viên có nhiều chữ chung với văn bản nhất trước khi chấm. Model nằm ở `model/route/route-e5-base-v1`,
  phát hành ở phần `model` của `trat-route`; weights lưu fp16 khoảng 560 MB, nạp lên chạy fp32.
- `trat-summary` tóm tắt văn bản (`trat/summary.py`, issue #65). Câu mở ("<loại> số ... ngày ... của ... về ...") dựng
  từ dữ liệu hệ thống gửi; việc cần làm và thời hạn tách bằng luật từ các mục "1.", "a)", "-" mở bằng cơ quan thực
  hiện, nên thời hạn luôn là ngày có trong văn bản. Gemma 4 E2B (pod `trat-llm`, qua `server/llm.py`) chỉ đọc bản rút
  gọn khoảng 4.000 ký tự và viết một hai câu nội dung chính cùng tối đa bốn ý chính. llama.cpp lỗi thì vẫn trả câu mở
  và các việc. Đoạn ghi một hạn còn ở phía trước mà luật không tách được cơ quan thực hiện thì vẫn trả thành một việc, để
  trống cơ quan.
- `trat-draft` gợi ý dàn ý và phần thân văn bản đi (`trat/draft.py`, issue #65). Người soạn có đưa ý chính thì mã tách
  thành từng ý, dựng câu mở và dàn ý theo loại văn bản; Gemma 4 E2B chỉ viết mỗi ý một đoạn. Đoạn thiếu ngày, con số, tên
  riêng của ý gốc hay nhắc cơ quan ý ấy không nói thì bỏ, dùng câu của người soạn. Không có ý chính thì Gemma viết cả bài
  từ trích yếu và phần thân văn bản tham khảo đầu tiên cắt còn 1.500 ký tự, bản FULL tối đa 560 token để kịp 60 giây hệ
  thống chờ; ô trống trong ngoặc vuông chỉ để khi câu văn cần một thông tin chưa có.
- `trat-retention` chọn mục thời hạn lưu trữ (`trat/retention.py`, issue #65) bằng model của `trat-related`: chấm các
  mục chuyên môn, trộn nửa nửa với điểm trùng từ IDF, đạt 0,5 thì chọn; không đạt thì chọn mục chung trong nhóm "Hồ
  sơ, tài liệu chung" theo loại văn bản và nơi ban hành, tìm mục theo tên chứ không theo mã.
- `trat-search` đổi câu hỏi tra cứu thành bộ lọc bằng luật (`trat/search.py`, issue #63), không dùng model học máy, vì
  hệ thống chỉ chờ tác vụ này 15 giây. Ngày tương đối tính theo `today` hệ thống gửi; bộ lọc chỉ trả cho tiêu chí có
  trong `criteria`; đơn vị, loại văn bản, độ khẩn chọn trong `values` của tiêu chí ấy; tên cơ quan, người ký, từ khoá
  cắt từ câu gốc. Loại văn bản và tên bộ gõ tắt ("cv của btc") thì trả tên đầy đủ. Câu hỏi hai giá trị cùng loại ("Bộ Tư
  pháp và Bộ Nội vụ") thì trả hai bộ lọc cùng `key`.
- Tên loại trong danh mục so sau khi bỏ phần trong ngoặc (`provider.pick_type`): danh mục tách "Quyết định (cá biệt)"
  và "Quyết định (quy phạm)" thì chọn bản quy phạm khi số ký hiệu ở phần đầu có năm giữa hai dấu "/"
  ("12/2026/QĐ-UBND"), còn lại chọn bản cá biệt; trích yếu lúc soạn chưa có số nên luôn là bản cá biệt.
- Lĩnh vực của `trat-classify` chỉ chọn trong `catalogs.fields` hệ thống gửi kèm, vì mỗi cơ quan tự đặt danh sách
  này; danh sách trống thì trả `null`. Trích yếu (chưa có thì 25 dòng đầu dự thảo) chứa nguyên một tên trong danh
  sách, so sau khi bỏ dấu, thì lấy tên đó với độ tin cậy 0,9. Không thì `trat/fieldmodel.py` lấy cosine giữa trích
  yếu và từng tên bằng e5-small đã fine-tune. Model nằm ở `model/field/field-e5-small`, phát hành ở phần `field` của
  `trat-classify`. Cosine cao nhất dưới `min_cosine` trong `report.json` của model thì trả `null`; độ tin cậy lấy từ
  bảng `confidence` cũng trong tệp đó.
- `trat-extract` trả mọi trường null khi 25 dòng đầu không có dấu hiệu thể thức nào (dòng "Số:", quốc hiệu, tiêu ngữ,
  dòng tên loại; `provider.has_format`): bản scan ký số chỉ có lớp text là vài dòng thông tin chữ ký.
- Cơ quan ban hành, cơ quan chủ quản và chức vụ người ký của `trat-extract` đọc bằng luật trong `trat/heading.py`, không
  qua model: tên cơ quan là các dòng in hoa ở cột trái phần đầu, trước dòng số ký hiệu; chức vụ là các dòng in hoa ngay
  trên họ tên người ký, sau dòng "KT.", "TM.", "TL."; chức vụ OCR đọc nhiễu ("PHÓ NHỦ TƯỚNG") được nắn về chức vụ gần
  nhất trong danh sách `TITLES`. Dấu che mất dòng chức vụ thì suy từ dòng ký thay: "KT. BỘ TRƯỞNG" là Thứ trưởng (bảng
  `DEPUTY`, issue #66).
- Model để trống trích yếu, bắt đầu muộn hay dừng giữa chừng thì `trat-extract` bù bằng các dòng dưới tên loại văn bản hay
  sau chữ "V/v" (`heading.abstract_by_rule`, `heading.complete_abstract`, issue #66).
- Trước khi đưa phần đầu bản OCR cho model, `trat-extract` bỏ chữ của dấu "ĐẾN" (Số, Ngày, Giờ) và dấu Cổng Thông tin
  điện tử Chính phủ (`heading.strip_stamp`), vì dấu đóng đè lên trích yếu làm model bỏ trống trích yếu (issue #66).
- Phiên bản đang chạy của mỗi model ghi ở `model/releases.json` (`server/releases.py`), đường dẫn tính từ `model/`.
  `scripts/release.py` ghi tệp này; máy chủ đọc lại ở request sau và nạp model mới, không cần restart. Chưa có tệp
  thì dùng `model/doc/type`, `model/doc/fields`, `model/field/field-e5-small`, `model/related/related-bge-m3`, `model/route/route-e5-base-v1` và
  model VietOCR trong cài đặt
  `default_model`.
- Mỗi phiên bản mang điểm cho bảng điểm của trang Model: `bench` theo dạng của `scripts/bench_doc.py` (trat-extract), hay
  `scores` là các dòng `{name, value, detail}`, value 0-1, cao là tốt (trat-ocr, trat-classify, trat-sign-layout,
  trat-related), ghi bằng
  `scripts/release.py --scores`.
- `trat-sign-layout` giữ các trường id dòng của luật và thêm `zones`: danh sách `{page, kind, box, confidence}`, `box`
  theo phần trăm trang. `trat/signlayout.py` chạy model tìm vùng ký trên từng ảnh hệ thống gửi kèm (ảnh thứ i ứng với
  trang thứ i), còn ô ký nháy do bộ chấm dòng chọn trên trang có lớp text, luôn trả dòng điểm cao nhất ở `initialLine`.
  `scanned` lấy các vùng số, ngày, chữ ký, con dấu trên trang không có lớp text. Hai model là phần `zones` (`.pt`) và
  `initial` (`.pkl`, train bằng `train_initial --no-meta`) của bản đang chạy; chưa phát hành thì đọc
  `model/signzone/zones.pt`, `model/signzone/initial.pkl`, không có tệp thì chỉ chạy luật.
- `trat-sign-layout` trả thêm `fill` (`server/provider.py` `fill_info`, `trat/fill.py`): chỗ ghi số, ngày trên trang đầu.
  Trang có lớp text thì dùng các dòng hệ thống gửi; bản scan thì OCR dải ngang quanh ô số, ô ngày. Trên bản scan, ảnh,
  khoảng ngang của ô ngày, tháng, năm, địa danh lấy theo khung chỗ trống model đoán (issue #54) khi có; các khung đó không
  vào `zones` mà nằm ở `fill.zones`. Request có thể gửi
  `issueNumber`, `issueDate` (hay `day`, `month`, `year`), `docType`, `symbol`, `place`, `boxes`, `edit` để Trát dựng sẵn chữ
  sẽ ghi; `writes` là danh sách chữ ghi vào từng chỗ kèm khung, đường chân chữ, phông và cách canh.
- Trường Trát chưa làm được, hay đoạn model lấy ra có độ tin cậy dưới 0,5, thì trả `null`.

## Deploy

- `deploy/Dockerfile` dựng một image: stage đầu build `web/`, stage sau cài Python, torch bản CPU và `requirements.txt`.
  Model và dữ liệu không nằm trong image.
- Trát chạy trên Kubernetes theo `deploy/k8s/trat.yaml`: một PVC Longhorn giữ `model/`, `app_data/` và các thư mục
  dữ liệu ở mục dưới, gắn vào đúng chỗ bằng `subPath`, nên dựng lại pod không mất gì. Deployment một replica,
  `RollingUpdate`: pod mới lên cùng node với pod cũ, nạp xong model rồi pod cũ mới tắt, nên deploy không làm gián đoạn. Ingress nhận tên miền. Tệp là khuôn có
  `${TRAT_HOST}`, `${TRAT_IMAGE}`, người quản trị apply bằng tay lần đầu hay khi tệp đổi.
- Trang gửi lại thì không đọc lần nữa: `server/pagecache.py` giữ kết quả trat-ocr của 200 trang gần nhất trong RAM, mỗi trang 30 phút,
  khoá là mã băm của ảnh cộng bản model. Trang đang đọc dở thì lượt sau chờ lượt trước. `TRAT_OCR_CACHE=0` để tắt.
- Hai trang được đọc gối đầu nhau (`Engine.lock`): trang sau nắn và tìm dòng trong lúc trang trước đọc chữ; chỗ gọi PaddlePaddle đi qua
  khoá riêng `Engine.paddle` vì thư viện này không chạy được từ nhiều luồng.
- Lúc khởi động, `provider.warmup` nạp model, cho OCR đọc thử một trang tự vẽ và chạy thử các model đọc chữ. Trong lúc đó
  `/api/health` trả 503 nên Kubernetes chưa chuyển request nào vào pod; nạp quá 540 giây thì vẫn báo sẵn sàng.
- `deploy/k8s/trat-llm.yaml` chạy llama.cpp với Gemma 4 E2B cho `trat-form`, `trat-chat`: initContainer tải tệp GGUF
  từ Hugging Face vào ổ tạm của pod mỗi lần pod khởi động; chưa có PVC riêng cho tệp này. Bước ấy cũng tải adapter của `trat-chat`
  từ pod Trát: chờ tới ba phút, chưa được thì giữ bản tải lần trước.
  `deploy/llm/Dockerfile` là cách đóng model vào image, chưa dùng vì chưa đẩy được image này lên registry.
- `deploy/compose.yaml` chạy cùng image trên một máy Docker, gắn các thư mục đó bằng bind mount.
- `.gitlab-ci.yml`: merge request chỉ chạy bước kiểm tra; commit trên `main` thì build image bằng Docker của máy chủ
  build, push lên registry, rồi job deploy dùng ServiceAccount `trat-deployer` ghi Secret `trat-env` từ biến CI và đổi
  image của Deployment, chờ pod mới lên, hỏng thì quay về bản trước. Máy chủ, registry, namespace, kubeconfig đều là
  CI/CD variables, không ghi trong repo.
- `scripts/release.py --kube <namespace>` chép model và ghi `releases.json` trong pod bằng `kubectl exec`.

## Dữ liệu trên ổ (không có trong Git)

- `data/`, `datasets/`, `experiments/data/`, `experiments/lists/`, `out/`: các dataset (tệp .txt, mỗi dòng
  `<đường dẫn ảnh>\t<chữ>`) và ảnh của chúng.
- `model/`: mọi model, git-ignore. `model/paddlex/official_models/` chứa model PaddleOCR (`PP-OCRv6_small_det`, `PP-LCNet_x1_0_textline_ori`,
  `PP-DocLayout-M`), `model/vietocr/` chứa VietOCR gốc trong `base/` và các bản fine-tune, `model/signzone/` chứa các
  bản model tìm vùng ký. Chép thư mục `model/` sang máy
  khác là đủ model, máy đó không cần tải lại.
- `pages/public/`: PDF công khai dùng để thử, link nguồn ghi trong `pages/public/sources.txt`.
