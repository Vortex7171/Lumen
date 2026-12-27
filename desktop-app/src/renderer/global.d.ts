export {};
declare global {
  interface Window {
    lumen: {
      request<T = unknown>(request: {
        path: string; method?: "GET" | "POST" | "PUT" | "DELETE"; body?: unknown;
      }): Promise<T>;
    };
  }
}