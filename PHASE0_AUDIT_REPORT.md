# 阶段 0 深度审计报告：xaga（7.3 ACK）+ 13T（aristotle）Vendor/ODM + 17T Pro（warhol）HyperOS 4

> 审计日期：2026-12-19 | 本阶段仅提取 13T `vendor.img`/`odm.img` 至手机 `/data/local/tmp/xaga_vendor_work/src_13t/` 并只读挂载校验，**未刷写任何设备分区、未重启设备**。

---

## 一、源镜像核实结果

| 分区 / 组件 | 来源 | 大小 / 格式 | 核实关键信息 |
|---|---|---|---|
| `system.img` | `warhol` (`OS4.0.6.0.XPSCNXM`) | 914 MiB EROFS | Android 17 / SDK 37，SELinux mapping 含 `31.0~34.0`、`202404`、`202504`、`202604`；VINTF 支持 `7/8/202404/202504/202604` |
| `system_ext.img` | `warhol` (`OS4.0.6.0.XPSCNXM`) | 983 MiB EROFS | `Xiaomi/missi/missi:17/CP2A.260605.016/17OS4.0.261118...`，mapping 同上 |
| `product.img` | `warhol` (`OS4.0.6.0.XPSCNXM`) | 4.6 GiB EROFS | `Xiaomi/warhol/missi:17/CP2A.260605.016/OS4.0.6.0.XPSCNXM`，含 `/product/pangu/system` |
| `mi_ext.img` | `warhol` (`OS4.0.6.0.XPSCNXM`) | 163 MiB EROFS | 待合并后丢弃：含 `product/`、`system/`、`system_ext/`、`vendor/etc/cust_features/device_features.xml`、`etc/build.prop`（35 条属性） |
| `vendor.img` | `aristotle` (`OS3.0.302.0.WMFMIXM`) | 2.68 GiB EROFS | Android 16 / SDK 36，`plat_sepolicy_vers=202504`，VINTF `target-level="202504"`，`ro.board.platform=mt6895`，`ro.board.first_api_level=31`，`ro.board.api_level=31`（SHA-256 校验通过） |
| `odm.img` | `aristotle` (`OS3.0.302.0.WMFMIXM`) | 9.62 MiB EROFS | 含显示校准、指纹、NFC 配置、温控配置、MiTEE 服务与 `odm/etc/build.prop`（SHA-256 校验通过） |

---

## 二、重大利好（与 7.3 内核及 HyperOS 4 天然契合）

1. **Mali GPU 驱动与固件完全原生匹配**：
   - 13T `vendor/lib64/egl/libGLES_mali.so` 已是 **`Valhall r54p1-11eac0`**！
   - 13T `vendor/firmware/mali_csffw.bin` 的 SHA-256 为 `9f67b2c3e4886f8d3f51ceac5170d0731bd44cb7c9ae5b094081e95f4028c7f8`，**与 xaga 7.3 内核当前运行的 `r54p1` 固件逐字节完全一致**！
   - 13T `vendor/build.prop` 已原生内置完整的 `ro.vendor.arm.egl.configs.*` 与 `ro.vendor.arm.gralloc.afrc_*` 配置，**无需再外挂 `mali-r54-port` 覆盖**（仅需补建 `mali_csffw_reload.bin` 副本以防内核重载路径调用）。
2. **SELinux 策略与 `warhol`（Android 17）一次编过**：
   - 使用手机原生 `/system/bin/secilc` 实测编译 `warhol`（`plat_sepolicy` + `mapping/202504` + `system_ext` + `product`）+ 13T（`plat_pub_versioned` + `vendor_sepolicy` + `odm_sepolicy`），**`SECILC_EXIT=0` 零报错**！
3. **NFC 芯片完全同型号（NXP `SN110T`）**：
   - 13T `odm/etc/build.prop` 同样是 `ro.vendor.se.chip.model=SN110T`，且配备 Android 16 AIDL HAL（`android.hardware.nqnfc-service.nxp` / `INfc/default`），可直接配合 xaga 的 RF 配置使用，有望彻底解决当前旧 Vendor 下 `nqnfc_2_0_hal_service` 崩溃问题。
