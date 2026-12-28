// Use the same transition and relative-link semantics in the browser and
// isolated component tests. Remove these opt-ins when upgrading from v6.
export const routerOptions = {
  v7_startTransition: true,
  v7_relativeSplatPath: true,
} as const
