// SPDX-License-Identifier: GPL-3.0-or-later
// Read-only sampler for a single active KMS output. Does not request master.
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <xf86drm.h>
#include <xf86drmMode.h>
static uint64_t now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
static int prop(int fd, uint32_t obj, uint32_t type, const char *name) {
  drmModeObjectPropertiesPtr p = drmModeObjectGetProperties(fd, obj, type);
  int v = -1;
  if (!p)
    return v;
  for (unsigned i = 0; i < p->count_props; i++) {
    drmModePropertyPtr k = drmModeGetProperty(fd, p->props[i]);
    if (k && !strcmp(k->name, name))
      v = (int)p->prop_values[i];
    drmModeFreeProperty(k);
  }
  drmModeFreeObjectProperties(p);
  return v;
}
int main(int argc, char **argv) {
  if (argc != 3)
    return 2;
  int fd = open(argv[1], O_RDONLY | O_CLOEXEC);
  if (fd < 0 || drmSetClientCap(fd, DRM_CLIENT_CAP_ATOMIC, 1)) {
    perror("drm");
    return 1;
  }
  drmModeRes *r = drmModeGetResources(fd);
  if (!r)
    return 3;
  int id = 0;
  for (int i = 0; i < r->count_connectors; i++) {
    int c = r->connectors[i],
        x = prop(fd, c, DRM_MODE_OBJECT_CONNECTOR, "CRTC_ID");
    if (x > 0) {
      if (id && id != x)
        return 4;
      id = x;
      fprintf(stderr, "connector=%d crtc=%d vrr_capable=%d\n", c, id,
              prop(fd, c, DRM_MODE_OBJECT_CONNECTOR, "vrr_capable"));
    }
  }
  drmModeFreeResources(r);
  if (!id)
    return 5;
  uint64_t last = ~0ull, ts = 0, seq = 0, start = now(), sample = 0;
  int v = -1;
  puts("sample_ns,seq,vblank_ns,vrr_enabled");
  do {
    uint64_t t = now();
    if (t >= sample) {
      v = prop(fd, id, DRM_MODE_OBJECT_CRTC, "VRR_ENABLED");
      sample = t + 50000000;
    }
    if (drmCrtcGetSequence(fd, id, &seq, &ts)) {
      perror("sequence");
      return 6;
    }
    if (seq != last) {
      printf("%lu,%lu,%lu,%d\n", now(), seq, ts, v);
      last = seq;
    }
    usleep(1000);
  } while (now() - start < strtoul(argv[2], 0, 10) * 1000000000ull);
  close(fd);
}
