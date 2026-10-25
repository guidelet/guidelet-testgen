# SSH tới Google Colab bằng Colab CLI

Project dùng `google-colab-cli` trong Ubuntu WSL. CLI nối OpenSSH tới runtime
qua WebSocket nên không cần mở cổng inbound, cài `sshd` trong notebook hoặc đi
vòng qua VPS `ktoxz`.

## Runtime hiện tại

- Session: `testgen`
- Accelerator: A100 High-RAM
- CLI: `/home/user/.venvs/colab-cli/bin/colab`
- SSH identity: `/home/user/.ssh/colab_testgen`

Xem trạng thái:

```powershell
wsl -d Ubuntu -- /home/user/.venvs/colab-cli/bin/colab --auth oauth2 status -s testgen
```

## Mở SSH shell

Từ thư mục project trên Windows:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/connect_colab.ps1
```

Runtime Colab là máy tạm thời. Khi Google thu hồi runtime, tạo lại bằng:

```powershell
wsl -d Ubuntu -- /home/user/.venvs/colab-cli/bin/colab --auth oauth2 new -s testgen --gpu A100 --high-mem
```

## Forward một cổng dịch vụ

Ví dụ, nếu TensorBoard đang nghe ở cổng `6006` trên Colab:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/start_colab_port_tunnel.ps1 -RemotePort 6006
```

Sau đó mở `http://127.0.0.1:6006`. Có thể chọn cổng Windows khác bằng
`-LocalPort`. Giữ cửa sổ script mở; `Ctrl+C` đóng tunnel.

## Fine-tune

Workspace đã được stage ở `/content/testgen`. Không ghi `HF_TOKEN` vào source,
command line hoặc log. Đăng nhập Hugging Face trong SSH shell bằng `hf auth
login`, rồi chạy profile trước khi chạy QLoRA đầy đủ.

Khi hoàn tất, tải `final_adapter/`, `run_config.json` và `final_metrics.json` về
máy, sau đó dừng runtime để không tiếp tục tiêu compute units:

```powershell
wsl -d Ubuntu -- /home/user/.venvs/colab-cli/bin/colab --auth oauth2 stop -s testgen
```
