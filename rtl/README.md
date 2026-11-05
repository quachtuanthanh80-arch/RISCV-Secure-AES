# RTL Design Guidelines & Compilation Notes (TOP-08, FLT-02)

## 1. Dialect & Language Standards
- Các file thiết kế phần cứng mang đuôi `.v` trong thư mục `rtl/` (bao gồm `top_module.v`, `top_module_axi.v`, `secure_mac.v`, ...) sử dụng các tính năng của SystemVerilog (như `logic`, `parameter int/bit`, `package`).
- **Bắt buộc:** Luôn biên dịch các file này ở chế độ SystemVerilog:
  - Khi dùng **Icarus Verilog**: truyền cờ `-g2012`.
  - Khi dùng **Vivado**: sử dụng `read_verilog -sv` trong TCL script.

## 2. Filelists & SVA Execution
- `rtl/filelists/synth.f`: Chứa toàn bộ các file RTL có thể tổng hợp, không chứa các module `*_sva.sv`. Dùng cho luồng tổng hợp phần cứng (Vivado synthesis) với cờ `-DSYNTHESIS`.
- `rtl/filelists/sim.f`: Bao gồm toàn bộ file từ `synth.f` cộng thêm các module SystemVerilog Assertions (`*_sva.sv`).
- Các khối SVA (`*_sva.sv`) chỉ chạy trong môi trường mô phỏng (`sim.f`), được bao bởi macro `ifndef SYNTHESIS`. Khi tổng hợp phần cứng (hoặc khi define `SYNTHESIS`), các khối SVA được tự động bỏ qua để đảm bảo tính tổng hợp (synthesizability).
