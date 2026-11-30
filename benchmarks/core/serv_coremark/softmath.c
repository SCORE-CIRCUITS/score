#include <stdint.h>

/* Pure RV32I integer math helpers so linking avoids RVC instructions in libgcc.a. */
uint32_t __mulsi3(uint32_t a, uint32_t b) {
    uint32_t res = 0;
    while (b) {
        if (b & 1u) {
            res += a;
        }
        a <<= 1;
        b >>= 1;
    }
    return res;
}

uint32_t __udivsi3(uint32_t n, uint32_t d) {
    uint32_t q = 0;
    uint32_t r = 0;
    if (d == 0u) {
        return 0xFFFFFFFFu;
    }
    for (int i = 31; i >= 0; i--) {
        r = (r << 1) | ((n >> i) & 1u);
        if (r >= d) {
            r -= d;
            q |= (1u << i);
        }
    }
    return q;
}

uint32_t __umodsi3(uint32_t n, uint32_t d) {
    uint32_t r = 0;
    if (d == 0u) {
        return n;
    }
    for (int i = 31; i >= 0; i--) {
        r = (r << 1) | ((n >> i) & 1u);
        if (r >= d) {
            r -= d;
        }
    }
    return r;
}

int32_t __divsi3(int32_t a, int32_t b) {
    uint32_t ua = (a < 0) ? (0u - (uint32_t)a) : (uint32_t)a;
    uint32_t ub = (b < 0) ? (0u - (uint32_t)b) : (uint32_t)b;
    uint32_t q = __udivsi3(ua, ub);
    return ((a < 0) ^ (b < 0)) ? -(int32_t)q : (int32_t)q;
}

int32_t __modsi3(int32_t a, int32_t b) {
    uint32_t ua = (a < 0) ? (0u - (uint32_t)a) : (uint32_t)a;
    uint32_t ub = (b < 0) ? (0u - (uint32_t)b) : (uint32_t)b;
    uint32_t r = __umodsi3(ua, ub);
    return (a < 0) ? -(int32_t)r : (int32_t)r;
}