4. **Connsys 平台一致（`soc7_0` / `mt6635`）且全套现代 AIDL HAL**：
   - 13T 已提供 Composer 3.4 AIDL、Allocator V2、Audio AIDL、Bluetooth AIDL、GNSS AIDL、Power/Thermal AIDL、Radio AIDL V4、DisplayFeature AIDL、MiCharge AIDL、VibratorFeature AIDL，以及 `ro.vendor.mi_sf.144fps_duration_enable=true`。

---

## 三、阶段 0 捕获的关键陷阱与阶段 1 精确修改方案

### 1. Beanpod TEE / KeyMint / Keystore 移植与共享库闭环（最核心）

- **清除 13T MiTEE 全部组件**：
  - `vendor`: 移除 `android.hardware.security.keymint@4.0-service.mitee`、`android.hardware.gatekeeper-service.mitee`、`android.hardware.identity-service.mitee@5.0`、`tee-supplicant`、`miteelog`、`/vendor/mitee/`、`/vendor/apex/com.google.android.widevine.nonupdatable.apex` 及对应的 `.rc`、VINTF manifest、`android.hardware.identity_credential.mitee.xml`。
  - `odm`: 移除 `SoterProvisioningTool_mitee`、`mlipayd_mitee`、`mrmd_mitee`、`mtd_mitee`、`soterd`、`/odm/mitee/`、相关 `lib*_mitee.so` 及 `.rc`/manifest。
- **移植 xaga Beanpod TEE 全栈**：
  - `vendor`: `teei_daemon`、`bp_kmsetkey_ca`、`kmsetkey_isee`、`SoterProvisioningTool_isee`、`/vendor/thh/ta/*.ta`（22 个 TA）、`android.hardware.security.keymint@1.0-service.beanpod`、`android.hardware.gatekeeper@1.0-service`、`vendor.microtrust.hardware.{thh@2.0,soter@1.0,se@1.0}-service`、`vendor.mediatek.hardware.keymaster_attestation@1.1-service`、`android.hardware.drm@1.4-service.widevine`、`fidoca_isee`、`mlipayd_isee@1.1`、`mtd_isee@1.3`、`tidad_isee@1.1`、`vsimd_isee`、`IFAAService.apk`、`SoterService.apk` 及对应 `.rc`/VINTF manifest。
  - `odm`: `mrmd_isee`、`libmiriskmanager_isee.so`、`vendor.xiaomi.hardware.mrm-V1-ndk_platform.so`、`mrm_isee.rc`、`mrm.xml`。
- **ELF `DT_NEEDED` 依赖修复（本阶段捕获的关键坑！）**：
  - `keymint@1.0-service.beanpod` 与 xaga `libkeymint.so` 依赖 3 个 VNDK 31 时代的库：
    - `android.hardware.security.keymint-V1-ndk_platform.so`
    - `android.hardware.security.secureclock-V1-ndk_platform.so`
    - `android.hardware.security.sharedsecret-V1-ndk_platform.so`
  - 已在实机 `/apex/com.android.vndk.v31/lib64/` 定位到这三个库，阶段 1 将它们连同 xaga 匹配的 KeyMint 1.0 `libkeymint.so`、`libkeymaster_messages.so`、`libkeymaster_portable.so`、`lib_android_keymaster_keymint_utils.so`、`libpuresoftkeymasterdevice.so`、`libTEECommon.so`、`libteei_daemon_vfs.so`、`libthha.so`、`libthhclient.so`、`libimsg_log.so`、`wechat.beanpod.so`、`hw/gatekeeper.beanpod.so`、`hw/kmsetkey.beanpod.so`、`libwvhidl.so`、`libwvdrmengine.so`、`libtlcWidevineModularDrm.so` 一并打包进 `/vendor/lib64/`，并在打包前用 `readelf -d` 递归核验零缺失依赖。
