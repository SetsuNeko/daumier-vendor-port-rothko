#!/usr/bin/env python3
import gzip
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

BOOT_IN = "/mnt/d/XagaEvalTemp/out-73/boot_73_ksu_root.img"
BOOT_OUT = "/mnt/e/Xaga-6.12-Vendor/out/boot_73_arcane_ksu.img"
MAGISK_ZIP = "/mnt/c/Users/16775/Downloads/Magisk-v25.2.zip"

NEW_REL = b"7.3.0-4k-ArcaneKernel"
ORIG_REL = b"7.3.0-4k"

ORIG_BANNER_1 = b"Linux version 7.3.0-4k (cafeslneko@SLNeko-Win11) (Ubuntu clang version 22.1.2 (1ubuntu1), Ubuntu LLD 22.1.2) # SMP PREEMPT \n"
NEW_BANNER_1  = b"Linux version 7.3.0-4k-ArcaneKernel (cafeslneko@SLNeko-Win11) (Ubuntu clang 22.1.2, LLD 22.1.2) # SMP PREEMPT \n"

ORIG_BANNER_2 = b"Linux version 7.3.0-4k (cafeslneko@SLNeko-Win11) (Ubuntu clang version 22.1.2 (1ubuntu1), Ubuntu LLD 22.1.2) #3 SMP PREEMPT Tue Dec 15 23:59:02 CST 2026\n"
NEW_BANNER_2  = b"Linux version 7.3.0-4k-ArcaneKernel (cafeslneko@SLNeko-Win11) (Ubuntu clang 22.1.2, LLD 22.1.2) #3 SMP PREEMPT Tue Dec 15 23:59:02 CST 2026\n"

VERMAGIC = b"7.3.0-4k SMP preempt mod_unload modversions aarch64\x00"

assert len(NEW_REL) < 65
assert len(NEW_BANNER_1) <= len(ORIG_BANNER_1), f"{len(NEW_BANNER_1)} > {len(ORIG_BANNER_1)}"
assert len(NEW_BANNER_2) <= len(ORIG_BANNER_2), f"{len(NEW_BANNER_2)} > {len(ORIG_BANNER_2)}"

with tempfile.TemporaryDirectory(prefix="arcane_boot_", dir="/dev/shm") as tmp:
    magiskboot = os.path.join(tmp, "magiskboot")
    with zipfile.ZipFile(MAGISK_ZIP) as z:
        with open(magiskboot, "wb") as f:
            f.write(z.read("lib/x86_64/libmagiskboot.so"))
    os.chmod(magiskboot, 0o755)

    work = os.path.join(tmp, "unpack")
    os.makedirs(work)
    subprocess.run([magiskboot, "unpack", "-h", BOOT_IN], cwd=work, check=True)

    kpath = os.path.join(work, "kernel")
    rpath = os.path.join(work, "ramdisk.cpio")
    raw_k = open(kpath, "rb").read()
    ramdisk_sha_orig = hashlib.sha256(open(rpath, "rb").read()).hexdigest()
    print(f"Unpacked kernel={len(raw_k)}B (magic={raw_k[:4].hex()}), ramdisk={os.path.getsize(rpath)}B sha256={ramdisk_sha_orig[:16]}")

    # magiskboot unpack decompresses gzip kernel automatically when not -n
    if raw_k[:2] == b"\x1f\x8b":
        img = bytearray(gzip.decompress(raw_k))
        was_gz = True
    else:
        img = bytearray(raw_k)
        was_gz = False
    print(f"Kernel Image size={len(img)}B (was_gz={was_gz})")

    # 1) Patch init_uts_ns.name.release (all 2 occurrences in 65-byte NUL-padded uts struct)
    uts_pat = b"Linux\x00" + b"\x00"*59 + b"(none)\x00" + b"\x00"*58 + ORIG_REL + b"\x00"*(65 - len(ORIG_REL))
    uts_offs = [m.start() for m in re.finditer(re.escape(uts_pat), img)]
    assert len(uts_offs) == 2, f"Expected 2 init_uts_ns matches, found {len(uts_offs)}"
    for o in uts_offs:
        rel_off = o + 130
        img[rel_off:rel_off + 65] = NEW_REL + b"\x00" * (65 - len(NEW_REL))
        print(f"  patched init_uts_ns.release at {hex(rel_off)} -> {NEW_REL.decode()}")

    # 2) Patch both linux_banner strings in-place (NUL-padded to exact original length, zero offset shift)
    for idx, (old_b, new_b) in enumerate([(ORIG_BANNER_1, NEW_BANNER_1), (ORIG_BANNER_2, NEW_BANNER_2)], 1):
        offs = [m.start() for m in re.finditer(re.escape(old_b), img)]
        assert len(offs) == 1, f"Expected 1 banner#{idx} match, found {len(offs)}"
        o = offs[0]
        padded = new_b + b"\x00" * (len(old_b) - len(new_b))
        img[o:o + len(old_b)] = padded
        print(f"  patched linux_banner#{idx} at {hex(o)} ({len(new_b)}/{len(old_b)} B)")

    # 3) Verify VERMAGIC is 100% untouched!
    vm_offs = [m.start() for m in re.finditer(re.escape(VERMAGIC), img)]
    assert len(vm_offs) == 1, f"VERMAGIC check failed! found {len(vm_offs)}"
    print(f"  VERMAGIC verified 100% intact at {hex(vm_offs[0])}: {VERMAGIC[:-1].decode()}")

    with open(kpath, "wb") as f:
        f.write(gzip.compress(bytes(img), compresslevel=9) if was_gz else bytes(img))

    subprocess.run([magiskboot, "repack", BOOT_IN, BOOT_OUT], cwd=work, check=True)

    # Round-trip verify BOOT_OUT
    vdir = os.path.join(tmp, "verify")
    os.makedirs(vdir)
    subprocess.run([magiskboot, "unpack", "-h", BOOT_OUT], cwd=vdir, check=True)
    vk = open(os.path.join(vdir, "kernel"), "rb").read()
    vimg = gzip.decompress(vk) if vk[:2] == b"\x1f\x8b" else vk
    ramdisk_sha_new = hashlib.sha256(open(os.path.join(vdir, "ramdisk.cpio"), "rb").read()).hexdigest()
    assert ramdisk_sha_new == ramdisk_sha_orig, "RAMDISK CHANGED!"
    assert vimg.count(NEW_REL + b"\x00" * (65 - len(NEW_REL))) == 2
    assert vimg.count(NEW_BANNER_2) == 1
    assert vimg.count(VERMAGIC) == 1

    orig_sz = os.path.getsize(BOOT_IN)
    new_sz = os.path.getsize(BOOT_OUT)
    out_sha = hashlib.sha256(open(BOOT_OUT, "rb").read()).hexdigest()
    print(f"ROUND-TRIP VERIFY PASSED: {BOOT_OUT}")
    print(f"  size={new_sz}B (orig={orig_sz}B), ramdisk_ksu_sha256={ramdisk_sha_new[:16]} (100% identical)")
    print(f"  BOOT_OUT SHA-256 = {out_sha}")
