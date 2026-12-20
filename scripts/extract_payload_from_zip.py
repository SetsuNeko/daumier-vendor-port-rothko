#!/usr/bin/env python3
"""Extract selected partitions directly from an OTA zip's uncompressed payload.bin
with full dst_extents placement and SHA-256 verification."""
import bz2
import hashlib
import lzma
import os
import struct
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor


def read_varint(data, i):
    result = shift = 0
    while True:
        byte = data[i]
        i += 1
        result |= (byte & 0x7F) << shift
        if not (byte & 0x80):
            return result, i
        shift += 7


def iter_fields(data):
    i = 0
    n = len(data)
    while i < n:
        key, i = read_varint(data, i)
        field, wire = key >> 3, key & 7
        if wire == 0:
            val, i = read_varint(data, i)
            yield field, wire, val
        elif wire == 2:
            length, i = read_varint(data, i)
            yield field, wire, data[i:i + length]
            i += length
        elif wire == 1:
            yield field, wire, data[i:i + 8]
            i += 8
        elif wire == 5:
            yield field, wire, data[i:i + 4]
            i += 4
        else:
            break


def find_payload_offset(zip_path):
    with zipfile.ZipFile(zip_path, 'r') as zf:
        info = zf.getinfo('payload.bin')
        if info.compress_type != zipfile.ZIP_STORED:
            raise RuntimeError('payload.bin is compressed; expected ZIP_STORED')
        hdr_off = info.header_offset
    with open(zip_path, 'rb') as f:
        f.seek(hdr_off)
        lfh = f.read(30)
        sig, _, _, _, _, _, _, _, _, nlen, elen = struct.unpack('<IHHHHHIIIHH', lfh)
        assert sig == 0x04034B50
        return hdr_off + 30 + nlen + elen


def parse_extent(buf):
    start_block = num_blocks = 0
    for f, w, v in iter_fields(buf):
        if f == 1 and w == 0:
            start_block = v
        elif f == 2 and w == 0:
            num_blocks = v
    return start_block, num_blocks


def parse_op(buf):
    op_type = data_offset = data_length = 0
    dst_extents = []
    for f, w, v in iter_fields(buf):
        if f == 1 and w == 0:
            op_type = v
        elif f == 2 and w == 0:
            data_offset = v
        elif f == 3 and w == 0:
            data_length = v
        elif f == 6 and w == 2:
            dst_extents.append(parse_extent(v))
    return op_type, data_offset, data_length, dst_extents


def decompress_op(args):
    zip_path, abs_off, length, op_type = args
    if op_type == 6:  # ZERO
        return b''
    with open(zip_path, 'rb') as f:
        f.seek(abs_off)
        blob = f.read(length)
    if op_type == 0:
        return blob
    elif op_type == 1:
        return bz2.decompress(blob)
    elif op_type == 8:
        return lzma.decompress(blob)
    else:
        raise RuntimeError(f'Unsupported op_type={op_type}')


def extract_partitions(zip_path, out_dir, targets):
    os.makedirs(out_dir, exist_ok=True)
    payload_off = find_payload_offset(zip_path)
    with open(zip_path, 'rb') as f:
        f.seek(payload_off)
        hdr = f.read(24)
        assert hdr[:4] == b'CrAU', f'Bad payload magic: {hdr[:4]}'
        manifest_size, = struct.unpack('>Q', hdr[12:20])
        sig_size, = struct.unpack('>I', hdr[20:24])
        manifest = f.read(manifest_size)
    data_start = payload_off + 24 + manifest_size + sig_size

    block_size = 4096
    partitions = {}
    for fnum, wt, val in iter_fields(manifest):
        if fnum == 3 and wt == 0:
            block_size = val
        elif fnum == 13 and wt == 2:
            name = ''
            new_size = 0
            new_hash = b''
            ops = []
            for pf, pw, pv in iter_fields(val):
                if pf == 1 and pw == 2:
                    name = pv.decode('utf-8')
                elif pf == 7 and pw == 2:
                    for nf, nw, nv in iter_fields(pv):
                        if nf == 1 and nw == 0:
                            new_size = nv
                        elif nf == 2 and nw == 2:
                            new_hash = nv
                elif pf == 8 and pw == 2:
                    ops.append(parse_op(pv))
            if name in targets:
                partitions[name] = (new_size, new_hash, ops)

    missing = set(targets) - set(partitions)
    if missing:
        raise RuntimeError(f'Partitions not found: {missing}')

    for name in targets:
        new_size, expected_hash, ops = partitions[name]
        out_path = os.path.join(out_dir, f'{name}.img')
        print(f'Extracting {name} -> {out_path} ({new_size} bytes, {len(ops)} ops)...', flush=True)
        with open(out_path, 'wb') as out:
            out.truncate(new_size)
            jobs = [(zip_path, data_start + off, length, op_type) for (op_type, off, length, _) in ops]
            with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as ex:
                for (op_type, _, _, dst_extents), raw in zip(ops, ex.map(decompress_op, jobs)):
                    if op_type == 6:  # ZERO
                        for sb, nb in dst_extents:
                            out.seek(sb * block_size)
                            out.write(b'\x00' * (nb * block_size))
                        continue
                    pos = 0
                    for sb, nb in dst_extents:
                        nbytes = nb * block_size
                        out.seek(sb * block_size)
                        chunk = raw[pos:pos + nbytes]
                        out.write(chunk)
                        pos += len(chunk)
        # Verify SHA-256
        h = hashlib.sha256()
        with open(out_path, 'rb') as check:
            while True:
                b = check.read(8 * 1024 * 1024)
                if not b:
                    break
                h.update(b)
        actual_hash = h.digest()
        if expected_hash and actual_hash != expected_hash:
            raise RuntimeError(f'{name} SHA256 mismatch! expected={expected_hash.hex()} actual={actual_hash.hex()}')
        print(f'  OK {name}.img verified SHA256={actual_hash.hex()}', flush=True)


if __name__ == '__main__':
    if len(sys.argv) < 4:
        print('Usage: extract_payload_from_zip.py <ota.zip> <out_dir> <part1> [part2 ...]')
        sys.exit(1)
    extract_partitions(sys.argv[1], sys.argv[2], sys.argv[3:])
