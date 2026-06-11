import { uploadData, getUrl } from 'aws-amplify/storage';
import { fetchAuthSession } from 'aws-amplify/auth';

/** Upload a sketch to public/users/{identityId}/sketches/{jobId}.png. */
export async function uploadSketch(file, jobId) {
  const session = await fetchAuthSession();
  const identityId = session.identityId;
  
  const key = `users/${identityId}/sketches/${jobId}.png`;
  
  const result = await uploadData({
    path: `public/${key}`,
    data: file,
    options: {
      contentType: file.type || 'image/png',
    }
  });
  
  return {
    key,
    identityId,
    s3Uri: `s3://${import.meta.env.VITE_USER_UPLOADS_BUCKET}/${key}`
  };
}

/** Upload job metadata JSON; the s3_trigger Lambda picks it up. */
export async function uploadJobMetadata(jobId, params) {
  const session = await fetchAuthSession();
  const identityId = session.identityId;
  
  const key = `users/${identityId}/jobs/${jobId}.json`;
  const metadata = {
    jobId,
    identityId,
    createdAt: new Date().toISOString(),
    params,
  };
  
  await uploadData({
    path: `public/${key}`,
    data: JSON.stringify(metadata),
    options: {
      contentType: 'application/json',
    }
  });
  
  return { key, metadata };
}

/**
 * Upload finalize metadata for the selected variant (Phase 2).
 * Distinct filename ({jobId}-finalize.json) avoids colliding with the
 * original job metadata so s3_trigger fires a second time.
 */
export async function uploadFinalizeMetadata(jobId, params) {
  const session = await fetchAuthSession();
  const identityId = session.identityId;

  const key = `users/${identityId}/jobs/${jobId}-finalize.json`;
  const metadata = {
    jobId,
    identityId,
    createdAt: new Date().toISOString(),
    params,
  };

  await uploadData({
    path: `public/${key}`,
    data: JSON.stringify(metadata),
    options: {
      contentType: 'application/json',
    }
  });

  return { key, metadata };
}

/** Get a presigned URL for a file. */
export async function getFileUrl(key) {
  const result = await getUrl({ path: key.startsWith('public/') ? key : `public/${key}` });
  return result.url.toString();
}
