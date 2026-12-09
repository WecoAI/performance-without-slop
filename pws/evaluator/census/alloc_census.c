/* PerformBench allocation census (LD_PRELOAD shim for kind=memory_bytes / peak_alloc_bytes cards).
 *
 * Counts the REQUESTED bytes of every block obtained through malloc, calloc, realloc, posix_memalign,
 * aligned_alloc, memalign, valloc, pvalloc, mmap, mmap64 and mremap. Requested (not usable) sizes are used so
 * that, for memory tracemalloc also sees, the census counts the same number of bytes tracemalloc does. The census
 * child runs with PYTHONMALLOC=malloc, so CPython objects are single malloc blocks, and without tracemalloc, so
 * the tracer's own tables are absent.
 *
 * Two figures, both kept from process start (from this library's constructor):
 *   ALL_LIVE  bytes of every live block. The parent reads it just before the measured call: memory the process
 *             already holds (imported modules, code-object constants, caches filled at import).
 *   PEAK      peak of LIVE, the bytes of live blocks allocated after the parent armed the census (the measured
 *             call). Like tracemalloc, a block allocated before arming never counts here, also when it is freed
 *             or resized inside the call (a resized block counts with its full new size, as in tracemalloc).
 *
 * The parent passes an open fd of an already unlinked file in PERFORMBENCH_CENSUS_FD; the constructor maps it, closes
 * the fd and removes the variable. This happens in the FIRST process that loads the library, so the parent must
 * exec the python child directly: a wrapper in front (taskset, sh, env) would take the fd and the child would
 * count nothing (the parent then rejects with config_census_inactive). Parent writes word ARMED; the shim writes
 * the others.
 * Build: gcc -O2 -fno-builtin -shared -fPIC -pthread -o alloc_census.so alloc_census.c   (Linux, glibc)
 */
#define _GNU_SOURCE
#include <pthread.h>
#include <sched.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

enum { ARMED, LIVE, PEAK, MAGIC, CALLS, OVERFLOW, ALL_LIVE };   /* words of the shared page */
#define CENSUS_MAGIC 0x50455246424d454dULL /* "PERFBMEM" */
#ifndef CAP_BITS                          /* the table test also builds a small table (-DCAP_BITS=10) */
#define CAP_BITS 23                       /* 8M slots (128 MiB virtual, touched lazily), 6M live blocks */
#endif
#define CAP ((size_t)1 << CAP_BITS)
#define WBIT ((uint64_t)1 << 63)          /* in a stored value: the block was allocated after arming */

typedef struct { uintptr_t k; uint64_t v; } ent;   /* v = requested size | WBIT */
static uint64_t dummy[8];
static volatile uint64_t *C = dummy;      /* shared page; dummy until the constructor maps it */
static ent *T;                            /* open addressing, linear probing, backward-shift delete */
static size_t used;
static volatile char lk;

static inline void lock(void) { while (__atomic_test_and_set(&lk, __ATOMIC_ACQUIRE)) sched_yield(); }
static inline void unlock(void) { __atomic_clear(&lk, __ATOMIC_RELEASE); }
static inline size_t slot(uintptr_t k) { return (size_t)(((uint64_t)k * 0x9E3779B97F4A7C15ULL) >> (64 - CAP_BITS)); }

static void put(uintptr_t k, uint64_t v) {            /* v = size | WBIT; caller holds the lock */
    if (!T) return;
    size_t i = slot(k);
    while (T[i].k && T[i].k != k) i = (i + 1) & (CAP - 1);
    if (T[i].k == k) {                                /* same address again: replace the old record */
        uint64_t o = T[i].v;
        C[ALL_LIVE] -= o & ~WBIT;
        if (o & WBIT) C[LIVE] -= o & ~WBIT;
    } else {
        if (used >= CAP - CAP / 4) { C[OVERFLOW] = 1; return; }
        T[i].k = k;
        used++;
    }
    T[i].v = v;
    C[ALL_LIVE] += v & ~WBIT;
    if (v & WBIT) {
        C[LIVE] += v & ~WBIT;
        C[CALLS]++;
        if (C[LIVE] > C[PEAK]) C[PEAK] = C[LIVE];
    }
}

