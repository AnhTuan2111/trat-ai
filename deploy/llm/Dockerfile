# Image cho tác vụ trat-form: llama.cpp bản chính thức, cộng tệp GGUF của model đóng sẵn vào trong.
#
# Model nằm trong image chứ không nằm trên ổ đĩa riêng, vì quota storage của namespace đã dùng hết cho PVC trat-data.
# Đổi lại, pod khởi động là có model ngay, không tải gì từ mạng.
#
# Tag nằm trong chính repo image của Trát, mở đầu bằng "llm-", vì tài khoản đẩy image chỉ được đẩy vào repo đã có
# trên registry, không tạo được repo mới.
#
# Build (tệp GGUF phải nằm cạnh Dockerfile này) rồi đẩy lên:
#   docker build -f Dockerfile -t <registry>/<project>/trat:llm-gemma-4-e2b-q4km .
#   docker push <registry>/<project>/trat:llm-gemma-4-e2b-q4km
FROM ghcr.io/ggml-org/llama.cpp:server

COPY gemma-4-e2b-it-Q4_K_M.gguf /models/gemma-4-e2b-it-Q4_K_M.gguf

# image gốc đã đặt entrypoint là llama-server; tham số model, port, thread đặt ở Deployment (deploy/k8s/trat-llm.yaml)
