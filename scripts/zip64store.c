#define _FILE_OFFSET_BITS 64
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>

static uint32_t crc_table[256];
static void crc32_init(void) {
    for (uint32_t i = 0; i < 256; i++) {
        uint32_t c = i;
        for (int j = 0; j < 8; j++)
            c = (c & 1) ? (0xEDB88320U ^ (c >> 1)) : (c >> 1);
        crc_table[i] = c;
    }
}
static uint32_t crc32_update(uint32_t crc, const uint8_t *buf, size_t len) {
    crc ^= 0xFFFFFFFFU;
    for (size_t i = 0; i < len; i++)
        crc = crc_table[(crc ^ buf[i]) & 0xFFU] ^ (crc >> 8);
    return crc ^ 0xFFFFFFFFU;
}

static void w16(uint8_t *p, uint16_t v) { p[0]=v&0xFF; p[1]=(v>>8)&0xFF; }
static void w32(uint8_t *p, uint32_t v) { for (int i=0;i<4;i++) p[i]=(v>>(i*8))&0xFF; }
static void w64(uint8_t *p, uint64_t v) { for (int i=0;i<8;i++) p[i]=(v>>(i*8))&0xFF; }
static uint16_t r16(const uint8_t *p) { return (uint16_t)p[0] | ((uint16_t)p[1]<<8); }
static uint32_t r32(const uint8_t *p) { uint32_t v=0; for(int i=0;i<4;i++) v|=((uint32_t)p[i]<<(i*8)); return v; }
static uint64_t r64(const uint8_t *p) { uint64_t v=0; for(int i=0;i<8;i++) v|=((uint64_t)p[i]<<(i*8)); return v; }

typedef struct {
    char name[256];
    uint64_t size;
    uint64_t lfh_offset;
    uint32_t crc32;
} Entry;

static const char *base_name(const char *path) {
    const char *s = strrchr(path, '/');
    return s ? s + 1 : path;
}

