# Firmware RV32I

| Tệp | Chức năng |
|:--|:--|
| [src/aes256_bench.c](src/aes256_bench.c) | Đo chu kỳ AES phần cứng và phần mềm, một khối và 16 khối |
| [src/aes256_hw.c](src/aes256_hw.c) | Driver MMIO của `aes256_axi` |
| [src/aes256_sw.c](src/aes256_sw.c) | AES-256 thuần C để đối chứng |
| [src/crt0.S](src/crt0.S), [src/link.ld](src/link.ld) | Khởi động và bố trí bộ nhớ: IMEM 16 KB, DMEM 4 KB |
| [build_bench.py](build_bench.py) | Biên dịch `-O2`, kiểm kích thước và tập lệnh, sinh hex vào `sim_build/phase3/` |

```powershell
python sw/build_bench.py
```

Hex được Gate 2B nạp để mô phỏng và được Vivado nạp vào BRAM khi tổng hợp.
