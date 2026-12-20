#!/system/bin/sh
set -eu
DNA=/data/DNA/DNA_HyperOS
WORK=/data/local/tmp/xaga_vendor_work
OUT="$WORK/out_img"
TMP="$WORK/tmp/dna_pack"
mkdir -p "$TMP"

echo "=== [1/5] VERIFY ALL 5 UNPACKED PARTITIONS IN $DNA ==="
if grep -q 'max-level="8"' "$DNA/system_ext/etc/vintf/manifest.xml"; then
  echo "ERROR: system_ext still has max-level=8!"
  exit 1
fi
echo "OK: system_ext has max-level=8 removed (Beanpod HIDL enabled)"

for f in \
  "$DNA/system/system/priv-app/SystemHelper/SystemHelper.apk" \
  "$DNA/system/system/priv-app/com.mobiletools.systemhelper/com.mobiletools.systemhelper.apk" \
  "$DNA/system/system/etc/permissions/privapp-permissions-system-miext.xml"; do
  [ -f "$f" ] || { echo "ERROR: missing mi_ext file in system: $f"; exit 1; }
done
echo "OK: system has mi_ext/system merged"

# Verify vendor has v10 USB + Mi Share + Camera MIVI 2.0 fixes
grep -q 'user root' "$DNA/vendor/etc/init/android.hardware.usb.gadget-aidl-service.mediatek.rc" || { echo "ERROR: vendor USB rc missing user root"; exit 1; }
grep -q 'libmialgoengine' "$DNA/vendor/etc/selinux/vendor_file_contexts" || { echo "ERROR: vendor missing libmialgoengine same_process_hal_file"; exit 1; }
grep -q 'hal_misys_vendor_client' "$DNA/vendor/etc/selinux/vendor_sepolicy.cil" || { echo "ERROR: vendor missing hal_misys_vendor_client"; exit 1; }
grep -q 'functionfs_202504' "$DNA/vendor/etc/selinux/vendor_sepolicy.cil" || { echo "ERROR: vendor missing mtk_hal_usb functionfs rule"; exit 1; }
grep -q '(typeattributeset hal_aidlbgservice (mtk_hal_camera))' "$DNA/vendor/etc/selinux/vendor_sepolicy.cil" || { echo "ERROR: vendor missing mtk_hal_camera hal_aidlbgservice"; exit 1; }
grep -q '^p2p_no_group_iface=1$' "$DNA/vendor/etc/wifi/p2p_supplicant_overlay.conf" || { echo "ERROR: vendor missing p2p_no_group_iface=1"; exit 1; }
if grep -q '^persist\.vendor\.camera\.mivi\.version=2$' "$DNA/vendor/build.prop"; then
  echo "ERROR: vendor still has persist.vendor.camera.mivi.version=2 (forces Qcom MIVI2 instead of MTK MIVI2!)"
  exit 1
fi
echo "OK: vendor has all v11 USB + Mi Share P2P + Camera MTK MIVI 2.0 fixes"

# Verify product has v10 MTP aio_compat + patched MiuiCamera
grep -q '^sys\.usb\.ffs\.aio_compat=1$' "$DNA/product/etc/build.prop" || { echo "ERROR: product missing sys.usb.ffs.aio_compat=1"; exit 1; }
[ ! -d "$DNA/product/priv-app/MiuiCamera/oat" ] || { echo "ERROR: stale MiuiCamera/oat still present"; exit 1; }
echo "OK: product has MTP aio_compat=1 + clean patched MiuiCamera"

# Verify odm has libalCFR + xaga panels
grep -q 'libalCFR' "$DNA/odm/etc/selinux/odm_file_contexts" || { echo "ERROR: odm missing libalCFR"; exit 1; }
[ -f "$DNA/odm/etc/dsi_l16_36_02_0b_dsc_vdo_mi.xml" ] || { echo "ERROR: odm missing xaga panel XML"; exit 1; }
echo "OK: odm has all fixes"

echo "=== [2/5] SECILC COMPILE CHECK ACROSS $DNA ==="
PLAT_VERS=$(cat "$DNA/vendor/etc/selinux/plat_sepolicy_vers.txt")
echo "plat_sepolicy_vers=$PLAT_VERS"
CILS=""
for c in \
  "$DNA/system/system/etc/selinux/plat_sepolicy.cil" \
  "$DNA/system/system/etc/selinux/mapping/${PLAT_VERS}.cil" \
  "$DNA/system/system/etc/selinux/mapping/${PLAT_VERS}.compat.cil" \
  "$DNA/system_ext/etc/selinux/system_ext_sepolicy.cil" \
  "$DNA/system_ext/etc/selinux/mapping/${PLAT_VERS}.cil" \
  "$DNA/system_ext/etc/selinux/mapping/${PLAT_VERS}.compat.cil" \
  "$DNA/product/etc/selinux/product_sepolicy.cil" \
  "$DNA/product/etc/selinux/mapping/${PLAT_VERS}.cil" \
  "$DNA/vendor/etc/selinux/vendor_sepolicy.cil" \
  "$DNA/vendor/etc/selinux/plat_pub_versioned.cil" \
  "$DNA/odm/etc/selinux/odm_sepolicy.cil"; do
  if [ -s "$c" ]; then
    CILS="$CILS $c"
  fi
