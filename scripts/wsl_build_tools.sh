#!/bin/bash
set -eu
mkdir -p /mnt/e/Xaga-6.12-Vendor/bin /mnt/e/Xaga-6.12-Vendor/out
NDK_BIN=/mnt/e/SLNeko-XNU-Xaga/toolchains/android-ndk-r29/toolchains/llvm/prebuilt/linux-x86_64/bin
SYSROOT=/mnt/e/SLNeko-XNU-Xaga/toolchains/android-ndk-r29/toolchains/llvm/prebuilt/linux-x86_64/sysroot
ln -sf "$NDK_BIN/lld" /tmp/ld.lld
echo "=== [1/2] Compiling arm64 zip64store ==="
"$NDK_BIN/clang-21" --target=aarch64-linux-android35 --sysroot="$SYSROOT" -fuse-ld=/tmp/ld.lld -O3 -Wall /mnt/e/Xaga-6.12-Vendor/scripts/zip64store.c -o /mnt/e/Xaga-6.12-Vendor/bin/zip64store
ls -la /mnt/e/Xaga-6.12-Vendor/bin/zip64store

echo "=== [2/2] Building vendor_boot_nomiext.img ==="
python3 - << 'PY'
import zipfile
with zipfile.ZipFile('/mnt/c/Users/16775/Downloads/Magisk-v25.2.zip') as z:
    with open('/tmp/magiskboot', 'wb') as f:
        f.write(z.read('lib/x86_64/libmagiskboot.so'))
PY
chmod 755 /tmp/magiskboot
/tmp/magiskboot --help 2>&1 | head -n 5 || true

python3 /mnt/e/Xaga-6.12-Vendor/scripts/patch_vendor_boot_nomiext.py \
  /mnt/d/XagaEvalTemp/out-73/vendor_boot.img \
  /mnt/e/Xaga-6.12-Vendor/out/vendor_boot_nomiext.img \
  "/tmp/magiskboot decompress - -" \
  "/tmp/magiskboot compress=lz4_legacy - -"

sha256sum /mnt/d/XagaEvalTemp/out-73/vendor_boot.img /mnt/e/Xaga-6.12-Vendor/out/vendor_boot_nomiext.img