static uint64_t take(uintptr_t k) {                   /* caller holds the lock; returns the stored v, 0 = unknown */
    if (!T || !used) return 0;
    size_t i = slot(k);
    while (T[i].k && T[i].k != k) i = (i + 1) & (CAP - 1);
    if (!T[i].k) return 0;
    uint64_t v = T[i].v;
    for (size_t j = i;;) {
        j = (j + 1) & (CAP - 1);
        if (!T[j].k) break;
        size_t h = slot(T[j].k);
        if (i <= j ? (h <= i || h > j) : (h <= i && h > j)) { T[i] = T[j]; i = j; }
    }
    T[i].k = 0;
    used--;
    C[ALL_LIVE] -= v & ~WBIT;
    if (v & WBIT) C[LIVE] -= v & ~WBIT;
    return v;
}

/* Every block is recorded from process start; blocks allocated while the census is armed carry WBIT. */
static void add(void *p, uint64_t n) {
    if (p && T) { lock(); put((uintptr_t)p, (n & ~WBIT) | (C[ARMED] ? WBIT : 0)); unlock(); }
}
static uint64_t drop(void *p) { uint64_t v = 0; if (p && used) { lock(); v = take((uintptr_t)p); unlock(); } return v; }
static void restore(void *p, uint64_t v) { lock(); put((uintptr_t)p, v); unlock(); }   /* v as take() returned it */

#ifndef PERFORMBENCH_TABLE_TEST
#include <sys/syscall.h>
extern void *__libc_malloc(size_t);
extern void *__libc_calloc(size_t, size_t);
extern void *__libc_realloc(void *, size_t);
extern void *__libc_memalign(size_t, size_t);
extern void __libc_free(void *);

static void in_forked_child(void) { lk = 0; C = dummy; }   /* a forked child must not write the parent's counters */

__attribute__((constructor)) static void pb_census_init(void) {
    const char *s = getenv("PERFORMBENCH_CENSUS_FD");
    if (!s) return;
    int fd = atoi(s);
    void *p = (void *)syscall(SYS_mmap, 0L, 4096L, (long)(PROT_READ | PROT_WRITE), (long)MAP_SHARED, (long)fd, 0L);
    close(fd);
    unsetenv("PERFORMBENCH_CENSUS_FD");
    if (p == MAP_FAILED) return;
    void *t = (void *)syscall(SYS_mmap, 0L, CAP * sizeof(ent), (long)(PROT_READ | PROT_WRITE),
                              (long)(MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE), -1L, 0L);
    if (t == MAP_FAILED) return;
    C = (volatile uint64_t *)p;           /* the page first: no block is ever recorded against dummy */
    T = (ent *)t;
    pthread_atfork(0, 0, in_forked_child);
    C[MAGIC] = CENSUS_MAGIC;
}

void *malloc(size_t n) { void *p = __libc_malloc(n); add(p, n); return p; }
void *calloc(size_t a, size_t b) { void *p = __libc_calloc(a, b); add(p, (uint64_t)a * b); return p; }
void free(void *p) { drop(p); __libc_free(p); }
void *realloc(void *p, size_t n) {
    uint64_t old = drop(p);                 /* before libc frees it: the address may be reused at once */
    void *q = __libc_realloc(p, n);
    if (q) add(q, n);
    else if (n && old) restore(p, old);     /* failed: the old block is still live, with its old flag */
    return q;
}
void *memalign(size_t al, size_t n) { void *p = __libc_memalign(al, n); add(p, n); return p; }
void *aligned_alloc(size_t al, size_t n) { return memalign(al, n); }
void *valloc(size_t n) { return memalign((size_t)sysconf(_SC_PAGESIZE), n); }
void *pvalloc(size_t n) { size_t pg = (size_t)sysconf(_SC_PAGESIZE); return memalign(pg, (n + pg - 1) & ~(pg - 1)); }
int posix_memalign(void **out, size_t al, size_t n) {
    if (al % sizeof(void *) || (al & (al - 1)) || !al) return 22; /* EINVAL */
    void *p = memalign(al, n);
    if (!p) return 12; /* ENOMEM */
    *out = p;
    return 0;
}

/* Direct mappings (Python's mmap module, numpy.memmap, allocators that bypass malloc). glibc's own malloc
 * maps large blocks through an internal call that does not come here, so nothing is counted twice. */
