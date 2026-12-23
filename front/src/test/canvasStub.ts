/** jsdom draws nothing. The puppets are cut out when their module loads, so import this before anything of the house. */
globalThis.Path2D ??= class {
  constructor() {
    return new Proxy(this, { get: () => () => undefined });
  }
} as unknown as typeof Path2D;