done
secilc -m -M true -G -N -c 30 $CILS -o "$TMP/sepolicy.test" -f /dev/null
rm -f "$TMP/sepolicy.test"
echo "SECILC COMPILE CHECK: PASSED (EXIT=0)!"

echo "=== [3/5] REPACK vendor.img FROM $DNA/vendor ==="
VFC="$TMP/combined_vendor_file_contexts"
cat "$DNA/system/system/etc/selinux/plat_file_contexts" > "$VFC"
echo "" >> "$VFC"
cat "$DNA/vendor/etc/selinux/vendor_file_contexts" >> "$VFC"
echo "" >> "$VFC"
cat "$DNA/odm/etc/selinux/odm_file_contexts" >> "$VFC"

rm -f "$OUT/vendor.img"
mkfs.erofs --quiet -zlz4hc,9 -T 1230768000 \
  --mount-point=/vendor \
  --fs-config-file="$DNA/config/vendor_fs_config" \
  --file-contexts="$VFC" \
  "$OUT/vendor.img" "$DNA/vendor"
fsck.erofs "$OUT/vendor.img"

VMNT_V="$TMP/verify_vend"
mkdir -p "$VMNT_V"
umount "$VMNT_V" 2>/dev/null || true
mount -t erofs -o ro,loop "$OUT/vendor.img" "$VMNT_V"
echo "  vendor root: $(ls -Zd "$VMNT_V")"
echo "  libmialgoengine: $(ls -lhZ "$VMNT_V/lib64/libmialgoengine.so")"
echo "  p2p_supplicant_overlay.conf:"
cat "$VMNT_V/etc/wifi/p2p_supplicant_overlay.conf"
echo "  aidlbgservice/misys cil: $(grep -E 'hal_aidlbgservice.*mtk_hal_camera|hal_misys_vendor_client.*priv_app' "$VMNT_V/etc/selinux/vendor_sepolicy.cil")"
umount "$VMNT_V"
echo "OK vendor.img ($(stat -c %s "$OUT/vendor.img") bytes)"

echo "=== [4/5] REPACK product.img FROM $DNA/product ==="
PFC="$TMP/combined_product_file_contexts"
cat "$DNA/system/system/etc/selinux/plat_file_contexts" > "$PFC"
echo "" >> "$PFC"
cat "$DNA/system_ext/etc/selinux/system_ext_file_contexts" >> "$PFC"
echo "" >> "$PFC"
cat "$DNA/product/etc/selinux/product_file_contexts" >> "$PFC"

rm -f "$OUT/product.img"
mkfs.erofs --quiet -zlz4hc,9 -T 1230768000 \
  --mount-point=/product \
  --fs-config-file="$DNA/config/product_fs_config" \
  --file-contexts="$PFC" \
  "$OUT/product.img" "$DNA/product"
fsck.erofs "$OUT/product.img"

VMNT="$TMP/verify_prod"
mkdir -p "$VMNT"
umount "$VMNT" 2>/dev/null || true
mount -t erofs -o ro,loop "$OUT/product.img" "$VMNT"
echo "  product root: $(ls -Zd "$VMNT")"
echo "  MiuiCamera: $(ls -lhZ "$VMNT/priv-app/MiuiCamera/MiuiCamera.apk")"
echo "  Biometric: $(ls -lhZ "$VMNT/app/Biometric/Biometric.apk")"
echo "  LyraSdkApp: $(ls -lhZ "$VMNT/app/LyraSdkApp/LyraSdkApp.apk")"
echo "  mfz.xml: $(ls -lZ "$VMNT/etc/mfz.xml")"
echo "  props:"
grep -E '^(ro\.sf\.lcd_density|persist\.miui\.density_v2|ro\.rom\.model|ro\.product\.marketname|ro\.display\.screen_type|sys\.usb\.ffs\.aio_compat)=' "$VMNT/etc/build.prop"
umount "$VMNT"
echo "OK product.img ($(stat -c %s "$OUT/product.img") bytes)"

echo "=== [5/5] PACK 5-PARTITION FLAT STORE ZIP64 DSU ==="
ZIP="/sdcard/Download/xaga_warhol_13t_dsu.zip"
rm -f "$ZIP"
"$WORK/zip64store" "$ZIP" \
  "$OUT/system.img" \
  "$OUT/system_ext.img" \
  "$OUT/product.img" \
  "$OUT/vendor.img" \
  "$OUT/odm.img"
ls -lh "$OUT/system.img" "$OUT/system_ext.img" "$OUT/product.img" "$OUT/vendor.img" "$OUT/odm.img" "$ZIP"
echo "DNA_DSU_PACK_SUCCESS"
