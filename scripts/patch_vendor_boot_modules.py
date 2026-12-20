#!/usr/bin/env python3
"""Patch vendor_boot.img (Boot Image Header v4, LZ4 legacy ramdisk) to replace
specific .ko modules inside lib/modules/ while keeping all other CPIO entries
bit-identical, with full round-trip SHA-256 verification."""
import hashlib
import os
import struct
import subprocess
import sys


def align(n, page):
    return ((n + page - 1) // page) * page


def parse_cpio_newc(data):
    entries = []
    pos = 0
    n = len(data)
    while pos + 110 <= n:
        magic = data[pos:pos + 6]
        if magic != b'070701':
            raise RuntimeError(f'Unexpected cpio magic {magic!r} at {pos}')
        hdr = data[pos:pos + 110]
        filesize = int(hdr[54:62], 16)
        namesize = int(hdr[94:102], 16)
        name_raw = data[pos + 110:pos + 110 + namesize]
        name = name_raw[:-1].decode('utf-8', 'replace')
        data_start = pos + align(110 + namesize, 4)
        body = data[data_start:data_start + filesize]
        pos = data_start + align(filesize, 4)
        entries.append((hdr, name_raw, body, name))
        if name == 'TRAILER!!!':
            break
    return entries


def build_cpio_newc(entries):
    chunks = []
    for hdr, name_raw, body, _ in entries:
        new_hdr = hdr[:54] + f'{len(body):08X}'.encode('ascii') + hdr[62:]
        chunks.append(new_hdr)
        chunks.append(name_raw)
        pad1 = align(110 + len(name_raw), 4) - (110 + len(name_raw))
        if pad1:
            chunks.append(b'\x00' * pad1)
        chunks.append(body)
        pad2 = align(len(body), 4) - len(body)
        if pad2:
            chunks.append(b'\x00' * pad2)
    raw = b''.join(chunks)
    rem = len(raw) % 512
    if rem:
        raw += b'\x00' * (512 - rem)
    return raw


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def main():
    if len(sys.argv) < 6:
        print('Usage: patch_vendor_boot_modules.py <in.img> <out.img> <decomp_cmd> <comp_cmd> <ko_file> [<ko_file>...]')
        sys.exit(1)
    in_path, out_path, decomp_cmd, comp_cmd = sys.argv[1:5]
    ko_files = {}
    for p in sys.argv[5:]:
        bn = os.path.basename(p)
        data = open(p, 'rb').read()
        assert data[:4] == b'\x7fELF', f'{p} is not an ELF file!'
        ko_files[bn] = data

    img = open(in_path, 'rb').read()
    assert img[:8] == b'VNDRBOOT', f'Bad magic: {img[:8]}'
    hdr_ver, page_size = struct.unpack_from('<II', img, 8)
    assert hdr_ver == 4, f'Expected v4, got {hdr_ver}'
    ramdisk_size, = struct.unpack_from('<I', img, 24)
    hdr_size, = struct.unpack_from('<I', img, 2096)
    dtb_size, = struct.unpack_from('<I', img, 2100)
    tbl_size, tbl_num, tbl_esz, bc_size = struct.unpack_from('<IIII', img, 2112)
    assert tbl_num == 1, f'Expected 1 ramdisk table entry, got {tbl_num}'

    off_ramdisk = align(hdr_size, page_size)
    off_dtb = off_ramdisk + align(ramdisk_size, page_size)
    off_tbl = off_dtb + align(dtb_size, page_size)
    off_bc = off_tbl + align(tbl_size, page_size)

    ramdisk_lz4 = img[off_ramdisk:off_ramdisk + ramdisk_size]
    dtb_bytes = img[off_dtb:off_dtb + dtb_size]
    tbl_bytes = bytearray(img[off_tbl:off_tbl + tbl_size])
    bc_bytes = img[off_bc:off_bc + bc_size]

    p_dec = subprocess.run(decomp_cmd, shell=True, input=ramdisk_lz4, capture_output=True, check=True)
    cpio_orig = p_dec.stdout
    print(f'Decompressed ramdisk: {len(ramdisk_lz4)} -> {len(cpio_orig)} bytes')

    entries = parse_cpio_newc(cpio_orig)
    new_entries = []
    replaced = {}
    for hdr, name_raw, body, name in entries:
        bn = os.path.basename(name)
        if bn in ko_files and name.startswith('lib/modules/'):
            new_body = ko_files[bn]
            replaced[name] = (len(body), len(new_body), sha256(body), sha256(new_body))
            new_entries.append((hdr, name_raw, new_body, name))
        else:
            new_entries.append((hdr, name_raw, body, name))

    missing = set(ko_files.keys()) - {os.path.basename(k) for k in replaced.keys()}
    assert not missing, f'Requested .ko not found in vendor_boot ramdisk: {missing}'
    for name, (osz, nsz, osha, nsha) in replaced.items():
        print(f'  replaced {name}: {osz} -> {nsz} B (sha256 {osha[:12]} -> {nsha[:12]})')

    cpio_new = build_cpio_newc(new_entries)
    p_cmp = subprocess.run(comp_cmd, shell=True, input=cpio_new, capture_output=True, check=True)
    ramdisk_new = p_cmp.stdout
    assert ramdisk_new[:4] == b'\x02\x21\x4c\x18', f'Bad LZ4 legacy magic: {ramdisk_new[:4].hex()}'
    print(f'Recompressed ramdisk: {len(cpio_new)} -> {len(ramdisk_new)} bytes')

    new_hdr = bytearray(img[:hdr_size])
    struct.pack_into('<I', new_hdr, 24, len(ramdisk_new))
    struct.pack_into('<I', tbl_bytes, 0, len(ramdisk_new))

    def pad_page(b):
        rem = len(b) % page_size
        return b + (b'\x00' * (page_size - rem) if rem else b'')

    assembled = (
        pad_page(bytes(new_hdr))
        + pad_page(ramdisk_new)
        + pad_page(dtb_bytes)
        + pad_page(bytes(tbl_bytes))
        + pad_page(bc_bytes)
    )
    assert len(assembled) <= len(img), f'Assembled image {len(assembled)} exceeds partition size {len(img)}'
    final_img = assembled + b'\x00' * (len(img) - len(assembled))

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'wb') as f:
        f.write(final_img)

    # Full round-trip verification
    verify_img = open(out_path, 'rb').read()
    v_rsz, = struct.unpack_from('<I', verify_img, 24)
    v_ram = verify_img[off_ramdisk:off_ramdisk + v_rsz]
    v_cpio = subprocess.run(decomp_cmd, shell=True, input=v_ram, capture_output=True, check=True).stdout
    v_entries = parse_cpio_newc(v_cpio)
    assert len(v_entries) == len(entries), 'Entry count mismatch!'
    diffs = 0
    for (_, _, b1, n1), (_, _, b2, n2) in zip(entries, v_entries):
        assert n1 == n2
        if b1 != b2:
            assert n1 in replaced, f'Unexpected diff in {n1}!'
            assert sha256(b2) == replaced[n1][3], f'SHA256 mismatch on round-trip for {n1}!'
            diffs += 1
    assert diffs == len(replaced), f'Expected {len(replaced)} diffs, got {diffs}'
    print(f'ROUND-TRIP VERIFY PASSED: {len(v_entries)} cpio entries, {diffs} modules replaced, size={len(final_img)} bytes, sha256={sha256(final_img)}')


if __name__ == '__main__':
    main()
