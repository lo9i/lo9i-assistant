// jsdom lays nothing out, so it has no ResizeObserver; lo9i's cards make one as their script loads. Here nothing ever
// changes size.
if (typeof window !== "undefined" && !("ResizeObserver" in window)) {
  Object.assign(window, {
    ResizeObserver: class {
      observe(): void {}
      unobserve(): void {}
      disconnect(): void {}
    },
  });
}
