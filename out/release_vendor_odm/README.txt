xaga / xagapro / xagain / xagaproin (MT6895) - HyperOS 4 Vendor & ODM (v9)
==========================================================================
Base: Xiaomi 13T (aristotle, OS3.0.302.0.WMFMIXM, VNDK 202504) rebuilt for xaga
Target: Redmi Note 11T Pro / Pro+ (xaga / xagapro / xagain / xagaproin)
Format: EROFS (lz4hc,9), verified with fsck.erofs & offline secilc (EXIT=0)

Contents & SHA-256:
  vendor.img  2,794,139,648 bytes  6c25544041779f1b8dbbc077453e79de877fe2080e9d7ec7826c565d9374319e
  odm.img        16,953,344 bytes  8206f29a8117ddeeb3452db8c17e961e2e6ea0218e645b12965c732b5a76a75d

Key Features Integrated:
  - 4-SKU device identity (xaga / xagapro / xagain / xagaproin), ro.vendor.api_level=202504
  - Beanpod/Microtrust iSEE TEE + 22 TAs + KeyMint 1.0 + Gatekeeper 1.0 + Widevine 1.4
    + Soter 1.0 + THH 2.0 + fidoca_isee + mlipayd_isee@1.1 + mtd_isee@1.3 + mrmd_isee
  - Side FPC1022 fingerprint (AIDL V4 mfp-daemon patched + fingerprint.fpc_isee.so)
  - MT6895 ISP7 camera stack + libcam.halsensor.so ioctl patches + xaga tuning_DB
    + v9: 438 MiAlgoEngine/camera plugin/transitive vendor libs labeled same_process_hal_file
    + v9: cameraserver->hal_misys_vendor_client & platform_app->hal_mtk_power_client SELinux rules
  - v9: USB Gadget AIDL HAL (user root + os_desc + functionfs/configfs SELinux) for MTP transfer
  - NXP TFA9874 SmartPA audio stack + sound_trigger.primary.default.so /dev/vow stack-fix
  - AW8697 haptics -> IVibrator/default + Haptic 2.0 (sys.haptic.version=2.0)
  - LCD display (AFBC off, 13T-schema dsi_l16_*_mi.xml w/ CcorrBaseCoef=2048,
    28 TAB-delimited miLut_0..27.txt, pq_aidl PQ_73 usleep patch)
  - xaga stock batterysecret (67W private fast charge), conninfra_loader, NXP SN110T NFC
  - No mi_ext mount in vendor fstab (merged into system/product/vendor)

Important Prerequisites on Target Device:
  1. Kernel (ACK 7.3):
     - vendor_boot must NOT mount host mi_ext (remove mi_ext from first_stage_ramdisk/fstab.*)
     - Requires HyperOS 4 patched kernel modules (mediatek-drm.ko w/ CCORR 13-bit & PQ proxy,
       hf_manager.ko, audio_ipi.ko, mali_kbase_mt6895.ko, imgsensor.ko, mtk-cam-isp.ko,
       i2c-mt65xx.ko, wlan_drv_gen4m_6895.ko)
  2. System (Android 17 / HyperOS 4):
     - system_ext/etc/vintf/manifest.xml MUST remove ` max-level="8"` on
       android.hidl.manager & android.hidl.token (keeps hwservicemanager alive for Beanpod HIDL HALs)
     - Recommended product overrides: remove /product/etc/pipeline_infos, add xaga device_features
       XMLs + IFAAService/SoterService APKs + LCD/Vulkan/Haptic 2.0 props
  3. Note for xagapro (120W):
     - Included /vendor/bin/batterysecret is from xaga (67W); xagapro users need xagapro stock batterysecret for 120W.

Flash Commands (in fastbootd, after `fastboot reboot fastboot`):
  fastboot flash vendor vendor.img
  fastboot flash odm odm.img
