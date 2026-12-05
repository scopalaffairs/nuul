/** Check the URL before it reaches an iframe. URL parses alternate IPv4 spellings too. */
export function getEmbeddableUrl(raw) {
  if (typeof raw !== "string") return null;
  try {
    const url = new URL(raw);
    if (!["http:", "https:"].includes(url.protocol) || url.username || url.password) return null;
    const host = url.hostname.toLowerCase().replace(/\.$/, "");
    if (
      host === "localhost" || host.endsWith(".localhost") ||
      host === "localhost.localdomain" || host === "0.0.0.0" ||
      host.startsWith("127.") || host === "[::1]" || host === "[::]" ||
      /^\[::ffff:7f[0-9a-f]{2}:[0-9a-f]+\]$/.test(host) ||
      host === "[::ffff:0:0]"
    ) return null;
    return raw;
  } catch {
    return null;
  }
}

/** Google's normal Maps pages deny framing. Use its share/embed view for Street View. */
export function getBrowserFrameUrl(raw) {
  const allowed = getEmbeddableUrl(raw);
  if (!allowed) return null;
  const url = new URL(allowed);
  if (!/^(www\.|maps\.)?google\.[a-z.]+$/.test(url.hostname) || !url.pathname.startsWith("/maps")) return allowed;
  const camera = url.pathname.match(/@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?),([^/]+)/);
  const pano = url.pathname.match(/!1s([A-Za-z0-9_-]+)(?:!|$)/);
  if (!camera || !pano || !url.pathname.includes("!1e1")) return allowed;
  const latitude = Number(camera[1]), longitude = Number(camera[2]);
  if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return allowed;
  const heading = url.pathname.match(/(?:%26|&)yaw(?:%3D|=)(-?[\d.]+)/i)?.[1]
    ?? camera[3].match(/,(-?[\d.]+)h/)?.[1] ?? "0";
  const thumbnailPitch = url.pathname.match(/(?:%26|&)pitch(?:%3D|=)(-?[\d.]+)/i)?.[1];
  const tilt = camera[3].match(/,(-?[\d.]+)t/)?.[1];
  const pitch = thumbnailPitch ?? String(90 - Number(tilt ?? 90));
  if (!Number.isFinite(Number(heading)) || !Number.isFinite(Number(pitch))) return allowed;
  // This is a derived viewing URL only. The original history URL is never replaced.
  const fov = Number(camera[3].match(/,([\d.]+)y/)?.[1] ?? 45);
  const lens = Math.max(1, Math.min(120, Number.isFinite(fov) ? fov : 45)) * Math.PI / 180;
  const embed = new URL("/maps/embed", url.origin);
  embed.searchParams.set("pb", `!6m8!1m7!1s${pano[1]}!2m2!1d${camera[1]}!2d${camera[2]}!3f${heading}!4f${pitch}!5f${lens}`);
  return embed.href;
}
