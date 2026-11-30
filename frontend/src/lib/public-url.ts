/**
 * An address on the public site. Behind the proxy, the request that reaches
 * the container carries the container's own address (0.0.0.0:3000), which
 * the person's browser cannot open, so a redirect is built on APP_BASE_URL
 * when it is set. Locally it is not needed: the request address is public.
 */
export function publicUrl(path: string, requestUrl: string | URL): URL {
  return new URL(path, process.env.APP_BASE_URL || requestUrl);
}
