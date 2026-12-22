# Tổng hợp trên Zynq-7020 (Vivado 2026.1)

| Tệp | Chức năng |
|:--|:--|
| [constraints/top_module_axi.xdc](constraints/top_module_axi.xdc) | Ràng buộc mức SoC, chu kỳ 10 ns |
| [scripts/timing_gate.tcl](scripts/timing_gate.tcl) | Luồng out-of-context tới post-route; fail khi WNS hoặc WHS âm |
| [scripts/create_vivado_project.tcl](scripts/create_vivado_project.tcl) | Tạo dự án GUI cho một `CFG_MODE` |

Chạy qua script Python để có kiểm tra đầu vào và log:

```powershell
python tools/run_vivado_ppa.py --tags soc_cfg0 soc_cfg1 soc_cfg2 ip_cfg0 ip_cfg1 ip_cfg2 --jobs 2
```

```powershell
python tools/ppa_aes_table.py
```

Báo cáo gốc nằm ở `synth/fpga_reports/aes/`, bảng tổng hợp ở `reports/phase5/ppa_table.md`; cả hai chỉ lưu cục bộ.
