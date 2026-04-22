export const observe = {
  track(_event: string, _properties?: Record<string, unknown>) {
    return;
  },
  captureError(error: unknown) {
    if (__DEV__) {
      // Keep noisy observability disabled by default while still surfacing errors locally.
      console.warn(error);
    }
  },
};
