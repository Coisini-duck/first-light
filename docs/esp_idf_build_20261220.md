# ESP-IDF 真工具链构建记录（2026-12-20）

把 `scripts/emit_esp_idf.py --pins samples/esp32_demo/pins.json` 生成的工程，
用**真的 ESP-IDF** 跑通 `idf.py build`（之前只做过桩头文件 gcc 编译）。

## 环境（WSL Ubuntu-24.04，root）

| 项 | 值 |
|---|---|
| ESP-IDF | **v5.5.7**（`~/esp/esp-idf`，`esp-idf-v5.5.7.zip` 284,700,372 B，来自 `dl.espressif.cn` 镜像）|
| 工具 | `xtensa-esp-elf` / `esp32ulp-elf` / `openocd-esp32` / `xtensa-esp-elf-gdb` / `esp-rom-elfs`（`~/.espressif`，860 MB）|
| python env | `idf5.5_py3.12_env`（`PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple`）|
| ninja | 1.13.2（`pip install ninja`，IDF env 里）|
| target | esp32 |

## 怎么装的（网络受限时）

1. 本机 WSL 里 GitHub 走 `/etc/hosts` → `172.29.160.1`（Steam++ 加速），克隆 29 KB/s 太慢 →
   改用 **release zip**：`https://dl.espressif.cn/github_assets/espressif/esp-idf/releases/download/v5.5.7/esp-idf-v5.5.7.zip`（含全部子模块，272 MB）
2. `IDF_GITHUB_ASSETS=dl.espressif.cn/github_assets ./install.sh esp32`（工具走 ESP 中国镜像）
3. pip 默认源太慢 → `PIP_INDEX_URL=清华` 重跑 `install.sh`；再 `pip install ninja`

## 构建结果

```
idf.py set-target esp32
idf.py build
→ Project build complete.
first_light.bin binary size 0x292e0 bytes. Smallest app partition is 0x100000 bytes.
0xd6d20 bytes (84%) free.
```

- `build/first_light.bin` = **168,672 B**（`0x292e0`）
- `build/bootloader/bootloader.bin`、`build/partition_table/partition-table.bin` 齐
- 构建物在 `first-light/build/esp32_real/build/`（本地，不入库）

## 注意

- 样例 `samples/esp32_demo/pins.json` 里 `GPIO6 (FLASH_CS)` 占 SPI flash 脚 → 生成器已标
  「✗ 占用了 SPI flash 脚，生成的固件无法启动」并跳过；`GPIO12 (RELAY_EN)` 是 strapping 脚也跳过。
  所以「能编译过」不代表这个样例能在板上跑——上板实测仍未做（无 ESP32 开发板）。
- 已把 `source $HOME/esp/esp-idf/export.sh` 写进 WSL 的 `~/.profile`（`bash -lc` 生效）：`wsl -e bash -lc "idf.py --version"` → `ESP-IDF v5.5.7`。（`.bashrc` 对非交互 shell 会 early return，别只加在那儿。）
