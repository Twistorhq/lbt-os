/**
 * In-app paths that keep the deploy base.
 *
 * On GitHub Pages the app lives under /lbt-os/ (vite --base=/lbt-os/), and
 * the router's basename handles <Link>. Plain <a href> and URLs built for
 * sharing do not go through the router, so "/social" would leave the app
 * and land on a Pages 404. appPath() puts the base in front.
 *
 * Prepared by Twistor Holdings LLC
 */
export function appPath(path, base = import.meta.env.BASE_URL) {
  const root = String(base || '/').replace(/\/+$/, '')
  const rest = path.startsWith('/') ? path : `/${path}`
  return `${root}${rest}`
}
