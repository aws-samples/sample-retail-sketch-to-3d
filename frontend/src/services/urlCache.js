import { getUrl } from 'aws-amplify/storage';

/**
 * In-memory URL cache for signed S3 URLs.
 * Avoids re-resolving the same key on every modal open.
 * TTL: 25 minutes (signed URLs expire at 30 min by default).
 */
const cache = new Map();
const TTL = 25 * 60 * 1000;

const toStoragePath = (key) => key && (key.startsWith('public/') ? key : `public/${key}`);

/**
 * Resolve a signed URL for an S3 key, with caching.
 * Returns the URL string or null on failure.
 */
export async function resolveUrl(s3Key) {
  if (!s3Key) return null;

  const cached = cache.get(s3Key);
  if (cached && Date.now() - cached.timestamp < TTL) {
    return cached.url;
  }

  try {
    const result = await getUrl({ path: toStoragePath(s3Key) });
    const url = result.url.toString();
    cache.set(s3Key, { url, timestamp: Date.now() });
    return url;
  } catch (e) {
    console.error('[urlCache] Failed to resolve:', s3Key, e);
    return null;
  }
}

/**
 * Resolve multiple S3 keys in parallel, with caching.
 * Returns an array of URL strings (null for failures).
 */
export async function resolveUrls(s3Keys) {
  if (!s3Keys || s3Keys.length === 0) return [];
  return Promise.all(s3Keys.map(resolveUrl));
}

/**
 * Clear expired entries from the cache.
 */
export function pruneCache() {
  const now = Date.now();
  for (const [key, entry] of cache) {
    if (now - entry.timestamp >= TTL) cache.delete(key);
  }
}
