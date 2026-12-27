// SPDX-License-Identifier: GPL-3.0-or-later
// Local lab only. Raw handles must be replaced before sharing.
static FILE *graph() {
  static FILE *f = []() -> FILE * {
    const char *dir = getenv("XEFG_TRACE_DIR");
    if (!dir || !getenv("XEFG_CHAIN") || strcmp(getenv("XEFG_CHAIN"), "1"))
      return nullptr;
    char path[4096];
    snprintf(path, sizeof path, "%s/graph-%d.csv", dir, getpid());
    auto out = fopen(path, "wx");
    if (out)
      setvbuf(out, nullptr, _IOFBF, 1024 * 1024);
    return out;
  }();
  return f;
}
template <class H> static uint64_t id(H v) { return (uint64_t)v; }
static void event(const char *kind, uint64_t a, uint64_t b = 0, uint64_t c = 0,
                  uint64_t d = 0, uint64_t e = 0, uint64_t t = 0) {
  if (auto out = graph())
    fprintf(out, "%lu,%s,%lu,%lu,%lu,%lu,%lu\n", t ? t : now(), kind, a, b, c,
            d, e);
}
namespace memtrace { static void who(const char*,uint64_t); }
namespace four {
static void dump(uint64_t, const VkSubmitInfo2 &);
}
static void batchTrace(VkQueue q, uint32_t n, const VkSubmitInfo2 *s) {
  if (!graph())
    return;
  for (unsigned i = 0; i < n; i++) {
    const auto &a = s[i];
    auto t = now();
    if (!i)
      firstBatchNs = t;
    four::dump(t, a);
    memtrace::who("submitter", t);
    event("submit", id(q), a.commandBufferInfoCount, a.waitSemaphoreInfoCount,
          a.signalSemaphoreInfoCount, i, t);
    for (unsigned j = 0; j < a.waitSemaphoreInfoCount; j++) {
      auto w = a.pWaitSemaphoreInfos[j];
      event("wait", id(q), id(w.semaphore), w.value, w.stageMask, 0, t);
    }
    for (unsigned j = 0; j < a.commandBufferInfoCount; j++)
      event("cmd", id(q), id(a.pCommandBufferInfos[j].commandBuffer), j, 0, 0,
            t);
    for (unsigned j = 0; j < a.signalSemaphoreInfoCount; j++) {
      auto w = a.pSignalSemaphoreInfos[j];
      event("signal", id(q), id(w.semaphore), w.value, w.stageMask, 0, t);
    }
  }
}
template <class F, class H> static F nextCall(H h, const char *name) {
  auto data = device(key(h));
  return reinterpret_cast<F>(data.get(data.handle, name));
}
#include "memory.inc"
#include "four.inc"
static VkResult VKAPI_CALL beginTrace(VkCommandBuffer b,
                                      const VkCommandBufferBeginInfo *p) {
  auto r = nextCall<PFN_vkBeginCommandBuffer>(b, "vkBeginCommandBuffer")(b, p);
  if (!r) {
    four::clear(b);
    event("begin", id(b));
  }
  return r;
}
static void copyWorker(VkCommandBuffer b, VkExtent3D size) {
  static const bool trace = getenv("XEFG_COPY_WORKER") &&
      !strcmp(getenv("XEFG_COPY_WORKER"), "1");
  if (!trace || size.width != 2560 || size.height != 1440)
    return;
  char name[16] = {};
  pthread_getname_np(pthread_self(), name, sizeof(name));
  timespec cpu{};
  clock_gettime(CLOCK_THREAD_CPUTIME_ID, &cpu);
  event("recorder", id(b), gettid(), !strncmp(name, "nv.sl.dlss_g", 12),
        cpu.tv_sec * 1000000000ull + cpu.tv_nsec);
}
static void VKAPI_CALL copyTrace(VkCommandBuffer b, VkImage a, VkImageLayout al,
                                 VkImage z, VkImageLayout zl, uint32_t n,
                                 const VkImageCopy *p) {
  if (four::enabled())
    four::ops(b).push_back({42, id(a), id(z), n, 0, 0, 0, 0});
  if (n) copyWorker(b, p->extent);
  if (n)
    event("copy", id(b), id(a), id(z), p->extent.width, p->extent.height);
  nextCall<PFN_vkCmdCopyImage>(b, "vkCmdCopyImage")(b, a, al, z, zl, n, p);
}
static void VKAPI_CALL blitTrace(VkCommandBuffer b, VkImage a, VkImageLayout al,
                                 VkImage z, VkImageLayout zl, uint32_t n,
                                 const VkImageBlit *p, VkFilter f) {
  if (four::enabled())
    four::ops(b).push_back({43, id(a), id(z), n, 0, 0, 0, 0});
  if (n)
    event("blit", id(b), id(a), id(z), p->dstOffsets[1].x, p->dstOffsets[1].y);
  nextCall<PFN_vkCmdBlitImage>(b, "vkCmdBlitImage")(b, a, al, z, zl, n, p, f);
}
static void VKAPI_CALL copy2Trace(VkCommandBuffer b,
                                  const VkCopyImageInfo2 *p) {
  if (four::enabled())
    four::ops(b).push_back(
        {42, id(p->srcImage), id(p->dstImage), p->regionCount, 0, 0, 0, 0});
  if (p->regionCount) copyWorker(b, p->pRegions->extent);
  if (p->regionCount)
    event("copy", id(b), id(p->srcImage), id(p->dstImage),
          p->pRegions->extent.width, p->pRegions->extent.height);
  nextCall<PFN_vkCmdCopyImage2>(b, "vkCmdCopyImage2")(b, p);
}
static void VKAPI_CALL blit2Trace(VkCommandBuffer b,
                                  const VkBlitImageInfo2 *p) {
  if (four::enabled())
    four::ops(b).push_back(
        {43, id(p->srcImage), id(p->dstImage), p->regionCount, 0, 0, 0, 0});
  if (p->regionCount)
    event("blit", id(b), id(p->srcImage), id(p->dstImage),
          p->pRegions->dstOffsets[1].x, p->pRegions->dstOffsets[1].y);
  nextCall<PFN_vkCmdBlitImage2>(b, "vkCmdBlitImage2")(b, p);
}
static VkResult VKAPI_CALL acquireTrace(VkDevice d, VkSwapchainKHR s,
                                        uint64_t t, VkSemaphore sem, VkFence f,
                                        uint32_t *i) {
  const auto entered = now();
  memtrace::who("caller", entered);
  auto r = nextCall<PFN_vkAcquireNextImageKHR>(d, "vkAcquireNextImageKHR")(
      d, s, t, sem, f, i);
  if (r == VK_SUCCESS || r == VK_SUBOPTIMAL_KHR)
    event("acquire", id(sem), id(s), *i, entered);
  return r;
}
static VkResult VKAPI_CALL acquire2Trace(VkDevice d,
                                         const VkAcquireNextImageInfoKHR *p,
                                         uint32_t *i) {
  const auto entered = now();
  memtrace::who("caller", entered);
  auto r = nextCall<PFN_vkAcquireNextImage2KHR>(d, "vkAcquireNextImage2KHR")(
      d, p, i);
  if (r == VK_SUCCESS || r == VK_SUBOPTIMAL_KHR)
    event("acquire", id(p->semaphore), id(p->swapchain), *i, entered);
  return r;
}
static VkResult VKAPI_CALL imagesTrace(VkDevice d, VkSwapchainKHR s,
                                       uint32_t *n, VkImage *p) {
  auto r = nextCall<PFN_vkGetSwapchainImagesKHR>(d, "vkGetSwapchainImagesKHR")(
      d, s, n, p);
  if (!r && p)
    for (unsigned i = 0; i < *n; i++)
      event("swapimg", id(s), i, id(p[i]));
  return r;
}
static VkResult VKAPI_CALL createSemTrace(VkDevice d,
                                          const VkSemaphoreCreateInfo *p,
                                          const VkAllocationCallbacks *a,
                                          VkSemaphore *h) {
  auto r = nextCall<PFN_vkCreateSemaphore>(d, "vkCreateSemaphore")(d, p, a, h);
  if (!r) {
    uint64_t type = 0, base = 0;
    for (auto v = (const VkBaseInStructure *)p->pNext; v; v = v->pNext)
      if (v->sType == VK_STRUCTURE_TYPE_SEMAPHORE_TYPE_CREATE_INFO) {
        auto info = (const VkSemaphoreTypeCreateInfo *)v;
        type = info->semaphoreType;
        base = info->initialValue;
      }
    event("sem", id(*h), type, base);
  }
  return r;
}
static VkResult VKAPI_CALL hostTrace(VkDevice d,
                                     const VkSemaphoreSignalInfo *p) {
  auto t = now();
  auto r = nextCall<PFN_vkSignalSemaphore>(d, "vkSignalSemaphore")(d, p);
  if (!r)
    event("host", 0, id(p->semaphore), p->value, 0, 0, t);
  return r;
}
static void legacyTrace(VkQueue q, uint32_t n, const VkSubmitInfo *s) {
  if (!graph())
    return;
  for (unsigned i = 0; i < n; i++) {
    const auto &a = s[i];
    auto t = now();
    if (!i)
      firstBatchNs = t;
    const VkTimelineSemaphoreSubmitInfo *ti = nullptr;
    for (auto p = (const VkBaseInStructure *)a.pNext; p; p = p->pNext)
      if (p->sType == VK_STRUCTURE_TYPE_TIMELINE_SEMAPHORE_SUBMIT_INFO)
        ti = (const VkTimelineSemaphoreSubmitInfo *)p;
    event("legacy", id(q), a.commandBufferCount, a.waitSemaphoreCount,
          a.signalSemaphoreCount, i, t);
    for (unsigned j = 0; j < a.waitSemaphoreCount; j++)
      event("wait", id(q), id(a.pWaitSemaphores[j]),
            ti && j < ti->waitSemaphoreValueCount ? ti->pWaitSemaphoreValues[j]
                                                  : 0,
            a.pWaitDstStageMask[j], 0, t);
    for (unsigned j = 0; j < a.commandBufferCount; j++)
      event("cmd", id(q), id(a.pCommandBuffers[j]), j, 0, 0, t);
    for (unsigned j = 0; j < a.signalSemaphoreCount; j++)
      event("signal", id(q), id(a.pSignalSemaphores[j]),
            ti && j < ti->signalSemaphoreValueCount
                ? ti->pSignalSemaphoreValues[j]
                : 0,
            0, 0, t);
  }
}
