# xaga-vendor-port-aristotle

基于 **Xiaomi 13T (`aristotle`, MT6895, VNDK `202504`)** 重构 **Redmi Note 11T Pro / Pro+ (`xaga` / `xagapro` / `xagain` / `xagaproin`, MT6895)** 新版 `vendor` + `odm` 分区，并配套 **Linux 7.3 ACK (`7.3.0-4k-ArcaneKernel`)** 双 ABI 内核模块补丁与构建/打包脚本。

> 本仓库保存重构工程的脚本、内核驱动补丁、审计报告与构建产物校验清单；大体积分区镜像（`.img` / `.zip`）、内核 `.ko` 产物及调试日志均已通过 `.gitignore` 忽略。

---

## 目录结构

| 路径 | 说明 |
| --- | --- |
| `patches/xaga_73_hyperos4_modules.patch` | 7.3 ACK 内核双 ABI 驱动补丁（同时兼容 xaga 原生主系统与 13T 新版 Vendor） |
| `scripts/build_13t_vendor_odm.sh` | 从 Xiaomi 13T `vendor`/`odm` 与 xaga 固件/TEE/驱动/校准数据构建新版 `vendor.img` & `odm.img` |
| `scripts/wsl_build_k73_modules.sh` | 在 WSL 中增量编译并校验 7.3 ACK 内核 `.ko` 模块（vermagic / CRC / `depends` 完整性校验） |
| `scripts/repack_kernel_images.sh` | 重新打包 `vendor_dlkm` / `vendor_boot` 镜像（含 `fsck.erofs` 与 SELinux xattr 校验） |
| `scripts/patch_vendor_boot_nomiext.py` | 移除 `vendor_boot` first-stage ramdisk 中的 `mi_ext` fstab 挂载 |
| `scripts/patch_boot_arcanekernel.py` | 修改内核版本标识（`7.3.0-4k-ArcaneKernel`）及打包工具 |
| `scripts/build_dsu_from_dna.sh` / `scripts/zip64store.c` | 面向 DSU 侧载的平铺 STORE ZIP64 多分区打包工具 |
| `PHASE0_AUDIT_REPORT.md` | 13T (`aristotle`) 与 xaga 硬件/HAL/TEE/驱动差异审计报告 |
| `out/ko/SHA256SUMS.txt` | 当前已编译内核模块的 SHA-256 校验清单 |
| `out/release_vendor_odm/README.txt` | 已验证 `vendor.img` & `odm.img`（v9）构建说明与校验清单 |

---

## 核心改动与适配内容

### 1. Vendor / ODM 重构 (`aristotle` → `xaga`)
- **4-SKU 设备身份适配**：支持 `xaga` / `xagapro` / `xagain` / `xagaproin`，`ro.vendor.api_level=202504`。
- **Beanpod / Microtrust iSEE TEE 替换**：将 13T 的 MiTEE 整体替换为 xaga 原生 Beanpod iSEE TEE（22 个 TA、KeyMint 1.0、Gatekeeper 1.0、Widevine 1.4、Soter 1.0、THH 2.0、`fidoca_isee`、`mlipayd_isee@1.1`、`mtd_isee@1.3`、`mrmd_isee`）。
- **侧边指纹**：适配 FPC1022（AIDL V4 `mfp-daemon` 补丁 + `fingerprint.fpc_isee.so`）。
- **显示 / 音频 / 震动 / 通信 / 充电**：
  - LCD 显示（关闭 AFBC、13T schema `dsi_l16_*_mi.xml` + `CcorrBaseCoef=2048` + 28 组 TAB 分隔 `miLut_0..27.txt`、`pq_aidl` 补丁）；
  - NXP TFA9874 SmartPA 音频栈 + `sound_trigger.primary.default.so` 修复；
  - AW8697 马达接入 `IVibrator/default` + Haptic 2.0；
  - NXP SN110T NFC、`conninfra_loader`、xaga 原厂 `batterysecret`（67W 快充；`xagapro` 120W 需替换为 `xagapro` 原厂 `batterysecret`）。
