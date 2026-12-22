# Tái lập kết quả

Các lệnh chạy từ thư mục gốc của dự án, trên Windows có WSL Ubuntu. Log ghi vào `reports/`; thư mục này không nằm trong git.

## Công cụ đã dùng

| Công cụ | Phiên bản | Nơi chạy |
|:--|:--|:--|
| Vivado | 2026.1 | Windows |
| Python | 3.14 | Windows |
| cocotb / pyslang | 2.1.0 / 12.2.0 | Windows |
| Icarus Verilog | 12.0 | Windows |
| Verilator | 5.032 | WSL |
| SymbiYosys / Yosys / Z3 | 0.69 / 0.52 / 4.13.3 | WSL |

```powershell
python -m pip install -r requirements.txt
```

Firmware dùng bộ biên dịch RISC-V đi kèm Vivado. Các tệp Docker trong kho chưa được kiểm lại với luồng AES.

## Demo

```powershell
python tools/demo.py
```

## Toàn bộ kiểm thử

```powershell
python run_all_tests.py
```

Thêm `--skip-heavy` để bỏ formal và mutation.

## Từng gate

Gate 1, 2, 2B và 3 (build firmware trước):

```powershell
python sw/build_bench.py
```

```powershell
wsl -d Ubuntu -- bash /mnt/d/NCKH/tools/gates/run_phase3_gates.sh all
```

Gate 4, lần lượt với `cpu_to_axi_master`, `dmem_axi`, `aes256_axi`, `aes256_core`. Hai phần AES mất khoảng 30 phút khi chạy song song:

```powershell
wsl -d Ubuntu -- bash -c "cd /mnt/d/NCKH && python3 formal/run_formal.py --target aes256_core --log-dir reports/phase4"
```

Gate 5, tiêm lỗi:

```powershell
wsl -d Ubuntu -- bash /mnt/d/NCKH/tools/gates/run_gate5_fi.sh
```

Gate 6, PPA post-route cho sáu cấu hình. Script từ chối chạy khi `rtl/` hoặc `synth/` có thay đổi chưa commit:

```powershell
python tools/run_vivado_ppa.py --tags soc_cfg0 soc_cfg1 soc_cfg2 ip_cfg0 ip_cfg1 ip_cfg2 --jobs 2
```

```powershell
python tools/ppa_aes_table.py
```

FMEDA theo diện tích post-route, cần kết quả Gate 5 và PPA:

```powershell
wsl -d Ubuntu -- bash /mnt/d/NCKH/tools/gates/run_ff_sweep.sh
```

```powershell
python tools/fmeda_postroute.py
```

## Kiểm tra bổ sung

| Lệnh | Nội dung |
|:--|:--|
| `python tb/redteam/run_redteam.py` | Fuzz CPU so với mô hình tập lệnh, và các lỗi CPU đang mở |
| `python tb/e2e/run_e2e_tests.py` | 15 bộ test CPU, bus, reset trên toàn SoC |
| `python tools/mutate_rtl.py` | Mutation testing |
| `python tools/check_corner_matrix.py` | Độ phủ ca góc trong `tb/corner_cases/matrix.yaml` |

## Phạm vi so sánh

- Chỉ so ba `CFG_MODE` trong cùng phạm vi: SoC với SoC, IP với IP.
- Số Vivado là out-of-context post-route. Không so với kết quả chỉ tổng hợp, kết quả trên board hay ASIC, và không đổi LUT/FF sang kGE.
- Công suất là ước lượng vectorless.