void *mmap(void *a, size_t len, int prot, int flags, int fd, off_t off) {
    void *p = (void *)syscall(SYS_mmap, a, len, (long)prot, (long)flags, (long)fd, (long)off);
    if (p != MAP_FAILED) {
        if (prot != PROT_NONE) add(p, len);
        else if (flags & MAP_FIXED) {            /* a recorded mapping given back by remapping it PROT_NONE */
            uint64_t v = drop(p), n = v & ~WBIT;
            if (n > len) restore((char *)p + len, (n - len) | (v & WBIT));   /* only its head was given back */
        }
    }
    return p;
}
void *mmap64(void *a, size_t len, int prot, int flags, int fd, off_t off) { return mmap(a, len, prot, flags, fd, off); }
int munmap(void *a, size_t len) {
    uint64_t v = drop(a), n = v & ~WBIT;
    if (n > len) restore((char *)a + len, (n - len) | (v & WBIT));   /* head of a mapping unmapped */
    return (int)syscall(SYS_munmap, a, len);
}
void *mremap(void *old, size_t osz, size_t nsz, int flags, ...) {
    void *na = 0;
    if (flags & MREMAP_FIXED) { va_list ap; va_start(ap, flags); na = va_arg(ap, void *); va_end(ap); }
    uint64_t was = drop(old);
    void *p = (void *)syscall(SYS_mremap, old, osz, nsz, (long)flags, na);
    if (p != MAP_FAILED) add(p, nsz);
    else if (was) restore(old, was);
    return p;
}
#else
/* table logic test (any OS): cc -DPERFORMBENCH_TABLE_TEST -o census_table_test alloc_census.c && ./census_table_test
 * A second build with -DCAP_BITS=10 -DPERFORMBENCH_TEST_N=700 fills a 1024-slot table to over half, so the probe and the
 * backward-shift delete wrap around the end of the table. PERFORMBENCH_TEST_N must stay under CAP - CAP / 4 and 2^20. */
