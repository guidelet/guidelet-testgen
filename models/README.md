# Local model weights

Đặt model GGUF tải riêng trong thư mục con, ví dụ:

```text
models/testgen-gemma4/gemma-4-E4B-it-Q4_K_M.gguf
models/testgen-gemma4/testgen-e4b-lora-f16.gguf
```

Các file `*.gguf` không được commit vì có thể nặng nhiều GB. Repo mặc định dùng
Ollama theo cấu hình môi trường; model local chỉ cần thiết khi chạy llama.cpp
hoặc quy trình finetune/merge tương ứng.
