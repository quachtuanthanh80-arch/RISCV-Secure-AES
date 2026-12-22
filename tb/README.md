# Testbench

| Đường dẫn | Nội dung | Chạy bằng |
|:--|:--|:--|
| [verilator/](verilator/) | Vector FIPS-197, AXI âm tính, benchmark firmware, tiêm lỗi | `tools/gates/` |
| [cocotb/](cocotb/) | Hazard unit, branch, regfile, bridge, crossbar, tập lệnh, tích hợp SoC | `run_tests.py` trong từng thư mục |
| [e2e/](e2e/run_e2e_tests.py) | 11 bộ test CPU, bus, reset trên `top_module_axi` | `python tb/e2e/run_e2e_tests.py` |
| [redteam/](redteam/run_redteam.py) | Fuzz CPU và các lỗi đang mở | `python tb/redteam/run_redteam.py` |
| [corner_cases/matrix.yaml](corner_cases/matrix.yaml) | Ca góc và test phủ từng ca | `python tools/check_corner_matrix.py` |

Chạy tất cả:

```powershell
python run_all_tests.py
```

Test trên `top_module_axi` phải đặt `test_mode = 0`; nếu không, reset có giá trị X.
