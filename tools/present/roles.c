// SPDX-License-Identifier: GPL-3.0-or-later
// ID3D12DXVKInteropDevice ABI from src/vulkan/Vkd3dInterop.h.
#define COBJMACROS
#include <d3d12.h>
#include <stdio.h>
#include <windows.h>
extern void *role(void *, const char *);
typedef unsigned (*Eval)(void *, void *, void *, void *);
static const IID iid = {0x39da4e09,
                        0xbd1c,
                        0x4198,
                        {0x9f, 0xae, 0x86, 0xbb, 0xe3, 0xbe, 0x41, 0xfd}};
static UINT64 image(IUnknown *dev, ID3D12Resource *r) {
  if (!r)
    return 0;
  typedef HRESULT (*Info)(IUnknown *, ID3D12Resource *, UINT64 *, UINT64 *);
  Info info = (Info)(*(void ***)dev)[10];
  UINT64 h = 0, offset = 0;
  return SUCCEEDED(info(dev, r, &h, &offset)) ? h : 0;
}
unsigned NVSDK_NGX_D3D12_EvaluateFeature(ID3D12GraphicsCommandList *cl, void *h,
                                         void *params, void *cb) {
  Eval run = (Eval)GetProcAddress(GetModuleHandleW(L"labcore.dll"),
                                  "NVSDK_NGX_D3D12_EvaluateFeature");
  if (!run)
    return 0xBAD00007;
  IUnknown *dev = NULL;
  if (params && cl &&
      SUCCEEDED(ID3D12GraphicsCommandList_GetDevice(cl, &iid, (void **)&dev))) {
    LARGE_INTEGER t;
    QueryPerformanceCounter(&t);
    UINT64 gen = image(dev, role(params, "DLSSG.OutputInterpolated"));
    UINT64 real = image(dev, role(params, "DLSSG.OutputReal"));
    UINT64 input = image(dev, role(params, "DLSSG.Backbuffer"));
    IUnknown_Release(dev);
    static FILE *f;
    if (!f)
      f = fopen("roles.csv", "w");
    if (f) {
      fprintf(f, "%llu,%llu,%llu,%llu\n", (unsigned long long)t.QuadPart, gen,
              real, input);
      fflush(f);
    }
  }
  return run(cl, h, params, cb);
}
