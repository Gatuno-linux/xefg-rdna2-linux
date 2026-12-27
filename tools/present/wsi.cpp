// SPDX-License-Identifier: GPL-3.0-or-later
// Process-local Vulkan layer. Only the presentation path is timed.
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <deque>
#include <map>
#include <mutex>
#include <string>
#include <thread>
#include <type_traits>
#include <unistd.h>
#include <unordered_map>
#include <vector>
#include <vulkan/vk_layer.h>
namespace {
std::mutex lock;
std::unordered_map<void *, PFN_vkGetInstanceProcAddr> instances;
struct Stamp;
struct Probe;
struct Device {
  PFN_vkGetDeviceProcAddr get;
  PFN_vkQueuePresentKHR present;
  PFN_vkCreateSwapchainKHR create;
  Probe *probe = nullptr;
  Stamp *stamp = nullptr;
  VkDevice handle{};
  PFN_vkQueueSubmit one = nullptr;
  PFN_vkQueueSubmit2 two = nullptr;
};
std::unordered_map<void *, Device> devices;
template <class T> void *key(T h) { return *reinterpret_cast<void **>(h); }
Device device(void *k) {
  std::lock_guard g(lock);
  return devices.at(k);
}
PFN_vkGetInstanceProcAddr instance(void *k) {
  std::lock_guard g(lock);
  return instances.at(k);
}
uint64_t now() {
  timespec t{};
  clock_gettime(CLOCK_MONOTONIC, &t);
  return uint64_t(t.tv_sec) * 1000000000 + t.tv_nsec;
}
void record(const char *kind, uint64_t t, uint64_t end, VkSwapchainKHR h,
            int code, uint32_t detail) {
  static FILE *out = []() -> FILE * {
    const char *dir = getenv("XEFG_TRACE_DIR");
    if (!dir)
      return nullptr;
    char name[4096];
    if (snprintf(name, sizeof(name), "%s/wsi-%d.csv", dir, getpid()) >=
        int(sizeof(name)))
      return nullptr;
    FILE *f = fopen(name, "wx");
    if (f)
      fprintf(f, "event,start_ns,end_ns,swapchain,result,detail\n");
    return f;
  }();
  if (out)
    fprintf(out, "%s,%lu,%lu,%p,%d,%u\n", kind, t, end, (void *)h, code,
            detail);
}
// Single-swapchain laboratory probe. The marker consumes the original
// binary waits and signals one relay per image, reused only on reacquire.
struct Probe {
  VkDevice d;
  PFN_vkGetDeviceProcAddr get;
  std::mutex m;
  std::condition_variable cv;
  struct Job {
    VkFence fence;
    uint64_t start;
    VkSwapchainKHR chain;
    uint32_t index;
  };
  std::deque<Job> jobs;
  std::map<std::pair<VkSwapchainKHR, uint32_t>, VkSemaphore> relays;
  bool stop = false;
  std::thread worker;
  template <class T> T fn(const char *name) {
    return reinterpret_cast<T>(get(d, name));
  }
  Probe(VkDevice dev, PFN_vkGetDeviceProcAddr g)
      : d(dev), get(g), worker([this] { observe(); }) {}
  void observe() {
    auto wait = fn<PFN_vkWaitForFences>("vkWaitForFences");
    auto destroy = fn<PFN_vkDestroyFence>("vkDestroyFence");
    for (;;) {
      std::unique_lock l(m);
      cv.wait(l, [this] { return stop || !jobs.empty(); });
      if (jobs.empty())
        return;
      auto j = jobs.front();
      jobs.pop_front();
      l.unlock();
      auto r = wait(d, 1, &j.fence, VK_TRUE, UINT64_MAX);
      record("ready", j.start, now(), j.chain, r, j.index);
      destroy(d, j.fence, nullptr);
    }
  }
  ~Probe() {
    {
      std::lock_guard l(m);
      stop = true;
    }
    cv.notify_one();
    worker.join();
    fn<PFN_vkDeviceWaitIdle>("vkDeviceWaitIdle")(d);
    for (auto &s : relays)
      if (s.second)
        fn<PFN_vkDestroySemaphore>("vkDestroySemaphore")(d, s.second, nullptr);
  }
  VkResult run(VkQueue q, const VkPresentInfoKHR *p, PFN_vkQueuePresentKHR call,
               uint64_t t) {
    if (p->swapchainCount != 1 || p->waitSemaphoreCount != 1)
      return call(q, p);
    auto h = p->pSwapchains[0];
    auto i = p->pImageIndices[0];
    std::unique_lock l(m);
    auto &sem = relays[{h, i}];
    VkSemaphoreCreateInfo si{};
    si.sType = VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO;
    if (!sem && fn<PFN_vkCreateSemaphore>("vkCreateSemaphore")(
                    d, &si, nullptr, &sem) != VK_SUCCESS)
      return call(q, p);
    VkFenceCreateInfo fi{};
    fi.sType = VK_STRUCTURE_TYPE_FENCE_CREATE_INFO;
    VkFence f{};
    if (fn<PFN_vkCreateFence>("vkCreateFence")(d, &fi, nullptr, &f) !=
        VK_SUCCESS)
      return call(q, p);
    VkPipelineStageFlags stage = VK_PIPELINE_STAGE_ALL_COMMANDS_BIT;
    VkSubmitInfo s{};
    s.sType = VK_STRUCTURE_TYPE_SUBMIT_INFO;
    s.waitSemaphoreCount = 1;
    s.pWaitSemaphores = p->pWaitSemaphores;
    s.pWaitDstStageMask = &stage;
    s.signalSemaphoreCount = 1;
    s.pSignalSemaphores = &sem;
    auto r = fn<PFN_vkQueueSubmit>("vkQueueSubmit")(q, 1, &s, f);
    if (r != VK_SUCCESS) {
      fn<PFN_vkDestroyFence>("vkDestroyFence")(d, f, nullptr);
      return r;
    }
    jobs.push_back({f, t, h, i});
    l.unlock();
    cv.notify_one();
    auto copy = *p;
    copy.pWaitSemaphores = &sem;
    return call(q, &copy);
  }
};
// Single-device RADV lab. Learn binary semaphores from previous presents.
// Use immutable, simultaneous-use command buffers; read slots 256 submits
// later.
static thread_local uint64_t firstBatchNs;
struct Stamp {
  VkDevice d;
  PFN_vkGetDeviceProcAddr get;
  PFN_vkSetDeviceLoaderData init;
  template <class T> T fn(const char *name) {
    return reinterpret_cast<T>(get(d, name));
  }
  std::mutex m;
  VkCommandPool pool{};
  VkQueryPool queries{};
  VkCommandBuffer cmds[512]{};
  VkQueue queue{};
  std::map<VkQueue, uint32_t> families;
  struct Row {
    uint64_t id, submit, returned, present;
    uint32_t sem, api, count, waits, signals;
    uint64_t waitStage, signalStage, batchNs;
  };
  std::map<VkSemaphore, std::pair<uint32_t, Row *>> known;
  Row rows[256]{};
  uint64_t seq = 0;
  FILE *out = nullptr;
  PFN_vkGetCalibratedTimestampsEXT calibrate;
  Stamp(VkDevice dev, PFN_vkGetDeviceProcAddr g, PFN_vkSetDeviceLoaderData cb,
        const VkDeviceCreateInfo *p)
      : d(dev), get(g), init(cb) {
    calibrate =
        fn<PFN_vkGetCalibratedTimestampsEXT>("vkGetCalibratedTimestampsEXT");
    if (!calibrate)
      calibrate =
          fn<PFN_vkGetCalibratedTimestampsEXT>("vkGetCalibratedTimestampsKHR");
    if (!init || !calibrate) {
      fprintf(stderr, "stamp missing callback\n");
      return;
    }
    static unsigned index = 0;
    char name[4096];
    snprintf(name, sizeof name, "%s/stamp-%d-%u.csv", getenv("XEFG_TRACE_DIR"),
             getpid(), ++index);
    out = fopen(name, "wx");
    if (!out)
      return;
    fprintf(out, "id,submit_ns,returned_ns,present_ns,sem,api,commands,waits,"
                 "signals,top_tick,bottom_tick,device_tick,mono_ns,deviation_"
                 "ns,family,wait_stage,signal_stage,batch_ns\n");
    for (uint32_t i = 0; i < p->queueCreateInfoCount; i++) {
      auto &c = p->pQueueCreateInfos[i];
      if (c.flags)
        continue;
      for (uint32_t j = 0; j < c.queueCount; j++) {
        VkQueue q{};
        fn<PFN_vkGetDeviceQueue>("vkGetDeviceQueue")(d, c.queueFamilyIndex, j,
                                                     &q);
        families[q] = c.queueFamilyIndex;
      }
    }
  }
  bool prepare(VkQueue q) {
    if (queue)
      return queue == q;
    if (pool || !families.count(q) || families[q] != 0)
      return false;
    VkCommandPoolCreateInfo pc{};
    pc.sType = VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO;
    pc.queueFamilyIndex = families[q];
    if (fn<PFN_vkCreateCommandPool>("vkCreateCommandPool")(d, &pc, nullptr,
                                                           &pool))
      return false;
    VkQueryPoolCreateInfo qc{};
    qc.sType = VK_STRUCTURE_TYPE_QUERY_POOL_CREATE_INFO;
    qc.queryType = VK_QUERY_TYPE_TIMESTAMP;
    qc.queryCount = 512;
    if (fn<PFN_vkCreateQueryPool>("vkCreateQueryPool")(d, &qc, nullptr,
                                                       &queries))
      return false;
    VkCommandBufferAllocateInfo ai{};
    ai.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO;
    ai.commandPool = pool;
    ai.commandBufferCount = 512;
    if (fn<PFN_vkAllocateCommandBuffers>("vkAllocateCommandBuffers")(d, &ai,
                                                                     cmds))
      return false;
    for (int i = 0; i < 512; i++) {
      auto b = cmds[i];
      if (init(d, b))
        return false;
      VkCommandBufferBeginInfo bi{};
      bi.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO;
      bi.flags = VK_COMMAND_BUFFER_USAGE_SIMULTANEOUS_USE_BIT;
      if (fn<PFN_vkBeginCommandBuffer>("vkBeginCommandBuffer")(b, &bi))
        return false;
      if (!(i % 2))
        fn<PFN_vkCmdResetQueryPool>("vkCmdResetQueryPool")(b, queries, i, 2);
      fn<PFN_vkCmdWriteTimestamp>("vkCmdWriteTimestamp")(
          b,
          i % 2 ? VK_PIPELINE_STAGE_BOTTOM_OF_PIPE_BIT
                : VK_PIPELINE_STAGE_TOP_OF_PIPE_BIT,
          queries, i);
      if (fn<PFN_vkEndCommandBuffer>("vkEndCommandBuffer")(b))
        return false;
    }
    queue = q;
    return true;
  }
  bool drain(unsigned i) {
    auto &r = rows[i];
    if (!r.id)
      return true;
    uint64_t t[2], c[2], e;
    if (fn<PFN_vkGetQueryPoolResults>("vkGetQueryPoolResults")(
            d, queries, 2 * i, 2, sizeof t, t, 8, VK_QUERY_RESULT_64_BIT))
      return false;
    VkCalibratedTimestampInfoEXT a[2]{};
    for (auto &v : a)
      v.sType = VK_STRUCTURE_TYPE_CALIBRATED_TIMESTAMP_INFO_EXT;
    a[0].timeDomain = VK_TIME_DOMAIN_DEVICE_EXT;
    a[1].timeDomain = VK_TIME_DOMAIN_CLOCK_MONOTONIC_EXT;
    if (calibrate(d, 2, a, c, &e))
      return false;
    fprintf(
        out,
        "%lu,%lu,%lu,%lu,%u,%u,%u,%u,%u,%lu,%lu,%lu,%lu,%lu,%u,%lu,%lu,%lu\n",
        r.id, r.submit, r.returned, r.present, r.sem, r.api, r.count, r.waits,
        r.signals, t[0], t[1], c[0], c[1], e, families[queue], r.waitStage,
        r.signalStage, r.batchNs);
    for (auto &v : known)
      if (v.second.second == &r)
        v.second.second = nullptr;
    r = {};
    return true;
  }
  ~Stamp() {
    if (queue) {
      fn<PFN_vkDeviceWaitIdle>("vkDeviceWaitIdle")(d);
      for (unsigned i = 0; i < 256; i++)
        drain(i);
    }
    if (pool)
      fn<PFN_vkDestroyCommandPool>("vkDestroyCommandPool")(d, pool, nullptr);
    if (queries)
      fn<PFN_vkDestroyQueryPool>("vkDestroyQueryPool")(d, queries, nullptr);
    if (out)
      fclose(out);
  }
  void link(const VkPresentInfoKHR *p, uint64_t time) {
    if (!out || p->waitSemaphoreCount != 1)
      return;
    std::lock_guard l(m);
    auto &v = known[p->pWaitSemaphores[0]];
    if (!v.first) {
      v.first = known.size();
    }
    if (v.second) {
      v.second->present = time;
      v.second = nullptr;
    }
  }
  template <class S, class F>
  VkResult submit(VkQueue q, uint32_t n, const S *s, VkFence f, F call) {
    constexpr bool modern = std::is_same_v<S, VkSubmitInfo2>;
    std::unique_lock l(m);
    auto pass = [&] {
      l.unlock();
      return call(q, n, s, f);
    };
    if (!out || !n || known.empty())
      return pass();
    for (uint32_t j = 0; j < n; j++) {
      auto a = s[j];
      VkSemaphore h{};
      unsigned signals = 0;
      if constexpr (modern) {
        if (a.flags)
          continue;
        signals = a.signalSemaphoreInfoCount;
        for (unsigned u = 0; u < signals; u++)
          if (known.count(a.pSignalSemaphoreInfos[u].semaphore))
            h = a.pSignalSemaphoreInfos[u].semaphore;
      } else {
        signals = a.signalSemaphoreCount;
        for (unsigned u = 0; u < signals; u++)
          if (known.count(a.pSignalSemaphores[u]))
            h = a.pSignalSemaphores[u];
      }
      if (!known.count(h)) {
        if constexpr (modern) {
          if (!firstBatchNs || !queue || queue != q || n != 1 ||
              !a.commandBufferInfoCount || !getenv("XEFG_UPSTREAM"))
            continue;
        } else
          continue;
      }
      if (!prepare(q))
        return pass();
      auto i = seq % 256;
      if (!drain(i))
        return pass();
      std::vector<S> batch(s, s + n);
      auto &b = batch[j];
      std::vector<VkCommandBuffer> old;
      std::vector<VkCommandBufferSubmitInfo> next;
      uint32_t count, waits;
      uint64_t waitStage = 0, signalStage = 0;
      if constexpr (modern) {
        count = a.commandBufferInfoCount;
        waits = a.waitSemaphoreInfoCount;
        if (waits == 1)
          waitStage = a.pWaitSemaphoreInfos[0].stageMask;
        if (signals == 1)
          signalStage = a.pSignalSemaphoreInfos[0].stageMask;
        VkCommandBufferSubmitInfo c{};
        c.sType = VK_STRUCTURE_TYPE_COMMAND_BUFFER_SUBMIT_INFO;
        c.commandBuffer = cmds[2 * i];
        c.deviceMask = 1;
        next.push_back(c);
        for (unsigned k = 0; k < count; k++)
          next.push_back(a.pCommandBufferInfos[k]);
        c.commandBuffer = cmds[2 * i + 1];
        next.push_back(c);
        b.pCommandBufferInfos = next.data();
        b.commandBufferInfoCount = next.size();
      } else {
        for (auto p = (const VkBaseInStructure *)a.pNext; p; p = p->pNext)
          if (p->sType != VK_STRUCTURE_TYPE_TIMELINE_SEMAPHORE_SUBMIT_INFO)
            return pass();
        count = a.commandBufferCount;
        waits = a.waitSemaphoreCount;
        old.push_back(cmds[2 * i]);
        for (unsigned k = 0; k < count; k++)
          old.push_back(a.pCommandBuffers[k]);
        old.push_back(cmds[2 * i + 1]);
        b.pCommandBuffers = old.data();
        b.commandBufferCount = old.size();
      }
      auto t = now();
      auto r = call(q, n, batch.data(), f);
      if (r == VK_SUCCESS) {
        rows[i] = {++seq,
                   t,
                   now(),
                   0,
                   h ? known[h].first : 0u,
                   modern ? 2u : 1u,
                   count,
                   waits,
                   signals,
                   waitStage,
                   signalStage,
                   j == 0 ? firstBatchNs : 0};
        if (h)
          known[h].second = &rows[i];
      }
      return r;
    }
    return pass();
  }
};
#include "chain.inc"
VkResult VKAPI_CALL submit1(VkQueue q, uint32_t n, const VkSubmitInfo *s,
                            VkFence f) {
  auto x = device(key(q));
  firstBatchNs = 0;
  legacyTrace(q, n, s);
  return x.stamp ? x.stamp->submit(q, n, s, f, x.one) : x.one(q, n, s, f);
}
VkResult VKAPI_CALL submit2(VkQueue q, uint32_t n, const VkSubmitInfo2 *s,
                            VkFence f) {
  auto x = device(key(q));
  firstBatchNs = 0;
  batchTrace(q, n, s);
  return x.stamp ? x.stamp->submit(q, n, s, f, x.two) : x.two(q, n, s, f);
}

void VKAPI_CALL destroyDevice(VkDevice d, const VkAllocationCallbacks *a) {
  auto data = device(key(d));
  auto destroy = (PFN_vkDestroyDevice)data.get(d, "vkDestroyDevice");
  delete data.stamp;
  delete data.probe;
  {
    std::lock_guard g(lock);
    devices.erase(key(d));
  }
  destroy(d, a);
}
VkResult VKAPI_CALL present(VkQueue q, const VkPresentInfoKHR *p) {
  auto data = device(key(q));
  auto fn = data.present;
  auto t = now();
  if (p->waitSemaphoreCount == 1 && p->swapchainCount == 1)
    event("present", id(q), id(p->pWaitSemaphores[0]), id(p->pSwapchains[0]),
          p->pImageIndices[0], 0, t);
  if (data.stamp)
    data.stamp->link(p, t);
  auto r = data.probe ? data.probe->run(q, p, fn, t) : fn(q, p);
  auto end = now();
  for (uint32_t i = 0; i < p->swapchainCount; ++i)
    record("present", t, end, p->pSwapchains[i],
           p->pResults ? p->pResults[i] : r, p->pImageIndices[i]);
  return r;
}
VkResult VKAPI_CALL swap(VkDevice d, const VkSwapchainCreateInfoKHR *p,
                         const VkAllocationCallbacks *a, VkSwapchainKHR *h) {
  auto fn = device(key(d)).create;
  auto t = now();
  auto r = fn(d, p, a, h);
  if (r == VK_SUCCESS)
    record("swap", t, now(), *h, r, p->presentMode);
  return r;
}
VkResult VKAPI_CALL createDevice(VkPhysicalDevice gpu,
                                 const VkDeviceCreateInfo *p,
                                 const VkAllocationCallbacks *a, VkDevice *d) {
  auto c = (VkLayerDeviceCreateInfo *)p->pNext;
  while (c && (c->sType != VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO ||
               c->function != VK_LAYER_LINK_INFO))
    c = (VkLayerDeviceCreateInfo *)c->pNext;
  if (!c || !c->u.pLayerInfo)
    return VK_ERROR_INITIALIZATION_FAILED;
  auto link = c->u.pLayerInfo;
  auto fn = (PFN_vkCreateDevice)link->pfnNextGetInstanceProcAddr(
      nullptr, "vkCreateDevice");
  auto get = link->pfnNextGetDeviceProcAddr;
  c->u.pLayerInfo = link->pNext;
  if (!fn)
    return VK_ERROR_INITIALIZATION_FAILED;
  PFN_vkSetDeviceLoaderData cb = nullptr;
  for (auto v = (VkLayerDeviceCreateInfo *)p->pNext; v;
       v = (VkLayerDeviceCreateInfo *)v->pNext)
    if (v->sType == VK_STRUCTURE_TYPE_LOADER_DEVICE_CREATE_INFO &&
        v->function == VK_LOADER_DATA_CALLBACK)
      cb = v->u.pfnSetDeviceLoaderData;
  bool stamp = getenv("XEFG_TRACE_DIR") && getenv("XEFG_STAMP") &&
               !strcmp(getenv("XEFG_STAMP"), "1");
  auto info = *p;
  std::vector<const char *> exts;
  if (stamp) {
    bool has = false;
    for (unsigned i = 0; i < p->enabledExtensionCount; i++) {
      auto e = p->ppEnabledExtensionNames[i];
      exts.push_back(e);
      has |= !strcmp(e, "VK_EXT_calibrated_timestamps") ||
             !strcmp(e, "VK_KHR_calibrated_timestamps");
    }
    if (!has)
      exts.push_back("VK_EXT_calibrated_timestamps");
    info.ppEnabledExtensionNames = exts.data();
    info.enabledExtensionCount = exts.size();
  }
  auto r = fn(gpu, &info, a, d);
  if (r == VK_SUCCESS) {
    Device data{get, (PFN_vkQueuePresentKHR)get(*d, "vkQueuePresentKHR"),
                (PFN_vkCreateSwapchainKHR)get(*d, "vkCreateSwapchainKHR")};
    std::lock_guard g(lock);
    data.handle = *d;
    data.one = (PFN_vkQueueSubmit)get(*d, "vkQueueSubmit");
    data.two = (PFN_vkQueueSubmit2)get(*d, "vkQueueSubmit2");
    if (!data.two)
      data.two = (PFN_vkQueueSubmit2)get(*d, "vkQueueSubmit2KHR");
    if (stamp)
      data.stamp = new Stamp(*d, get, cb, p);
    else if (getenv("XEFG_GPU") && !strcmp(getenv("XEFG_GPU"), "1"))
      data.probe = new Probe(*d, get);
    if (data.stamp)
      for (auto [queue, family] : data.stamp->families)
        event("queue", id(queue), family);
    devices[key(*d)] = data;
  }
  return r;
}
VkResult VKAPI_CALL createInstance(const VkInstanceCreateInfo *p,
                                   const VkAllocationCallbacks *a,
                                   VkInstance *h) {
  auto c = (VkLayerInstanceCreateInfo *)p->pNext;
  while (c && (c->sType != VK_STRUCTURE_TYPE_LOADER_INSTANCE_CREATE_INFO ||
               c->function != VK_LAYER_LINK_INFO))
    c = (VkLayerInstanceCreateInfo *)c->pNext;
  if (!c || !c->u.pLayerInfo)
    return VK_ERROR_INITIALIZATION_FAILED;
  auto get = c->u.pLayerInfo->pfnNextGetInstanceProcAddr;
  auto fn = (PFN_vkCreateInstance)get(nullptr, "vkCreateInstance");
  c->u.pLayerInfo = c->u.pLayerInfo->pNext;
  if (!fn)
    return VK_ERROR_INITIALIZATION_FAILED;
  auto r = fn(p, a, h);
  if (r == VK_SUCCESS) {
    std::lock_guard g(lock);
    instances[key(*h)] = get;
  }
  return r;
}
PFN_vkVoidFunction hook(const char *n, PFN_vkVoidFunction orig) {
  if (!orig)
    return nullptr;
  if (graph()) {
    if (memtrace::active())
      if (auto x = memtrace::hook(n))
        return x;
    if (four::enabled())
      if (auto x = four::hook(n))
        return x;
    if (!strcmp(n, "vkCreateSemaphore"))
      return (PFN_vkVoidFunction)createSemTrace;
    if (!strcmp(n, "vkSignalSemaphore") || !strcmp(n, "vkSignalSemaphoreKHR"))
      return (PFN_vkVoidFunction)hostTrace;
    if (!strcmp(n, "vkBeginCommandBuffer"))
      return (PFN_vkVoidFunction)beginTrace;
    if (!strcmp(n, "vkCmdCopyImage"))
      return (PFN_vkVoidFunction)copyTrace;
    if (!strcmp(n, "vkCmdBlitImage"))
      return (PFN_vkVoidFunction)blitTrace;
    if (!strcmp(n, "vkCmdCopyImage2") || !strcmp(n, "vkCmdCopyImage2KHR"))
      return (PFN_vkVoidFunction)copy2Trace;
    if (!strcmp(n, "vkCmdBlitImage2") || !strcmp(n, "vkCmdBlitImage2KHR"))
      return (PFN_vkVoidFunction)blit2Trace;
    if (!strcmp(n, "vkAcquireNextImageKHR"))
      return (PFN_vkVoidFunction)acquireTrace;
    if (!strcmp(n, "vkAcquireNextImage2KHR"))
      return (PFN_vkVoidFunction)acquire2Trace;
    if (!strcmp(n, "vkGetSwapchainImagesKHR"))
      return (PFN_vkVoidFunction)imagesTrace;
  }
  if (!strcmp(n, "vkQueueSubmit"))
    return (PFN_vkVoidFunction)submit1;
  if (!strcmp(n, "vkQueueSubmit2") || !strcmp(n, "vkQueueSubmit2KHR"))
    return (PFN_vkVoidFunction)submit2;
  if (!strcmp(n, "vkDestroyDevice"))
    return (PFN_vkVoidFunction)destroyDevice;
  if (!strcmp(n, "vkQueuePresentKHR"))
    return (PFN_vkVoidFunction)present;
  if (!strcmp(n, "vkCreateSwapchainKHR"))
    return (PFN_vkVoidFunction)swap;
  return orig;
}
PFN_vkVoidFunction VKAPI_CALL gdpa(VkDevice d, const char *n) {
  if (!strcmp(n, "vkGetDeviceProcAddr"))
    return (PFN_vkVoidFunction)gdpa;
  return d ? hook(n, device(key(d)).get(d, n)) : nullptr;
}
PFN_vkVoidFunction VKAPI_CALL gipa(VkInstance h, const char *n) {
  if (!strcmp(n, "vkGetInstanceProcAddr"))
    return (PFN_vkVoidFunction)gipa;
  if (!strcmp(n, "vkGetDeviceProcAddr"))
    return (PFN_vkVoidFunction)gdpa;
  if (!strcmp(n, "vkCreateInstance"))
    return (PFN_vkVoidFunction)createInstance;
  if (!strcmp(n, "vkCreateDevice"))
    return (PFN_vkVoidFunction)createDevice;
  return h ? hook(n, instance(key(h))(h, n)) : nullptr;
}
} // namespace
extern "C" __attribute__((visibility("default"))) VkResult VKAPI_CALL
vkNegotiateLoaderLayerInterfaceVersion(VkNegotiateLayerInterface *v) {
  if (v->loaderLayerInterfaceVersion < 2)
    return VK_ERROR_INITIALIZATION_FAILED;
  v->loaderLayerInterfaceVersion = 2;
  v->pfnGetInstanceProcAddr = gipa;
  v->pfnGetDeviceProcAddr = gdpa;
  v->pfnGetPhysicalDeviceProcAddr = nullptr;
  return VK_SUCCESS;
}
