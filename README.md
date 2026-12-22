# riscv-secure-aes

SoC gồm lõi RISC-V RV32I 5 tầng pipeline và bộ tăng tốc AES-256 có phát hiện lỗi, nối qua AMBA AXI4-Lite.
FPGA mục tiêu: Zynq-7020 (`xc7z020clg400-1`), 100 MHz, Vivado 2026.1.

## Kiến trúc

```
 riscv_cpu ──► cpu_to_axi_master ──► axi_interconnect_1m2s ──┬─► dmem_axi    0x0000_0000 (4 KB)
    ▲  │                                                     └─► aes256_axi  0x8000_0000
    │  └─ imem (16 KB BRAM)                                           │
    └──────────────────────────── irq ────────────────────────────────┘
```

Reset ngoài đi qua `rst_glitch_filter`. Địa chỉ ngoài hai vùng trên trả `DECERR`.

| `CFG_MODE` | Tên | Bảo vệ |
|:-:|:--|:--|
| 0 | `baseline_aes` | Không |
| 1 | `hardened_aes` | Parity từng byte, FSM và `round_cnt` hai đường, retry một lần rồi zeroize, self-test |
| 2 | `dmr_aes` | Hai lõi AES chạy song song và so sánh; phần FSM, retry, zeroize, self-test như trên |

Lõi AES mã hóa một khối trong 16 chu kỳ, không phụ thuộc dữ liệu. Đặc tả đầy đủ: `docs/arch_spec.md` (lưu cục bộ).

### Thanh ghi AES (gốc `0x8000_0000`)

| Offset | Tên | Truy cập | Ý nghĩa |
|:--|:--|:-:|:--|
| `0x00`–`0x1C` | `KEY0`–`KEY7` | WO | Khóa 256 bit, đọc luôn ra 0 |
| `0x20`–`0x2C` | `DIN0`–`DIN3` | WO | Bản rõ, đọc luôn ra 0 |
| `0x30`–`0x3C` | `DOUT0`–`DOUT3` | RO | Bản mã; bằng 0 khi chưa xong hoặc có lỗi |
| `0x40` | `CTRL` | R/W | `[0]` START, `[1]` SELF_TEST, `[2]` SW_ZEROIZE, `[3]` IRQ_EN, `[4]` RETRY_EN |
| `0x44` | `STATUS` | RO | `[0]` BUSY, `[1]` DONE, `[2]` RETRY_OCCURRED, `[3]` FAULT_ALERT, `[6]` ZEROIZED |
| `0x48` | `VERSION` | RO | `0xAE52_0100` |
| `0x4C` | `FI_CTRL` | R/W | Tiêm lỗi minh họa, chỉ có khi biên dịch với `-DENABLE_FI_DEMO` |

## Chạy nhanh

```powershell
python tools/demo.py
```

Lệnh này chạy vector NIST FIPS-197, so firmware phần cứng với phần mềm, rồi tiêm lỗi trực tiếp. Cài đặt và cách tái lập: [REPRODUCIBILITY.md](REPRODUCIBILITY.md).

## Kết quả

RTL ở commit `b193284`. Mọi số có log nguồn ghi trong `docs/verif_report.md` (lưu cục bộ).

| Phạm vi | CFG | LUT | FF | BRAM | DSP | WNS (ns) | WHS (ns) |
|:--|:-:|--:|--:|--:|--:|--:|--:|
| SoC `top_module_axi` | 0 | 5026 | 3164 | 4 | 0 | 0.218 | 0.123 |
| SoC `top_module_axi` | 1 | 5562 | 3313 | 4 | 0 | 0.207 | 0.132 |
| SoC `top_module_axi` | 2 | 7038 | 3846 | 4 | 0 | 0.034 | 0.144 |
| IP `aes256_axi` | 0 | 1600 | 1145 | 0 | 0 | 1.967 | 0.096 |
| IP `aes256_axi` | 1 | 2154 | 1293 | 0 | 0 | 0.458 | 0.150 |
| IP `aes256_axi` | 2 | 3623 | 1809 | 0 | 0 | 0.094 | 0.147 |

Vivado out-of-context tới post-route, ràng buộc 10 ns, một lượt mỗi cấu hình. Chưa đo trên board.

- **Tốc độ:** một khối AES-256 bằng phần cứng, tính cả nạp khóa và đọc kết quả qua bus, mất 199 chu kỳ; bản C trên RV32I (`-O2`) mất 7919 chu kỳ, tức nhanh hơn 39.79 lần.
- **Tiêm lỗi 1 bit, 10 khối của Gate 5:** không có bản mã sai nào thoát ra mà thiếu cờ ở CFG 1 và 2.
- **Formal:** 33/33 tác vụ SymbiYosys đạt.

## Giới hạn đã biết

- Khi quét **mọi** flip-flop, một số lỗi 1 bit ở thanh ghi AXI và điều khiển vẫn cho bản mã sai không có cờ, ở cả CFG 1 và 2. Vì vậy chưa chứng minh được SPFM ≥ 99% cho toàn IP.
- CFG 1 không thấy hai bit lật trong cùng một byte. CFG 2 bắt được hai bit kề nhau trong 3000 lần thử trên 10 khối của Gate 5.
- CPU bỏ qua mã lỗi trên bus (`SLVERR`, `DECERR`), nên phần mềm không biết khi truy cập sai địa chỉ.
- CPU chưa trap `ECALL`, `EBREAK` và lệnh không hợp lệ; còn bốn lỗi CPU mở trong [known_failing.txt](tb/redteam/known_failing.txt).
- Chưa đánh giá kênh kề công suất hay điện từ.

## Thư mục

| Đường dẫn | Nội dung |
|:--|:--|
| [rtl/](rtl/) | RTL; danh sách tệp ở `rtl/filelists/` |
| [tb/](tb/README.md) | Testbench Verilator và cocotb |
| [formal/](formal/) | Cấu hình SymbiYosys và thuộc tính |
| [sw/](sw/README.md) | Firmware RV32I |
| [synth/](synth/README.md) | Ràng buộc và script Vivado |
| [tools/](tools/README.md) | Script chạy gate, FMEDA, PPA, demo |

Giấy phép: [LICENSE](LICENSE).
