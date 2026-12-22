# Công cụ

| Script | Chức năng |
|:--|:--|
| [demo.py](demo.py) | Demo một lệnh: FIPS-197, firmware, tiêm lỗi trực tiếp |
| [gates/](gates/) | Gate 1, 2, 2B, 3, Gate 5, quét flip-flop, demo lỗi (chạy trong WSL) |
| [guards/run_guards.py](guards/run_guards.py) | Kiểm quy trình; `--affected` liệt kê gate cần chạy lại |
| [run_vivado_ppa.py](run_vivado_ppa.py), [ppa_aes_table.py](ppa_aes_table.py) | Chạy Vivado và lập bảng PPA |
| [fmeda_iso26262.py](fmeda_iso26262.py) | Chỉ số lỗi từ Gate 5 |
| [fmeda_postroute.py](fmeda_postroute.py) | FMEDA theo diện tích post-route |
| [mutate_rtl.py](mutate_rtl.py) | Mutation testing |
| [check_corner_matrix.py](check_corner_matrix.py) | Độ phủ ca góc |
| [linting/run_full_linter.py](linting/run_full_linter.py) | Kiểm cú pháp và elaboration bằng PySlang |

Test của các script này:

```powershell
python -m pytest tools
```
