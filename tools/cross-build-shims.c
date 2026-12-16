/* Minimal compiler-runtime shims needed by the Linux clang-cl cross-build.
 * __movsb is normally provided by MSVC's inline intrinsics; lld-link on Linux
 * needs an out-of-line definition for the few places that emit a call to it. */
#include <stddef.h>

void __movsb(unsigned char* dst, const unsigned char* src, size_t count)
{
    for (size_t i = 0; i < count; ++i)
        dst[i] = src[i];
}