- **USB Gadget / MTP & 互传**：修复 USB Gadget AIDL HAL 权限与 `configfs`/`functionfs` SELinux 规则。
- **相机 SELinux & 依赖库**：为 MiAlgoEngine / 相机插件传递依赖库补齐 `same_process_hal_file` 标签及 `cameraserver` / `platform_app` SELinux 规则。

### 2. 7.3 ACK 内核双 ABI 模块补丁 (`patches/xaga_73_hyperos4_modules.patch`)
全部采用**双 ABI 兼容设计**（不破坏 xaga 原生系统，同时支持 13T 新版 Vendor）：
- `mediatek-drm.ko`：CCORR 13-bit 与 PQ 代理兼容；
- `hf_manager.ko` / `audio_ipi.ko` / `i2c-mt65xx.ko` / `mali_kbase_mt6895.ko` / `wlan_drv_gen4m_6895.ko`：传感器、音频、GPU、Wi-Fi P2P/互传兼容修复；
- `imgsensor.ko`：双 ABI 兼容修复 13T HAL 与 7.3 内核 `pclk = 0` 黑屏问题；
- `mtk_hcp.ko`：修复 `camerahalserver` 重启后 `Sequence mismatch` 死锁；
- `mtk_imgsys_v4l2.ko`：映射 13T MFNR `group_id >= 10`（消除 `imgsys_13t_drop`）；
- `mtk-cam-isp.ko`：13T camsys resource v2 结构体兼容；
- `apusys.ko`：双 ABI 适配 13T `APU_MDW_IOCTL_MEM`（48B）与 `APU_MDW_IOCTL_CMD`（240B / 96B subcmd / 44B exec_info），解决 `memAlloc fail(Bad address)` 与 `libneuron_adapter_mgvi.so` 闪退。

---

## 当前进度（截至 v20）

### 已验证正常
- [x] 系统稳定开机、桌面与基础硬件（显示、触控、Wi-Fi、音频、震动、指纹、充电、Beanpod TEE）
- [x] USB MTP 文件传输
- [x] 小米互传（Wi-Fi P2P 不再崩溃重启）
- [x] 相机主摄预览（已修复 `pclk = 0` 黑屏、`mtk_hcp` 重启死锁、`apusys` `memAlloc` 失败导致的 `libneuron_adapter_mgvi.so` 闪退，拍照预览可稳定运行）

### 已定位待修复（下一阶段 v21）
- [ ] **录像预览卡死（`camsys_raw_compose failed`）**：录像模式下 `yuvo-1` 启用 `UFBC_YUV_P010`（`MTKCAM_IPI_IMG_FMT = 64`），13T `libccd.so` (`raw_branch`) 误判为 RGB 格式报错 `For RGB format, yuvo_r2 should not be enabled`。待拉取 `libccd.so` 核对枚举偏移并在 `mtk-cam-isp.ko` 做双 ABI 映射。
- [ ] **退出录像时 `camerahalserver` 闪退（`HybridIS_V5`）**：13T `HybridIS_Plugin` 硬编码机型码 `"M12A"` 匹配 xaga 镜头失败，析构时在 `libHISCppAlgos.so` 触发 `SIGSEGV`；已在反汇编中确认 `vendor.debug.tpi.s.eis.onoff=0` 可干净跳过。
- [ ] **APU RV 指令返回 `-121`（`-EREMOTEIO`）及 MVPU 校验失败**：`apusys/midware/2.0/rv/mdw_rv_cmd.c` 计算 `rc->cb` 长度时需使用 xaga 固件期望的 `32 + N * 32` 字节而非 13T 的 `32 + N * 44`；另需核对 `[MVPU][Sec] copy sec_chk_addr fail` 对应的结构体偏移。
- [ ] **拍照后 MFNR 处理闭环验证**：待 v21 修复 APU `-121` 后实测拍照保存与相册查看。
- [ ] **多摄逻辑映射优化**：排查 `wide camera is lost` / 5x 变焦档位相关配置。
