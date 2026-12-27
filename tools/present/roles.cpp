// SPDX-License-Identifier: GPL-3.0-or-later
// Build using clang-cl for MSVC NGXParameter overload ordering.
struct ID3D11Resource;
struct ID3D12Resource;
using NGXResult = unsigned;
constexpr unsigned NGX_SUCCESS = 1;
#include "parameter.inc"
extern "C" void *role(NGXParameter *p, const char *key) {
  return p->GetOr<ID3D12Resource *>(key, nullptr);
}
