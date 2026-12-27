// SPDX-License-Identifier: GPL-3.0-or-later
// Optional single-device RADV diagnostics. No shader code is saved.
namespace four {
static bool enabled() {
  static bool v = getenv("XEFG_BATCH4") && !strcmp(getenv("XEFG_BATCH4"), "1");
  return v;
}
static FILE *openFile(const char *kind) {
  if (!graph() || !enabled())
    return nullptr;
  char path[4096];
  snprintf(path, sizeof path, "%s/%s-%d.bin", getenv("XEFG_TRACE_DIR"), kind,
           getpid());
  return fopen(path, "wbx");
}
struct Op {
  uint64_t k, a, b, c, d, e, f, g;
};
using Ops = std::vector<Op>;
static std::mutex buffersLock;
static std::map<VkCommandBuffer, Ops> buffers;
static Ops &ops(VkCommandBuffer b) {
  // Vulkan requires external synchronization of each buffer during recording.
  thread_local VkCommandBuffer prev{};
  thread_local Ops *v = nullptr;
  if (b != prev) {
    std::lock_guard guard(buffersLock);
    v = &buffers[b];
    prev = b;
  }
  return *v;
}
static void clear(VkCommandBuffer b) {
  if (enabled())
    ops(b).clear();
}
static void dump(uint64_t t, const VkSubmitInfo2 &a) {
  if (!enabled() || !a.commandBufferInfoCount)
    return;
  static FILE *out = openFile("ops");
  if (!out)
    return;
  std::lock_guard guard(buffersLock);
  for (unsigned j = 0; j < a.commandBufferInfoCount; j++) {
    auto b = a.pCommandBufferInfos[j].commandBuffer;
    const auto &v = buffers[b];
    uint64_t header[] = {t, id(b), j, v.size()};
    fwrite(header, sizeof header, 1, out);
    if (!v.empty())
      fwrite(v.data(), sizeof(Op), v.size(), out);
  }
}
template <int Entry, class T, class H>
static T dispatch(H b, const char *name) {
  // Cache the downstream procedure per dispatch table and entry point.
  thread_local void *last = nullptr;
  thread_local T v = nullptr;
  if (last != key(b)) {
    last = key(b);
    v = nextCall<T>(b, name);
  }
  return v;
}
struct Shader {
  uint64_t hash = 0, bytes = 0, localX = 0, localY = 0, localZ = 0;
};
static std::map<VkShaderModule, Shader> modules;
static std::mutex metaLock;
static uint64_t hashBytes(const void *data, size_t size) {
  uint64_t v = 14695981039346656037ull;
  auto bytes = static_cast<const uint8_t *>(data);
  for (size_t i = 0; i < size; i++)
    v = (v ^ bytes[i]) * 1099511628211ull;
  return v;
}
static Shader fingerprint(const VkShaderModuleCreateInfo *p) {
  Shader x{};
  if (!p->pCode || !p->codeSize)
    return x;
  x.hash = hashBytes(p->pCode, p->codeSize);
  x.bytes = p->codeSize;
  auto w = p->pCode;
  for (size_t i = 5; i < p->codeSize / 4;) {
    unsigned len = w[i] >> 16;
    if (!len || i + len > p->codeSize / 4)
      break;
    if ((w[i] & 65535) == 16 && len == 6 && w[i + 2] == 17) {
      x.localX = w[i + 3];
      x.localY = w[i + 4];
      x.localZ = w[i + 5];
    }
    i += len;
  }
  return x;
}
static VkResult VKAPI_CALL module(VkDevice d, const VkShaderModuleCreateInfo *p,
                                  const VkAllocationCallbacks *a,
                                  VkShaderModule *out) {
  auto r = nextCall<PFN_vkCreateShaderModule>(d, "vkCreateShaderModule")(
      d, p, a, out);
  if (!r) {
    auto m = fingerprint(p);
    std::lock_guard l(metaLock);
    modules[*out] = m;
  }
  return r;
}
static void pipeline(VkPipeline h, unsigned n,
                     const VkPipelineShaderStageCreateInfo *st,
                     const void *next) {
  static FILE *out = openFile("shaders");
  if (!out || !h)
    return;
  std::lock_guard l(metaLock);
  auto t = now();
  for (unsigned i = 0; i < n; i++) {
    auto &s = st[i];
    Shader m = modules[s.module];
    for (auto v = (const VkBaseInStructure *)s.pNext; v; v = v->pNext) {
      if (v->sType == VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO)
        m = fingerprint((const VkShaderModuleCreateInfo *)v);
      if (v->sType ==
          VK_STRUCTURE_TYPE_PIPELINE_SHADER_STAGE_MODULE_IDENTIFIER_CREATE_INFO_EXT) {
        auto z = (const VkPipelineShaderStageModuleIdentifierCreateInfoEXT *)v;
        if (z->identifierSize)
          m.hash = hashBytes(z->pIdentifier, z->identifierSize);
      }
    }
    fprintf(out, "%lu,%lu,%u,%016lx,%lu,%lu,%lu,%lu,%.90s\n", t, id(h), s.stage,
            m.hash, m.bytes, m.localX, m.localY, m.localZ,
            s.pName ? s.pName : "-");
  }
  for (auto v = (const VkBaseInStructure *)next; v; v = v->pNext)
    if (v->sType == VK_STRUCTURE_TYPE_PIPELINE_LIBRARY_CREATE_INFO_KHR) {
      auto info = (const VkPipelineLibraryCreateInfoKHR *)v;
      for (unsigned j = 0; j < info->libraryCount; j++)
        fprintf(out, "%lu,%lu,0,%lu,0,0,0,0,lib\n", t, id(h),
                id(info->pLibraries[j]));
    }
}
static VkResult VKAPI_CALL compute(VkDevice d, VkPipelineCache c, uint32_t n,
                                   const VkComputePipelineCreateInfo *p,
                                   const VkAllocationCallbacks *a,
                                   VkPipeline *out) {
  auto r = nextCall<PFN_vkCreateComputePipelines>(
      d, "vkCreateComputePipelines")(d, c, n, p, a, out);
  if (r == VK_SUCCESS)
    for (unsigned i = 0; i < n; i++)
      pipeline(out[i], 1, &p[i].stage, p[i].pNext);
  return r;
}
static VkResult VKAPI_CALL graphics(VkDevice d, VkPipelineCache c, uint32_t n,
                                    const VkGraphicsPipelineCreateInfo *p,
                                    const VkAllocationCallbacks *a,
                                    VkPipeline *out) {
  auto r = nextCall<PFN_vkCreateGraphicsPipelines>(
      d, "vkCreateGraphicsPipelines")(d, c, n, p, a, out);
  if (r == VK_SUCCESS)
    for (unsigned i = 0; i < n; i++)
      pipeline(out[i], p[i].stageCount, p[i].pStages, p[i].pNext);
  return r;
}
static void VKAPI_CALL bind(VkCommandBuffer b, VkPipelineBindPoint bp,
                            VkPipeline p) {
  ops(b).push_back({1, bp, id(p), now(), 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdBindPipeline>(b, "vkCmdBindPipeline")(b, bp, p);
}
static void VKAPI_CALL barrier(VkCommandBuffer b, const VkDependencyInfo *p) {
  auto &v = ops(b);
  v.push_back({10, p->memoryBarrierCount, p->bufferMemoryBarrierCount,
               p->imageMemoryBarrierCount, p->dependencyFlags, 0, 0, 0});
  for (unsigned i = 0; i < p->memoryBarrierCount; i++) {
    auto &x = p->pMemoryBarriers[i];
    v.push_back({11, 0, x.srcStageMask, x.dstStageMask, x.srcAccessMask,
                 x.dstAccessMask, 0, 0});
  }
  for (unsigned i = 0; i < p->bufferMemoryBarrierCount; i++) {
    auto &x = p->pBufferMemoryBarriers[i];
    v.push_back({12, id(x.buffer), x.srcStageMask, x.dstStageMask,
                 x.srcAccessMask, x.dstAccessMask, x.srcQueueFamilyIndex,
                 x.dstQueueFamilyIndex});
  }
  for (unsigned i = 0; i < p->imageMemoryBarrierCount; i++) {
    auto &x = p->pImageMemoryBarriers[i];
    v.push_back({13, id(x.image), x.srcStageMask, x.dstStageMask,
                 x.srcAccessMask, x.dstAccessMask, uint64_t(x.oldLayout),
                 uint64_t(x.newLayout)});
    if (x.srcQueueFamilyIndex != x.dstQueueFamilyIndex)
      v.push_back({14, id(x.image), x.srcQueueFamilyIndex,
                   x.dstQueueFamilyIndex, 0, 0, 0, 0});
  }
  dispatch<__LINE__, PFN_vkCmdPipelineBarrier2>(b, "vkCmdPipelineBarrier2")(b,
                                                                            p);
}
static void VKAPI_CALL CmdDispatch(VkCommandBuffer z, uint32_t a, uint32_t b,
                                   uint32_t c) {
  ops(z).push_back({2, a, b, c, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdDispatch>(z, "vkCmdDispatch")(z, a, b, c);
}
static void VKAPI_CALL CmdDispatchIndirect(VkCommandBuffer z, VkBuffer a,
                                           VkDeviceSize b) {
  ops(z).push_back({3, id(a), b, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdDispatchIndirect>(z, "vkCmdDispatchIndirect")(
      z, a, b);
}
static void VKAPI_CALL CmdDispatchBase(VkCommandBuffer z, uint32_t a,
                                       uint32_t b, uint32_t c, uint32_t d,
                                       uint32_t e, uint32_t f) {
  ops(z).push_back({4, a, b, c, d, e, f, 0});
  dispatch<__LINE__, PFN_vkCmdDispatchBase>(z, "vkCmdDispatchBase")(z, a, b, c,
                                                                    d, e, f);
}
static void VKAPI_CALL CmdDraw(VkCommandBuffer z, uint32_t a, uint32_t b,
                               uint32_t c, uint32_t d) {
  ops(z).push_back({5, a, b, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdDraw>(z, "vkCmdDraw")(z, a, b, c, d);
}
static void VKAPI_CALL CmdDrawIndexed(VkCommandBuffer z, uint32_t a, uint32_t b,
                                      uint32_t c, int32_t d, uint32_t e) {
  ops(z).push_back({6, a, b, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdDrawIndexed>(z, "vkCmdDrawIndexed")(z, a, b, c, d,
                                                                  e);
}
static void VKAPI_CALL CmdDrawIndirect(VkCommandBuffer z, VkBuffer a,
                                       VkDeviceSize b, uint32_t c, uint32_t d) {
  ops(z).push_back({7, id(a), b, c, d, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdDrawIndirect>(z, "vkCmdDrawIndirect")(z, a, b, c,
                                                                    d);
}
static void VKAPI_CALL CmdDrawIndirectCount(VkCommandBuffer z, VkBuffer a,
                                            VkDeviceSize b, VkBuffer c,
                                            VkDeviceSize d, uint32_t e,
                                            uint32_t f) {
  ops(z).push_back({15, id(a), b, id(c), d, e, f, 0});
  dispatch<__LINE__, PFN_vkCmdDrawIndirectCount>(z, "vkCmdDrawIndirectCount")(
      z, a, b, c, d, e, f);
}
static void VKAPI_CALL CmdDrawIndexedIndirect(VkCommandBuffer z, VkBuffer a,
                                              VkDeviceSize b, uint32_t c,
                                              uint32_t d) {
  ops(z).push_back({8, id(a), b, c, d, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdDrawIndexedIndirect>(
      z, "vkCmdDrawIndexedIndirect")(z, a, b, c, d);
}
static void VKAPI_CALL CmdDrawIndexedIndirectCount(VkCommandBuffer z,
                                                   VkBuffer a, VkDeviceSize b,
                                                   VkBuffer c, VkDeviceSize d,
                                                   uint32_t e, uint32_t f) {
  ops(z).push_back({16, id(a), b, id(c), d, e, f, 0});
  dispatch<__LINE__, PFN_vkCmdDrawIndexedIndirectCount>(
      z, "vkCmdDrawIndexedIndirectCount")(z, a, b, c, d, e, f);
}
static void VKAPI_CALL CmdExecuteCommands(VkCommandBuffer z, uint32_t a,
                                          const VkCommandBuffer *b) {
  ops(z).push_back({9, a, 0, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdExecuteCommands>(z, "vkCmdExecuteCommands")(z, a,
                                                                          b);
}
static void VKAPI_CALL CmdPipelineBarrier(
    VkCommandBuffer z, VkPipelineStageFlags a, VkPipelineStageFlags b,
    VkDependencyFlags c, uint32_t d, const VkMemoryBarrier *e, uint32_t f,
    const VkBufferMemoryBarrier *g, uint32_t h, const VkImageMemoryBarrier *i) {
  ops(z).push_back({17, a, b, c, d, f, h, 0});
  dispatch<__LINE__, PFN_vkCmdPipelineBarrier>(z, "vkCmdPipelineBarrier")(
      z, a, b, c, d, e, f, g, h, i);
}
static void VKAPI_CALL CmdCopyBuffer(VkCommandBuffer z, VkBuffer a, VkBuffer b,
                                     uint32_t c, const VkBufferCopy *d) {
  ops(z).push_back({20, id(a), id(b), c, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdCopyBuffer>(z, "vkCmdCopyBuffer")(z, a, b, c, d);
}
static void VKAPI_CALL CmdCopyBufferToImage(VkCommandBuffer z, VkBuffer a,
                                            VkImage b, VkImageLayout c,
                                            uint32_t d,
                                            const VkBufferImageCopy *e) {
  ops(z).push_back({21, id(a), id(b), d, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdCopyBufferToImage>(z, "vkCmdCopyBufferToImage")(
      z, a, b, c, d, e);
}
static void VKAPI_CALL CmdCopyImageToBuffer(VkCommandBuffer z, VkImage a,
                                            VkImageLayout b, VkBuffer c,
                                            uint32_t d,
                                            const VkBufferImageCopy *e) {
  ops(z).push_back({22, id(a), id(c), d, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdCopyImageToBuffer>(z, "vkCmdCopyImageToBuffer")(
      z, a, b, c, d, e);
}
static void VKAPI_CALL CmdResolveImage(VkCommandBuffer z, VkImage a,
                                       VkImageLayout b, VkImage c,
                                       VkImageLayout d, uint32_t e,
                                       const VkImageResolve *f) {
  ops(z).push_back({23, id(a), id(c), e, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdResolveImage>(z, "vkCmdResolveImage")(z, a, b, c,
                                                                    d, e, f);
}
static void VKAPI_CALL CmdCopyBuffer2(VkCommandBuffer z,
                                      const VkCopyBufferInfo2 *a) {
  ops(z).push_back(
      {24, id(a->srcBuffer), id(a->dstBuffer), a->regionCount, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdCopyBuffer2>(z, "vkCmdCopyBuffer2")(z, a);
}
static void VKAPI_CALL
CmdCopyBufferToImage2(VkCommandBuffer z, const VkCopyBufferToImageInfo2 *a) {
  ops(z).push_back(
      {25, id(a->srcBuffer), id(a->dstImage), a->regionCount, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdCopyBufferToImage2>(z, "vkCmdCopyBufferToImage2")(
      z, a);
}
static void VKAPI_CALL
CmdCopyImageToBuffer2(VkCommandBuffer z, const VkCopyImageToBufferInfo2 *a) {
  ops(z).push_back(
      {26, id(a->srcImage), id(a->dstBuffer), a->regionCount, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdCopyImageToBuffer2>(z, "vkCmdCopyImageToBuffer2")(
      z, a);
}
static void VKAPI_CALL CmdResolveImage2(VkCommandBuffer z,
                                        const VkResolveImageInfo2 *a) {
  ops(z).push_back(
      {27, id(a->srcImage), id(a->dstImage), a->regionCount, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdResolveImage2>(z, "vkCmdResolveImage2")(z, a);
}
static void VKAPI_CALL CmdFillBuffer(VkCommandBuffer z, VkBuffer a,
                                     VkDeviceSize b, VkDeviceSize c,
                                     uint32_t d) {
  ops(z).push_back({28, id(a), b, c, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdFillBuffer>(z, "vkCmdFillBuffer")(z, a, b, c, d);
}
static void VKAPI_CALL CmdUpdateBuffer(VkCommandBuffer z, VkBuffer a,
                                       VkDeviceSize b, VkDeviceSize c,
                                       const void *d) {
  ops(z).push_back({29, id(a), b, c, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdUpdateBuffer>(z, "vkCmdUpdateBuffer")(z, a, b, c,
                                                                    d);
}
static void VKAPI_CALL CmdBeginRendering(VkCommandBuffer z,
                                         const VkRenderingInfo *a) {
  ops(z).push_back({30, a->renderArea.extent.width, a->renderArea.extent.height,
                    a->colorAttachmentCount, 0, 0, 0, 0});
  if (memtrace::active()) return memtrace::rendering(z,a);
  dispatch<__LINE__, PFN_vkCmdBeginRendering>(z, "vkCmdBeginRendering")(z, a);
}
static void VKAPI_CALL CmdClearColorImage(VkCommandBuffer z, VkImage a,
                                          VkImageLayout b,
                                          const VkClearColorValue *c,
                                          uint32_t d,
                                          const VkImageSubresourceRange *e) {
  ops(z).push_back({31, id(a), d, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdClearColorImage>(z, "vkCmdClearColorImage")(
      z, a, b, c, d, e);
}
static void VKAPI_CALL
CmdClearDepthStencilImage(VkCommandBuffer z, VkImage a, VkImageLayout b,
                          const VkClearDepthStencilValue *c, uint32_t d,
                          const VkImageSubresourceRange *e) {
  ops(z).push_back({32, id(a), d, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdClearDepthStencilImage>(
      z, "vkCmdClearDepthStencilImage")(z, a, b, c, d, e);
}
static void VKAPI_CALL CmdClearAttachments(VkCommandBuffer z, uint32_t a,
                                           const VkClearAttachment *b,
                                           uint32_t c, const VkClearRect *d) {
  ops(z).push_back({33, a, c, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdClearAttachments>(z, "vkCmdClearAttachments")(
      z, a, b, c, d);
}
static void VKAPI_CALL CmdTraceRaysKHR(VkCommandBuffer z,
                                       const VkStridedDeviceAddressRegionKHR *a,
                                       const VkStridedDeviceAddressRegionKHR *b,
                                       const VkStridedDeviceAddressRegionKHR *c,
                                       const VkStridedDeviceAddressRegionKHR *d,
                                       uint32_t e, uint32_t f, uint32_t g) {
  ops(z).push_back({34, e, f, g, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdTraceRaysKHR>(z, "vkCmdTraceRaysKHR")(z, a, b, c,
                                                                    d, e, f, g);
}
static void VKAPI_CALL CmdDrawMeshTasksEXT(VkCommandBuffer z, uint32_t a,
                                           uint32_t b, uint32_t c) {
  ops(z).push_back({35, a, b, c, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdDrawMeshTasksEXT>(z, "vkCmdDrawMeshTasksEXT")(
      z, a, b, c);
}
static void VKAPI_CALL CmdSetEvent2(VkCommandBuffer z, VkEvent a,
                                    const VkDependencyInfo *b) {
  ops(z).push_back({36, id(a), b->memoryBarrierCount,
                    b->bufferMemoryBarrierCount, b->imageMemoryBarrierCount, 0,
                    0, 0});
  dispatch<__LINE__, PFN_vkCmdSetEvent2>(z, "vkCmdSetEvent2")(z, a, b);
}
static void VKAPI_CALL CmdWaitEvents2(VkCommandBuffer z, uint32_t a,
                                      const VkEvent *b,
                                      const VkDependencyInfo *c) {
  ops(z).push_back({37, a, 0, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdWaitEvents2>(z, "vkCmdWaitEvents2")(z, a, b, c);
}
static void VKAPI_CALL CmdBindDescriptorSets(
    VkCommandBuffer z, VkPipelineBindPoint a, VkPipelineLayout b, uint32_t c,
    uint32_t d, const VkDescriptorSet *e, uint32_t f, const uint32_t *g) {
  ops(z).push_back({38, a, c, d, f, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdBindDescriptorSets>(z, "vkCmdBindDescriptorSets")(
      z, a, b, c, d, e, f, g);
}
static void VKAPI_CALL CmdBindDescriptorBuffersEXT(
    VkCommandBuffer z, uint32_t a, const VkDescriptorBufferBindingInfoEXT *b) {
  ops(z).push_back({39, a, 0, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdBindDescriptorBuffersEXT>(
      z, "vkCmdBindDescriptorBuffersEXT")(z, a, b);
}
static void VKAPI_CALL CmdSetDescriptorBufferOffsetsEXT(
    VkCommandBuffer z, VkPipelineBindPoint a, VkPipelineLayout b, uint32_t c,
    uint32_t d, const uint32_t *e, const VkDeviceSize *f) {
  ops(z).push_back({40, a, c, d, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdSetDescriptorBufferOffsetsEXT>(
      z, "vkCmdSetDescriptorBufferOffsetsEXT")(z, a, b, c, d, e, f);
}
static void VKAPI_CALL CmdBindShadersEXT(VkCommandBuffer z, uint32_t a,
                                         const VkShaderStageFlagBits *b,
                                         const VkShaderEXT *c) {
  ops(z).push_back({41, a, 0, 0, 0, 0, 0, 0});
  dispatch<__LINE__, PFN_vkCmdBindShadersEXT>(z, "vkCmdBindShadersEXT")(z, a, b,
                                                                        c);
}
static PFN_vkVoidFunction hook(const char *n) {
  if (!strcmp(n, "vkCreateShaderModule"))
    return (PFN_vkVoidFunction)module;
  if (!strcmp(n, "vkCreateComputePipelines"))
    return (PFN_vkVoidFunction)compute;
  if (!strcmp(n, "vkCreateGraphicsPipelines"))
    return (PFN_vkVoidFunction)graphics;
  if (!strcmp(n, "vkCmdBindPipeline"))
    return (PFN_vkVoidFunction)bind;
  if (!strcmp(n, "vkCmdPipelineBarrier2") ||
      !strcmp(n, "vkCmdPipelineBarrier2KHR"))
    return (PFN_vkVoidFunction)barrier;
  if (!strcmp(n, "vkCmdDispatch"))
    return (PFN_vkVoidFunction)CmdDispatch;
  if (!strcmp(n, "vkCmdDispatchIndirect"))
    return (PFN_vkVoidFunction)CmdDispatchIndirect;
  if (!strcmp(n, "vkCmdDispatchBase") || !strcmp(n, "vkCmdDispatchBaseKHR"))
    return (PFN_vkVoidFunction)CmdDispatchBase;
  if (!strcmp(n, "vkCmdDraw"))
    return (PFN_vkVoidFunction)CmdDraw;
  if (!strcmp(n, "vkCmdDrawIndexed"))
    return (PFN_vkVoidFunction)CmdDrawIndexed;
  if (!strcmp(n, "vkCmdDrawIndirect"))
    return (PFN_vkVoidFunction)CmdDrawIndirect;
  if (!strcmp(n, "vkCmdDrawIndirectCount") ||
      !strcmp(n, "vkCmdDrawIndirectCountKHR"))
    return (PFN_vkVoidFunction)CmdDrawIndirectCount;
  if (!strcmp(n, "vkCmdDrawIndexedIndirect"))
    return (PFN_vkVoidFunction)CmdDrawIndexedIndirect;
  if (!strcmp(n, "vkCmdDrawIndexedIndirectCount") ||
      !strcmp(n, "vkCmdDrawIndexedIndirectCountKHR"))
    return (PFN_vkVoidFunction)CmdDrawIndexedIndirectCount;
  if (!strcmp(n, "vkCmdExecuteCommands"))
    return (PFN_vkVoidFunction)CmdExecuteCommands;
  if (!strcmp(n, "vkCmdPipelineBarrier"))
    return (PFN_vkVoidFunction)CmdPipelineBarrier;
  if (!strcmp(n, "vkCmdCopyBuffer"))
    return (PFN_vkVoidFunction)CmdCopyBuffer;
  if (!strcmp(n, "vkCmdCopyBufferToImage"))
    return (PFN_vkVoidFunction)CmdCopyBufferToImage;
  if (!strcmp(n, "vkCmdCopyImageToBuffer"))
    return (PFN_vkVoidFunction)CmdCopyImageToBuffer;
  if (!strcmp(n, "vkCmdResolveImage"))
    return (PFN_vkVoidFunction)CmdResolveImage;
  if (!strcmp(n, "vkCmdCopyBuffer2") || !strcmp(n, "vkCmdCopyBuffer2KHR"))
    return (PFN_vkVoidFunction)CmdCopyBuffer2;
  if (!strcmp(n, "vkCmdCopyBufferToImage2") ||
      !strcmp(n, "vkCmdCopyBufferToImage2KHR"))
    return (PFN_vkVoidFunction)CmdCopyBufferToImage2;
  if (!strcmp(n, "vkCmdCopyImageToBuffer2") ||
      !strcmp(n, "vkCmdCopyImageToBuffer2KHR"))
    return (PFN_vkVoidFunction)CmdCopyImageToBuffer2;
  if (!strcmp(n, "vkCmdResolveImage2") || !strcmp(n, "vkCmdResolveImage2KHR"))
    return (PFN_vkVoidFunction)CmdResolveImage2;
  if (!strcmp(n, "vkCmdFillBuffer"))
    return (PFN_vkVoidFunction)CmdFillBuffer;
  if (!strcmp(n, "vkCmdUpdateBuffer"))
    return (PFN_vkVoidFunction)CmdUpdateBuffer;
  if (!strcmp(n, "vkCmdBeginRendering") || !strcmp(n, "vkCmdBeginRenderingKHR"))
    return (PFN_vkVoidFunction)CmdBeginRendering;
  if (!strcmp(n, "vkCmdClearColorImage"))
    return (PFN_vkVoidFunction)CmdClearColorImage;
  if (!strcmp(n, "vkCmdClearDepthStencilImage"))
    return (PFN_vkVoidFunction)CmdClearDepthStencilImage;
  if (!strcmp(n, "vkCmdClearAttachments"))
    return (PFN_vkVoidFunction)CmdClearAttachments;
  if (!strcmp(n, "vkCmdTraceRaysKHR"))
    return (PFN_vkVoidFunction)CmdTraceRaysKHR;
  if (!strcmp(n, "vkCmdDrawMeshTasksEXT"))
    return (PFN_vkVoidFunction)CmdDrawMeshTasksEXT;
  if (!strcmp(n, "vkCmdSetEvent2") || !strcmp(n, "vkCmdSetEvent2KHR"))
    return (PFN_vkVoidFunction)CmdSetEvent2;
  if (!strcmp(n, "vkCmdWaitEvents2") || !strcmp(n, "vkCmdWaitEvents2KHR"))
    return (PFN_vkVoidFunction)CmdWaitEvents2;
  if (!strcmp(n, "vkCmdBindDescriptorSets"))
    return (PFN_vkVoidFunction)CmdBindDescriptorSets;
  if (!strcmp(n, "vkCmdBindDescriptorBuffersEXT"))
    return (PFN_vkVoidFunction)CmdBindDescriptorBuffersEXT;
  if (!strcmp(n, "vkCmdSetDescriptorBufferOffsetsEXT"))
    return (PFN_vkVoidFunction)CmdSetDescriptorBufferOffsetsEXT;
  if (!strcmp(n, "vkCmdBindShadersEXT"))
    return (PFN_vkVoidFunction)CmdBindShadersEXT;
  return nullptr;
}
} // namespace four
