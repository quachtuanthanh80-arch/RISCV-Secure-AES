# Software Stack & Assembly Firmware

Thư mục chứa mã nguồn phần mềm, driver điều khiển phần cứng qua MMIO, chương trình kiểm thử inference mạng nơ-ron Edge AI, và trình xử lý ngắt/bẫy Machine-Mode cho kiến trúc RISC-V RV32I.

## Danh mục File

| Tên File | Ngôn ngữ | Chức năng |
| :--- | :--- | :--- |
| [`src/neural_inference.c`](src/neural_inference.c) | C (Bare-Metal) | Firmware thực thi trọn vẹn mô hình MLP Digits (64-16-10): tính toán tích vô hướng tăng tốc bởi Secure MAC, cơ chế polling kiểm tra cờ `valid`/`fault`, tự động khôi phục và thử lại khi tiêm lỗi, lưu kết quả tại vùng Mailbox RAM an toàn (`0x0000_0100`). |
| [`src/fully_connected_layer.c`](src/fully_connected_layer.c) | C (Embedded Driver) | Driver C điều khiển bộ tăng tốc Secure MAC cho lớp Fully Connected: hỗ trợ toán hạng có dấu INT8 (`int8_t`), tích lũy 32-bit có dấu (`int32_t`), đọc thanh ghi `MAC_OUT_REG` (`0x10`), và vòng lặp thử lại bước MAC cục bộ lên tới $N_{retry}$ lần kết hợp xóa cờ lỗi W1C. |
| [`src/trap_handler.s`](src/trap_handler.s) | RISC-V Assembly (RV32I) | Bẫy lỗi Machine-Mode (Machine-Mode Trap Vector & ISR): khởi tạo CSR `mtvec`, kích hoạt ngắt ngoài `mie.MEIE` và ngắt toàn cục `mstatus.MIE`, lưu trữ ngữ cảnh thanh ghi, giải mã nguyên nhân ngắt qua `mcause` (`0x8000_000B`), xử lý ngắt lỗi MAC (xóa cờ dính W1C), cập nhật telemetry và phục hồi an toàn bằng `mret`. |
| [`src/mac_program.s`](src/mac_program.s) | RISC-V Assembly (RV32I) | Chương trình Assembly mẫu: khởi tạo thanh ghi, nạp giá trị $A=10, B=5, C=100$, ghi vào địa chỉ MMIO `0x8000_0000..0x8000_000C`, đợi cờ `valid`, đọc kết quả $150$ và lưu vào RAM `0x0000_0040`. |
| [`src/model_weights.h`](src/model_weights.h) | C Header | Tập trọng số và độ lệch lượng tử hóa INT8/INT16 cho mạng nơ-ron MLP Digits (tạo tự động từ `train_and_quantize_mlp.py`). |
| [`bin/mac_program.hex`](bin/mac_program.hex) | Verilog Hex (Mem format) | File mã máy hex (256-word format) được nạp trực tiếp vào [`rtl/cpu/imem.sv`](../rtl/cpu/imem.sv) khi mô phỏng SoC. |

---

## Bản đồ Thanh ghi MMIO (Hardware MMIO Offsets)

Bộ tăng tốc Secure MAC được ánh xạ tại địa chỉ cơ sở `0x8000_0000` (Base Address):

```c
#define MAC_BASE        0x80000000U
#define MAC_A_REG       ((volatile int32_t *)(MAC_BASE + 0x00))  // Toán hạng A (Signed INT8, mở rộng 32-bit)
#define MAC_B_REG       ((volatile int32_t *)(MAC_BASE + 0x04))  // Toán hạng B (Signed INT8, mở rộng 32-bit)
#define MAC_C_REG       ((volatile int32_t *)(MAC_BASE + 0x08))  // Toán hạng C (Signed INT32, giá trị tích lũy ban đầu)
#define MAC_START_REG   ((volatile uint32_t *)(MAC_BASE + 0x0C)) // Điều khiển: bit 0 = start pulse, bit 4 = fault clear
#define MAC_OUT_REG     ((volatile int32_t *)(MAC_BASE + 0x10))  // Kết quả ra (Signed INT32; giữ giá trị rollback khi có lỗi)
#define MAC_STATUS_REG  ((volatile uint32_t *)(MAC_BASE + 0x14)) // Trạng thái: bit 0 = fault (W1C), bit 1 = valid, bit 2 = rollback
```

### Chi tiết Thanh ghi Trạng thái (`MAC_STATUS_REG` - `0x14`):
- **Bit 0 (`fault`)**: Bật lên 1 khi bộ dò Modulo-3 CED hoặc EWMA phát hiện lỗi toán tử/dị thường biên độ. Ghi 1 vào bit này để xóa cờ lỗi dính (Write-1-to-Clear).
- **Bit 1 (`valid`)**: Bật lên 1 khi phép toán MAC hoàn thành và ngõ ra sẵn sàng tại `MAC_OUT_REG`.
- **Bit 2 (`rollback`)**: Bật lên 1 khi cơ chế khôi phục 1 chu kỳ kích hoạt, đảo ngược ngõ ra về trạng thái trạm kiểm tra an toàn (`shadow_accumulator`).

---

## Cơ chế Xử lý Bẫy và Ngắt (Trap & Interrupt Architecture)

### 1. Phân vùng Bộ nhớ và Tránh Xung đột Mailbox
- **`CSR_MTVEC`**: Địa chỉ vector bẫy mặc định của CPU sau Reset là `0x0000_0040`.
- **Mailbox Data Memory (`RESULT_BASE`)**: Đã được tái định vị từ `0x0000_0020` lên **`0x0000_0100`** (offset byte 256 trong RAM). Nhờ đó, mảng kết quả 11 phần tử (`0x100` đến `0x128`) không còn ghi đè lên vector bảng ngắt tại `0x0000_0040` (vốn trùng với vị trí mảng chỉ số 8 trước đây).

### 2. Trình phục vụ ngắt phần cứng (`trap_handler.s`)
- **Khởi tạo**: Gọi `trap_init()` để thiết lập `mtvec`, cấu hình bit 11 trong `mie` (Machine External Interrupt Enable) và bit 3 trong `mstatus` (Global Interrupt Enable).
- **Phản hồi lỗi**: Khi Secure MAC kích hoạt tín hiệu `irq` do phát hiện lỗi tiêm bit-flip (SEU/MBU), CPU tự động chuyển hướng đến `trap_entry`:
  1. Bảo lưu các thanh ghi `ra`, `t0-t4`, `a0-a1` trên ngăn xếp.
  2. Đọc `mcause` để xác thực mã `0x8000_000B` (External IRQ).
  3. Ghi `1` vào `MAC_STATUS_REG[0]` để xóa cờ lỗi dính và hạ đường `irq` về `0`.
  4. Tăng biến đếm chẩn đoán lỗi phần cứng `trap_fault_count`.
  5. Khôi phục ngữ cảnh và thực hiện lệnh `mret` quay lại vị trí lệnh ngắt trong `mepc`.