static int do_pack(const char *out_path, int nfiles, char **files) {
    FILE *out = fopen(out_path, "wb");
    if (!out) { perror("fopen out"); return 1; }
    Entry *entries = calloc((size_t)nfiles, sizeof(Entry));
    uint8_t *buf = malloc(4 * 1024 * 1024);
    if (!entries || !buf) { fprintf(stderr, "OOM\n"); return 1; }

    uint64_t cur_off = 0;
    for (int i = 0; i < nfiles; i++) {
        struct stat st;
        if (stat(files[i], &st) != 0) { perror(files[i]); return 1; }
        uint64_t fsize = (uint64_t)st.st_size;
        const char *bname = base_name(files[i]);
        size_t nlen = strlen(bname);
        if (nlen >= sizeof(entries[i].name)) { fprintf(stderr, "name too long\n"); return 1; }
        strcpy(entries[i].name, bname);
        entries[i].size = fsize;
        entries[i].lfh_offset = cur_off;

        // First write LFH placeholder (using ZIP64 extra field of 20 bytes: tag 0x0001, size 16, uncomp 8, comp 8)
        int need_z64_sz = (fsize >= 0xFFFFFFFFULL);
        uint16_t extra_len = need_z64_sz ? 20 : 0;
        uint8_t lfh[30];
        memset(lfh, 0, sizeof(lfh));
        w32(lfh + 0, 0x04034B50U);
        w16(lfh + 4, need_z64_sz ? 45 : 20); // version needed
        w16(lfh + 6, 0);                     // flags
        w16(lfh + 8, 0);                     // method = STORE (0)
        w16(lfh + 10, 0);                    // mod time
        w16(lfh + 12, 0x3A21);               // mod date (2009-01-01)
        w32(lfh + 14, 0);                    // crc32 placeholder
        w32(lfh + 18, need_z64_sz ? 0xFFFFFFFFU : (uint32_t)fsize);
        w32(lfh + 22, need_z64_sz ? 0xFFFFFFFFU : (uint32_t)fsize);
        w16(lfh + 26, (uint16_t)nlen);
        w16(lfh + 28, extra_len);

        if (fwrite(lfh, 1, 30, out) != 30) { perror("write lfh"); return 1; }
        if (fwrite(bname, 1, nlen, out) != nlen) { perror("write name"); return 1; }
        if (need_z64_sz) {
            uint8_t ex[20];
            w16(ex + 0, 0x0001);
            w16(ex + 2, 16);
            w64(ex + 4, fsize);
            w64(ex + 12, fsize);
            if (fwrite(ex, 1, 20, out) != 20) { perror("write z64 extra"); return 1; }
        }

        // Stream file data while computing CRC32
        FILE *in = fopen(files[i], "rb");
        if (!in) { perror(files[i]); return 1; }
        uint32_t crc = 0;
        uint64_t written = 0;
        size_t nr;
        while ((nr = fread(buf, 1, 4 * 1024 * 1024, in)) > 0) {
            crc = crc32_update(crc, buf, nr);
            if (fwrite(buf, 1, nr, out) != nr) { perror("write data"); return 1; }
            written += nr;
        }
        fclose(in);
        if (written != fsize) { fprintf(stderr, "short read on %s\n", files[i]); return 1; }
        entries[i].crc32 = crc;

        // Patch CRC32 into LFH
        uint64_t after_data = cur_off + 30 + nlen + extra_len + fsize;
        if (fseeko(out, (off_t)(cur_off + 14), SEEK_SET) != 0) { perror("fseeko lfh crc"); return 1; }
        uint8_t cbuf[4];
        w32(cbuf, crc);
        if (fwrite(cbuf, 1, 4, out) != 4) { perror("patch crc"); return 1; }
        if (fseeko(out, (off_t)after_data, SEEK_SET) != 0) { perror("fseeko end"); return 1; }
        cur_off = after_data;
        fprintf(stdout, "  packed %-18s size=%12llu crc32=%08x offset=%llu\n",
                bname, (unsigned long long)fsize, crc, (unsigned long long)entries[i].lfh_offset);
        fflush(stdout);
    }

    // Write Central Directory
    uint64_t cd_offset = cur_off;
    uint64_t cd_size = 0;
    for (int i = 0; i < nfiles; i++) {
        size_t nlen = strlen(entries[i].name);
        int need_sz = (entries[i].size >= 0xFFFFFFFFULL);
        int need_off = (entries[i].lfh_offset >= 0xFFFFFFFFULL);
        uint8_t ex[32];
        uint16_t ex_payload = 0;
        if (need_sz) {
            w64(ex + 4 + ex_payload, entries[i].size); ex_payload += 8;
            w64(ex + 4 + ex_payload, entries[i].size); ex_payload += 8;
        }
        if (need_off) {
            w64(ex + 4 + ex_payload, entries[i].lfh_offset); ex_payload += 8;
        }
        uint16_t ex_total = 0;
        if (ex_payload > 0) {
            w16(ex + 0, 0x0001);
            w16(ex + 2, ex_payload);
            ex_total = 4 + ex_payload;
        }

        uint8_t cdh[46];
        memset(cdh, 0, sizeof(cdh));
        w32(cdh + 0, 0x02014B50U);
        w16(cdh + 4, 45);                              // version made by
        w16(cdh + 6, (need_sz || need_off) ? 45 : 20); // version needed
        w16(cdh + 8, 0);                               // flags
        w16(cdh + 10, 0);                              // STORE
        w16(cdh + 12, 0);
        w16(cdh + 14, 0x3A21);
        w32(cdh + 16, entries[i].crc32);
        w32(cdh + 20, need_sz ? 0xFFFFFFFFU : (uint32_t)entries[i].size);
        w32(cdh + 24, need_sz ? 0xFFFFFFFFU : (uint32_t)entries[i].size);
        w16(cdh + 28, (uint16_t)nlen);
        w16(cdh + 30, ex_total);
        w16(cdh + 32, 0);
        w16(cdh + 34, 0);
        w16(cdh + 36, 0);
        w32(cdh + 38, 0);
        w32(cdh + 42, need_off ? 0xFFFFFFFFU : (uint32_t)entries[i].lfh_offset);

        if (fwrite(cdh, 1, 46, out) != 46) return 1;
        if (fwrite(entries[i].name, 1, nlen, out) != nlen) return 1;
        if (ex_total > 0 && fwrite(ex, 1, ex_total, out) != ex_total) return 1;
        cd_size += 46 + nlen + ex_total;
    }

    uint64_t z64_eocd_off = cd_offset + cd_size;
    // Write ZIP64 EOCD record (56 bytes)
    uint8_t z64e[56];
    memset(z64e, 0, sizeof(z64e));
    w32(z64e + 0, 0x06064B50U);
    w64(z64e + 4, 44); // size of remaining record
    w16(z64e + 12, 45);
    w16(z64e + 14, 45);
    w32(z64e + 16, 0);
    w32(z64e + 20, 0);
    w64(z64e + 24, (uint64_t)nfiles);
    w64(z64e + 32, (uint64_t)nfiles);
    w64(z64e + 40, cd_size);
    w64(z64e + 48, cd_offset);
    if (fwrite(z64e, 1, 56, out) != 56) return 1;

    // Write ZIP64 EOCD locator (20 bytes)
    uint8_t z64l[20];
    w32(z64l + 0, 0x07064B50U);
    w32(z64l + 4, 0);
    w64(z64l + 8, z64_eocd_off);
    w32(z64l + 16, 1);
    if (fwrite(z64l, 1, 20, out) != 20) return 1;

    // Write standard EOCD (22 bytes)
    uint8_t eocd[22];
    memset(eocd, 0, sizeof(eocd));
    w32(eocd + 0, 0x06054B50U);
    w16(eocd + 8, (uint16_t)nfiles);
    w16(eocd + 10, (uint16_t)nfiles);
    w32(eocd + 12, cd_size >= 0xFFFFFFFFULL ? 0xFFFFFFFFU : (uint32_t)cd_size);
    w32(eocd + 16, cd_offset >= 0xFFFFFFFFULL ? 0xFFFFFFFFU : (uint32_t)cd_offset);
    if (fwrite(eocd, 1, 22, out) != 22) return 1;

    fclose(out);
    free(buf);
    free(entries);
    fprintf(stdout, "ZIP64 STORE archive written: %s (%llu bytes)\n",
            out_path, (unsigned long long)(z64_eocd_off + 56 + 20 + 22));
    return 0;
}

