// SPDX-License-Identifier: GPL-3.0-or-later
// Private single-device lab. Never distribute the raw graph.
namespace memtrace {
static bool active() {
  static bool on = getenv("XEFG_MEMORY") && !strcmp(getenv("XEFG_MEMORY"), "1");
  return on;
}
static void who(const char *kind, uint64_t t) {
  if (!active())
    return;
  char name[16] = {};
  pthread_getname_np(pthread_self(), name, sizeof(name));
  uint64_t a, b;
  memcpy(&a, name, 8);
  memcpy(&b, name + 8, 8);
  event(kind, gettid(), a, b, 0, 0, t);
}
static void image(VkDevice d, VkImage i, VkDeviceMemory m, VkDeviceSize off) {
  VkMemoryRequirements req{};
  nextCall<PFN_vkGetImageMemoryRequirements>(d, "vkGetImageMemoryRequirements")(
      d, i, &req);
  event("imem", id(i), id(m), off, req.size);
}
static VkResult VKAPI_CALL bind(VkDevice d, VkImage i, VkDeviceMemory m,
                                VkDeviceSize off) {
  auto r =
      nextCall<PFN_vkBindImageMemory>(d, "vkBindImageMemory")(d, i, m, off);
  if (!r)
    image(d, i, m, off);
  return r;
}
static VkResult VKAPI_CALL bind2(VkDevice d, uint32_t n,
                                 const VkBindImageMemoryInfo *p) {
  auto r = nextCall<PFN_vkBindImageMemory2>(d, "vkBindImageMemory2")(d, n, p);
  if (!r)
    for (unsigned j = 0; j < n; j++)
      image(d, p[j].image, p[j].memory, p[j].memoryOffset);
  return r;
}
static VkResult VKAPI_CALL buf(VkDevice d, VkBuffer b, VkDeviceMemory m,
                               VkDeviceSize off) {
  auto r =
      nextCall<PFN_vkBindBufferMemory>(d, "vkBindBufferMemory")(d, b, m, off);
  if (!r)
    event("bmem", id(b), id(m), off);
  return r;
}
static VkResult VKAPI_CALL buf2(VkDevice d, uint32_t n,
                                const VkBindBufferMemoryInfo *p) {
  auto r = nextCall<PFN_vkBindBufferMemory2>(d, "vkBindBufferMemory2")(d, n, p);
  if (!r)
    for (unsigned j = 0; j < n; j++)
      event("bmem", id(p[j].buffer), id(p[j].memory), p[j].memoryOffset);
  return r;
}
static VkDeviceAddress VKAPI_CALL address(VkDevice d,
                                          const VkBufferDeviceAddressInfo *p) {
  auto a = nextCall<PFN_vkGetBufferDeviceAddress>(
      d, "vkGetBufferDeviceAddress")(d, p);
  event("addr", id(p->buffer), a);
  return a;
}
static VkResult VKAPI_CALL view(VkDevice d, const VkImageViewCreateInfo *p,
                                const VkAllocationCallbacks *a,
                                VkImageView *v) {
  auto r = nextCall<PFN_vkCreateImageView>(d, "vkCreateImageView")(d, p, a, v);
  if (!r)
    event("view", id(*v), id(p->image));
  return r;
}
static void VKAPI_CALL rendering(VkCommandBuffer b, const VkRenderingInfo *p) {
  for (unsigned i = 0; i < p->colorAttachmentCount; i++) {
    auto &a = p->pColorAttachments[i];
    event("attachment", id(b), id(a.imageView), id(a.resolveImageView));
  }
  if (p->pDepthAttachment)
    event("attachment", id(b), id(p->pDepthAttachment->imageView));
  nextCall<PFN_vkCmdBeginRendering>(b, "vkCmdBeginRendering")(b, p);
}
static void VKAPI_CALL getdesc(VkDevice d, const VkDescriptorGetInfoEXT *p,
                               size_t n, void *v) {
  nextCall<PFN_vkGetDescriptorEXT>(d, "vkGetDescriptorEXT")(d, p, n, v);
  auto a = p->type == VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE   ? p->data.pSampledImage
           : p->type == VK_DESCRIPTOR_TYPE_STORAGE_IMAGE ? p->data.pStorageImage
                                                         : nullptr;
  if (a)
    event("descview", id(a->imageView), p->type, id(v));
}
#ifdef VK_EXT_descriptor_heap
static VkResult VKAPI_CALL write(VkDevice d, uint32_t n,
                                 const VkResourceDescriptorInfoEXT *p,
                                 const VkHostAddressRangeEXT *out) {
  auto r = nextCall<PFN_vkWriteResourceDescriptorsEXT>(
      d, "vkWriteResourceDescriptorsEXT")(d, n, p, out);
  if (!r)
    for (unsigned i = 0; i < n; i++) {
      auto &x = p[i];
      if ((x.type == VK_DESCRIPTOR_TYPE_SAMPLED_IMAGE ||
           x.type == VK_DESCRIPTOR_TYPE_STORAGE_IMAGE) &&
          x.data.pImage && x.data.pImage->pView)
        event("desc", id(x.data.pImage->pView->image), x.type,
              id(out[i].address), out[i].size);
    }
  return r;
}
static void VKAPI_CALL heap(VkCommandBuffer b, const VkBindHeapInfoEXT *p) {
  event("heap", id(b), p->heapRange.address, p->heapRange.size);
  nextCall<PFN_vkCmdBindResourceHeapEXT>(b, "vkCmdBindResourceHeapEXT")(b, p);
}
#endif
static VkResult VKAPI_CALL map1(VkDevice d, VkDeviceMemory m, VkDeviceSize o,
                                VkDeviceSize s, VkMemoryMapFlags f, void **p) {
  auto r = nextCall<PFN_vkMapMemory>(d, "vkMapMemory")(d, m, o, s, f, p);
  if (!r)
    event("mapped", id(m), id(*p), o, s);
  return r;
}
static VkResult VKAPI_CALL map2(VkDevice d, const VkMemoryMapInfoKHR *i,
                                void **p) {
  auto r = nextCall<PFN_vkMapMemory2KHR>(d, "vkMapMemory2KHR")(d, i, p);
  if (!r)
    event("mapped", id(i->memory), id(*p), i->offset, i->size);
  return r;
}
static PFN_vkVoidFunction hook(const char *n) {
#define M(s, f)                                                                \
  if (!strcmp(n, "vk" #s))                                                     \
  return (PFN_vkVoidFunction)f
  M(BindImageMemory, bind);
  M(BindImageMemory2, bind2);
  M(BindImageMemory2KHR, bind2);
  M(BindBufferMemory, buf);
  M(BindBufferMemory2, buf2);
  M(BindBufferMemory2KHR, buf2);
  M(GetBufferDeviceAddress, address);
  M(GetBufferDeviceAddressKHR, address);
  M(MapMemory, map1);
  M(MapMemory2KHR, map2);
  M(CreateImageView, view);
  M(GetDescriptorEXT, getdesc);
#ifdef VK_EXT_descriptor_heap
  M(WriteResourceDescriptorsEXT, write);
  M(CmdBindResourceHeapEXT, heap);
#endif
#undef M
  return nullptr;
}
} // namespace memtrace