#include <stdio.h>
#ifndef PERFORMBENCH_TEST_N
#define PERFORMBENCH_TEST_N 200000
#endif
#define BAD(msg, at) do { printf("BAD %s at %d\n", msg, (int)(at)); return 1; } while (0)
static uintptr_t key_at(size_t home, int nth) {       /* the nth test address whose first slot is `home` */
    for (uintptr_t k = (uintptr_t)1 << 30;; k += 16) if (slot(k) == home && !nth--) return k;
}
int main(void) {
    enum { N = PERFORMBENCH_TEST_N, STEPS = 3000000, ARM_AT = 1000000 };
    T = calloc(CAP, sizeof(ent));
    if (!T) BAD("no table", 0);
    static uintptr_t keys[N]; static uint64_t sz[N]; static char live[N], win[N];
    uint64_t all = 0, in_win = 0, peak = 0, calls = 0, x = 88172645463325252ULL, kx = 0x2545F4914F6CDD1DULL;
    /* distinct by i (N < 2^20), with 20 scrambled bits above. Evenly spaced addresses would spread so evenly over
     * the slots that no chain of records crosses the end of the table */
    for (int i = 0; i < N; i++) {
        kx ^= kx << 13; kx ^= kx >> 7; kx ^= kx << 17;
        keys[i] = ((uintptr_t)1 << 46) | ((uintptr_t)((kx >> 30) & 0xFFFFF) << 24) | ((uintptr_t)i << 4);
    }
    for (int step = 0; step < STEPS; step++) {
        if (step == ARM_AT) {                         /* nothing before arming may have reached the window */
            if (dummy[LIVE] || dummy[PEAK] || dummy[CALLS] || !dummy[ALL_LIVE]) BAD("pre-arm counters", step);
            dummy[ARMED] = 1;
        }
        x ^= x << 13; x ^= x >> 7; x ^= x << 17;
        int i = (int)(x % N), armed = step >= ARM_AT;
        uint64_t n = (x >> 20) % 100000;
        if (live[i] && (x >> 40) % 8 == 0) {          /* a failed realloc: taken, then put back with its flag */
            uint64_t v = drop((void *)keys[i]);
            if (v != (sz[i] | (win[i] ? WBIT : 0))) BAD("take+restore", step);
            restore((void *)keys[i], v);
            if (win[i]) calls++;
        } else if (live[i] && (x >> 40) % 8 == 1) {   /* same address recorded again: the old record is replaced */
            all -= sz[i]; if (win[i]) in_win -= sz[i];
            sz[i] = n; win[i] = (char)armed;
            add((void *)keys[i], n);
            all += n; if (armed) { in_win += n; calls++; }
        } else if (live[i]) {
            uint64_t v = drop((void *)keys[i]);
            if (v != (sz[i] | (win[i] ? WBIT : 0))) BAD("take", step);
            all -= sz[i]; if (win[i]) in_win -= sz[i];
            live[i] = 0;
        } else {
            sz[i] = n; win[i] = (char)armed; live[i] = 1;
            add((void *)keys[i], n);
            all += n; if (armed) { in_win += n; calls++; }
        }
        if (in_win > peak) peak = in_win;
        if (dummy[ALL_LIVE] != all) BAD("all_live", step);
        if (dummy[LIVE] != in_win) BAD("live", step);
    }
    size_t nl = 0; for (int i = 0; i < N; i++) nl += live[i];
    if (dummy[PEAK] != peak || dummy[CALLS] != calls || used != nl || drop((void *)8) != 0 || dummy[OVERFLOW]) BAD("end", 0);
    {   /* the head of a window mapping is unmapped: the rest stays counted at the new address, flag kept */
        uint64_t l0 = dummy[LIVE], a0 = dummy[ALL_LIVE];
        add((void *)0x10000, 8192);
        uint64_t v = drop((void *)0x10000);
        restore((void *)(0x10000 + 4096), ((v & ~WBIT) - 4096) | (v & WBIT));
        if (dummy[LIVE] != l0 + 4096 || dummy[ALL_LIVE] != a0 + 4096) BAD("split", 0);
        if (drop((void *)(0x10000 + 4096)) != (4096 | WBIT)) BAD("split take", 0);
    }
    for (int i = 0; i < N; i++)
        if (live[i] && drop((void *)keys[i]) != (sz[i] | (win[i] ? WBIT : 0))) BAD("final", i);
    {   /* a chain over the end of the table: slots CAP-3, CAP-2, CAP-1, 0, 1. The record in CAP-3 is taken: the
         * one in slot 0 (first slot CAP-1) must stay, the one in slot 1 (first slot CAP-3) must move back */
        uintptr_t k[5] = { key_at(CAP - 3, 0), key_at(CAP - 2, 0), key_at(CAP - 1, 0), key_at(CAP - 1, 1),
                           key_at(CAP - 3, 1) };
        for (int i = 0; i < 5; i++) add((void *)k[i], 100 + i);
        if (T[0].k != k[3] || T[1].k != k[4] || used != 5) BAD("chain", 0);
        if (drop((void *)k[0]) != (100 | WBIT)) BAD("chain take", 0);
        if (T[CAP - 3].k != k[4] || T[0].k != k[3] || T[1].k) BAD("chain shift", 0);
        for (int i = 1; i < 5; i++) if (drop((void *)k[i]) != ((uint64_t)(100 + i) | WBIT)) BAD("chain rest", i);
        if (used || dummy[ALL_LIVE]) BAD("chain end", 0);
    }
    {   /* full table: at CAP - CAP / 4 records a new address is not recorded and OVERFLOW is set */
        size_t lim = CAP - CAP / 4;
        for (size_t i = 0; i < lim; i++) add((void *)(0x100000 + i * 16), 1);
        if (used != lim || dummy[OVERFLOW] || dummy[ALL_LIVE] != lim) BAD("fill", 0);
        add((void *)0x100000, 2);                     /* an address already recorded is still replaced */
        if (used != lim || dummy[OVERFLOW] || dummy[ALL_LIVE] != lim + 1) BAD("replace when full", 0);
        add((void *)8, 5);
        if (used != lim || !dummy[OVERFLOW] || dummy[ALL_LIVE] != lim + 1 || drop((void *)8) != 0) BAD("overflow", 0);
        for (size_t i = 0; i < lim; i++)
            if (drop((void *)(0x100000 + i * 16)) != ((i ? 1 : 2) | WBIT)) BAD("drain", i);
    }
    printf("OK all_live=%llu live=%llu peak=%llu calls=%llu used=%zu\n", (unsigned long long)dummy[ALL_LIVE],
           (unsigned long long)dummy[LIVE], (unsigned long long)peak, (unsigned long long)calls, used);
    return dummy[ALL_LIVE] != 0 || dummy[LIVE] != 0 || used != 0;
}
#endif