- **Beanpod SELinux 规则合并**：
  - 将 xaga `vendor_sepolicy.cil`、`vendor_file_contexts`、`vendor_service_contexts`、`vendor_hwservice_contexts`、`vendor_property_contexts` 中的 Beanpod/Microtrust/iSEE/Widevine-HIDL 规则移植进 13T 策略文件（并删除 13T 过期的 `/odm/etc/selinux/precompiled_sepolicy*`），最终通过 `/system/bin/secilc` 对 `warhol` + 改后 `vendor/odm` 做**离线零报错编过验收**。

### 2. `vendor_boot` 与 `vendor` 的 `mi_ext` fstab 处理

- **实测确认**：当前 `vendor_boot_a`（`D:\XagaEvalTemp\out-73\vendor_boot.img`）的 `first_stage_ramdisk/fstab.mt6895`（及 `fstab.emmc`）里**确实包含** `mi_ext /mnt/vendor/mi_ext ... first_stage_mount` 及全部 `/mnt/vendor/mi_ext/*` overlay 条目。
- **按你的方案执行**：
  1. `vendor_boot` 侧：删除 `first_stage_ramdisk/fstab.mt6895`（及 `fstab.emmc`）中的 `mi_ext` 与 `/mnt/vendor/mi_ext/*` overlay 挂载项（保留 `/product/pangu/system/*` overlay），生成新版 `vendor_boot_nomiext.img`（待你确认后刷入 `vendor_boot_a`，原镜像已有备份）。
  2. 新版 `vendor` 侧：`/vendor/etc/fstab.mt6895` 同样移除 `mi_ext` 挂载及 `/mnt/vendor/mi_ext/*` overlay（保留 `/product/pangu/system/*` overlay），并确保 `userdata`/`metadata`/`protect_f/s`/`nvdata`/`nvcfg`/`persist`/`rescue` 挂载参数与 xaga 一致。
  3. `warhol` 分区合并：将 `/sdcard/DNA/DNA_HyperOS/mi_ext.img` 中的：
     - `product/*` + `etc/build.prop`（35 条属性）→ 合并进 `product.img`
     - `system/*` → 合并进 `system.img`
     - `system_ext/*` → 合并进 `system_ext.img`
     - `vendor/etc/cust_features/device_features.xml` → 合并进新版 `vendor.img`

### 3. `/vendor/firmware` 与硬件子系统适配

- **Firmware**：
  - 保留 13T 原生 `mali_csffw.bin`（已验证与 r54p1 一致）并补 `mali_csffw_reload.bin`。
  - 补入 xaga Novatek 触摸固件（`novatek_nt36672e_l16_*.bin`、`novatek_ts_fw01/02/mp01/02.bin`、`NT36xxx_MP_Setting_Criteria_*.csv`）。
  - 替换为 xaga 的 AW8697 震动固件与完整 `*_RTP.bin` 波形表。
  - 补入 xaga 的音频 SmartPA 固件 `tfa98xx.cnt`、`mono.cnt`（对比 13T `aw882xx_acf.bin`）。
  - Connsys `soc7_0` Wi-Fi/BT/FM 固件优先保留与 xaga 7.3 驱动匹配的 xaga 版本；CCU `lib3a.ccu` 替换为 xaga 版本以匹配物理 `ccu_a` 分区。
- **Connsys 模块加载（阶段 0 捕获的关键坑！）**：
  - 13T 的 `init.wlan_drv.rc` / `init.connfem.rc` 不再通过 `insmod` 加载模块，且 `init.bt_drv.rc` 依赖 `ro.vendor.bt.connac3=no`。
  - 阶段 1 将把 xaga 的 `init.conninfra.rc`、`init.connfem.rc`、`init.wlan_drv.rc`、`init.bt_drv.rc`、`init.fmradio_drv.rc`、`init.gps_*.rc` 及连接类 `ro.vendor.{wlan,bt,fm,gps}.*` 属性与 `vendor_property_contexts` 合并进新版 Vendor，保障与当前 7.3 `vendor_dlkm` 无缝衔接。
