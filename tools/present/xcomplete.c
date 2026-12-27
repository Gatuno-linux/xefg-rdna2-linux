// SPDX-License-Identifier: GPL-3.0-or-later
// Attach after the game's swapchain exists, on the private X server only.
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <xcb/present.h>
static void watch(xcb_connection_t *c, xcb_window_t w) {
  xcb_present_select_input(c, xcb_generate_id(c), w,
                           XCB_PRESENT_EVENT_MASK_COMPLETE_NOTIFY);
  xcb_query_tree_reply_t *r =
      xcb_query_tree_reply(c, xcb_query_tree(c, w), NULL);
  if (!r)
    return;
  xcb_window_t *v = xcb_query_tree_children(r);
  for (int i = 0; i < xcb_query_tree_children_length(r); i++)
    watch(c, v[i]);
  free(r);
}
static uint64_t now(void) {
  struct timespec t;
  clock_gettime(CLOCK_MONOTONIC, &t);
  return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
int main(int argc, char **argv) {
  if (argc != 2)
    return 2;
  xcb_connection_t *c = xcb_connect(NULL, NULL);
  if (xcb_connection_has_error(c))
    return 1;
  const xcb_query_extension_reply_t *ext =
      xcb_get_extension_data(c, &xcb_present_id);
  if (!ext || !ext->present)
    return 3;
  watch(c, xcb_setup_roots_iterator(xcb_get_setup(c)).data->root);
  xcb_flush(c);
  puts("received_ns,window,serial,ust_us,msc,mode");
  struct pollfd fd = {xcb_get_file_descriptor(c), POLLIN, 0};
  uint64_t end = now() + strtoul(argv[1], NULL, 10) * 1000000000ull;
  while (now() < end && !xcb_connection_has_error(c)) {
    xcb_generic_event_t *g;
    while ((g = xcb_poll_for_event(c))) {
      xcb_present_complete_notify_event_t *e = (void *)g;
      if ((g->response_type & 127) == XCB_GE_GENERIC &&
          e->extension == ext->major_opcode &&
          e->event_type == XCB_PRESENT_COMPLETE_NOTIFY &&
          e->kind == XCB_PRESENT_COMPLETE_KIND_PIXMAP)
        printf("%lu,%u,%u,%lu,%lu,%u\n", now(), e->window, e->serial, e->ust,
               e->msc, e->mode);
      free(g);
    }
    poll(&fd, 1, 20);
  }
  xcb_disconnect(c);
}
