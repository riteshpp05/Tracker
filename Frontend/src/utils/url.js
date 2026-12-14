/**
 * Validate and normalize external URLs so dangerous protocols like javascript:
 * or data: are never rendered inside anchor href attributes.
 * @param {string|null|undefined} rawUrl
 * @returns {string|null}
 */
export function sanitizeHttpUrl(rawUrl) {
  if (!rawUrl) return null;
  const trimmed = String(rawUrl).trim();
  if (!trimmed) return null;
  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === "http:" || parsed.protocol === "https:") {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}