- **ODM 与 Vendor 硬件属性修正（LCD / 1080×2460 / 侧边指纹 / 温控 / NFC）**：
  - 修正 13T `odm/etc/build.prop` 中的 OLED/1220×2712/光学 FOD 参数：改为 `ro.vendor.display.type=lcd`、`vendor.display.default_resolution=1080,2460`、`ro.vendor.cabc.enable=true`、`ro.vendor.localhbm.enable=false`、`ro.vendor.mtk_aod_support=0`、`ro.hardware.fp.sideCap=true`、xaga 的 `haptic` sys_path。
  - 补入 xaga `dsi_l16_36_02_0b_dsc_vdo_mi.xml` / `dsi_l16_42_02_0a_dsc_vdo_mi.xml` 显示配置、`thermal-l16u-*.conf` 温控配置、`libnfc-nxp*.conf`（SN110T RF 参数）。
  - 指纹：移除 13T 屏下光学 `goodix_sz_aristotle.apk` 与 `odm/bin/hw/mfp-daemon`（FOD AIDL），第一轮先保证不阻塞开机，随即移植 xaga 侧边指纹 HAL（`mfp-daemon` + `fingerprint.fpc_isee.so` + `fingerprint.goodix.so` + `fod.xml`）。
  - 相机与音频：第一轮（Bring-up）先保证 `camerahalserver` 与 `audio.service-aidl.mediatek` 不引起启动循环；进桌面后在阶段 2 专项适配 xaga 的 TFA98xx 音频参数与 GW1/OV16A1/S5K4H7 相机传感器栈。

### 4. 设备指纹与多 SKU 配置（`xaga` / `xagapro` / `xagain` / `xagaproin`）

- `/vendor/build.prop` 与 `/vendor/{xaga,xagapro,xagain,xagaproin}_build.prop`：
  - 移除 `aristotle_build.prop`，写入 `import /vendor/${ro.boot.product.hardware.sku}_build.prop`；
  - 将 `ro.product.vendor.*`、`ro.vendor.build.fingerprint`、`ro.product.board`、`ro.product.first_api_level=31` 全部改写为 xaga 对应四 SKU（保留 Android 16 / `BP2A.250605.031.A3` / `OS3.0.302.0.WMFMIXM` 或统一 xaga 指纹格式，支持 4 SKU 自动切换）。
- `/odm/etc/build.prop` 与 `/odm/etc/{xaga,xagapro,xagain,xagaproin}_build.prop`：
  - 移除 `aristotle_build.prop`，保留 `import /odm/etc/${ro.boot.product.hardware.sku}_build.prop`，同步更新 `ro.product.*_for_attestation` 与四 SKU 设备信息（`22041216C` / `22041216UC` / `22041216I` / `22041216UI`）。

---

## 四、阶段 1 产出与测试流程

1. 手机端（`/data/local/tmp/xaga_vendor_work/`）通过可复现脚本构建并离线校验全部 5 个 EROFS 镜像：
   - `system.img`、`system_ext.img`、`product.img`（均来自 `warhol` 并已完成 `mi_ext` 合并）
   - `vendor.img`、`odm.img`（基于 13T 重构，已完成 Beanpod TEE、firmware、fstab、四 SKU、SELinux `secilc` 编过校验）
2. 在手机端直接打包为**无子目录、纯存储（STORE `-0` 无压缩）ZIP64 `.zip`**（预计约 **9.2 GB**，放至 `/sdcard/Download/xaga_warhol_13t_dsu.zip`）。
3. 生成移除 `mi_ext` 一阶段挂载的 `vendor_boot_nomiext.img`（保留原厂 `out-73/vendor_boot.img` 备份随时回滚）。
4. 刷入 `vendor_boot_nomiext.img` 后，通过 DSU Sideloader 侧载测试 5 分区 `.zip`，验证首次开机、解密、显示/触摸、ADB 与核心 HAL 状态。
