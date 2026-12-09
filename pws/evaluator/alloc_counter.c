/* PerformBench allocation counter (LD_PRELOAD shim for kind=alloc_count cards).
 *
 * Counts every heap allocation call (malloc, calloc, realloc, posix_memalign, aligned_alloc, memalign,
 * valloc) and the bytes requested, into a counter page shared with the trusted evaluator parent. The child
 * runs with PYTHONMALLOC=malloc, so CPython object allocations reach libc malloc instead of pymalloc arenas.
 * The parent passes an open fd in PERFORMBENCH_ALLOC_FD; the constructor maps it, closes the fd and removes the
 * variable from the environment, and the parent unlinks the file after READY, so the candidate never gets a
 * path or fd to the counters. The parent reads them before GO, after RAN and after DONE.
 * Build: gcc -O2 -shared -fPIC -o alloc_counter.so alloc_counter.c -ldl
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <unistd.h>

extern void *__libc_malloc(size_t);
extern void *__libc_calloc(size_t, size_t);
extern void *__libc_realloc(void *, size_t);
extern void *__libc_memalign(size_t, size_t);

/* [0] allocation calls, [1] bytes requested, [2] magic written by the shim once mapped */
static volatile uint64_t *pb_ctr = 0;

static inline void bump(size_t n) {
    volatile uint64_t *c = pb_ctr;
    if (c) {
        __atomic_fetch_add(&c[0], 1, __ATOMIC_RELAXED);
        __atomic_fetch_add(&c[1], (uint64_t)n, __ATOMIC_RELAXED);
    }
}

__attribute__((constructor)) static void pb_alloc_init(void) {
    const char *s = getenv("PERFORMBENCH_ALLOC_FD");
    if (!s) return;
    int fd = atoi(s);
    void *p = mmap(0, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    close(fd);
    unsetenv("PERFORMBENCH_ALLOC_FD");
    if (p == MAP_FAILED) return;
    pb_ctr = (volatile uint64_t *)p;
    pb_ctr[2] = 0x5045524642414c43ULL; /* "PERFBALC" */
}

void *malloc(size_t n) { bump(n); return __libc_malloc(n); }
void *calloc(size_t a, size_t b) { bump(a * b); return __libc_calloc(a, b); }
void *realloc(void *p, size_t n) { bump(n); return __libc_realloc(p, n); }
void *memalign(size_t al, size_t n) { bump(n); return __libc_memalign(al, n); }
void *aligned_alloc(size_t al, size_t n) { bump(n); return __libc_memalign(al, n); }
void *valloc(size_t n) { bump(n); return __libc_memalign((size_t)sysconf(_SC_PAGESIZE), n); }
int posix_memalign(void **out, size_t al, size_t n) {
    bump(n);
    void *p = __libc_memalign(al, n);
    if (!p) return 12; /* ENOMEM */
    *out = p;
    return 0;
}