static int do_verify(const char *zip_path) {
    FILE *f = fopen(zip_path, "rb");
    if (!f) { perror(zip_path); return 1; }
    fseeko(f, 0, SEEK_END);
    uint64_t fsz = (uint64_t)ftello(f);
    if (fsz < 98) { fprintf(stderr, "too small\n"); return 1; }
    uint8_t tail[98];
    fseeko(f, (off_t)(fsz - 98), SEEK_SET);
    if (fread(tail, 1, 98, f) != 98) return 1;
    if (r32(tail + 76) != 0x06054B50U) { fprintf(stderr, "bad EOCD\n"); return 1; }
    if (r32(tail + 56) != 0x07064B50U) { fprintf(stderr, "bad ZIP64 locator\n"); return 1; }
    uint64_t z64_off = r64(tail + 64);
    uint8_t z64e[56];
    fseeko(f, (off_t)z64_off, SEEK_SET);
    if (fread(z64e, 1, 56, f) != 56) return 1;
    if (r32(z64e) != 0x06064B50U) { fprintf(stderr, "bad ZIP64 EOCD\n"); return 1; }
    uint64_t count = r64(z64e + 24);
    uint64_t cd_sz = r64(z64e + 40);
    uint64_t cd_off = r64(z64e + 48);
    fprintf(stdout, "VERIFY ZIP64: entries=%llu cd_off=%llu cd_sz=%llu total=%llu\n",
            (unsigned long long)count, (unsigned long long)cd_off, (unsigned long long)cd_sz, (unsigned long long)fsz);
    uint8_t *cd = malloc((size_t)cd_sz);
    fseeko(f, (off_t)cd_off, SEEK_SET);
    if (fread(cd, 1, (size_t)cd_sz, f) != (size_t)cd_sz) return 1;
    size_t pos = 0;
    for (uint64_t i = 0; i < count; i++) {
        if (r32(cd + pos) != 0x02014B50U) { fprintf(stderr, "bad CDH\n"); return 1; }
        uint16_t method = r16(cd + pos + 10);
        uint32_t crc = r32(cd + pos + 16);
        uint64_t comp = r32(cd + pos + 20);
        uint64_t uncomp = r32(cd + pos + 24);
        uint16_t nlen = r16(cd + pos + 28);
        uint16_t elen = r16(cd + pos + 30);
        uint16_t clen = r16(cd + pos + 32);
        uint64_t loff = r32(cd + pos + 42);
        char name[256];
        memcpy(name, cd + pos + 46, nlen); name[nlen] = 0;
        const uint8_t *ex = cd + pos + 46 + nlen;
        size_t ep = 0;
        while (ep + 4 <= elen) {
            uint16_t hid = r16(ex + ep), hsz = r16(ex + ep + 2);
            if (hid == 0x0001) {
                size_t p = ep + 4;
                if (uncomp == 0xFFFFFFFFULL) { uncomp = r64(ex + p); p += 8; }
                if (comp == 0xFFFFFFFFULL) { comp = r64(ex + p); p += 8; }
                if (loff == 0xFFFFFFFFULL) { loff = r64(ex + p); p += 8; }
            }
            ep += 4 + hsz;
        }
        // Check LFH signature at loff
        uint8_t lfh[30];
        fseeko(f, (off_t)loff, SEEK_SET);
        if (fread(lfh, 1, 30, f) != 30 || r32(lfh) != 0x04034B50U) {
            fprintf(stderr, "bad LFH for %s at %llu\n", name, (unsigned long long)loff);
            return 1;
        }
        if (method != 0 || comp != uncomp || strchr(name, '/') != NULL) {
            fprintf(stderr, "INVALID entry %s (method=%u comp=%llu uncomp=%llu)\n",
                    name, method, (unsigned long long)comp, (unsigned long long)uncomp);
            return 1;
        }
        fprintf(stdout, "  OK %-18s method=STORE size=%12llu crc32=%08x lfh_off=%llu\n",
                name, (unsigned long long)uncomp, crc, (unsigned long long)loff);
        pos += 46 + nlen + elen + clen;
    }
    free(cd);
    fclose(f);
    return 0;
}

int main(int argc, char **argv) {
    crc32_init();
    if (argc == 3 && strcmp(argv[1], "--verify") == 0)
        return do_verify(argv[2]);
    if (argc < 3) {
        fprintf(stderr, "Usage: %s <out.zip> <file1> [file2...]\n       %s --verify <in.zip>\n", argv[0], argv[0]);
        return 1;
    }
    return do_pack(argv[1], argc - 2, argv + 2);
}
