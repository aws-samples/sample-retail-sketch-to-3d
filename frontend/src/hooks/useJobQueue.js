import { useState, useEffect, useRef, useCallback } from 'react';
import { uploadSketch, uploadJobMetadata, uploadFinalizeMetadata } from '../services/storage';
import { subscribeToJob, getJob, createJob, updateJobStatus, analyzeSketch } from '../services/graphql';

const QUEUE_STORAGE_KEY = 'sketch-to-3d-queue';
const OLD_STORAGE_KEY = 'sketch-to-3d-job';
const OLD_RESULT_STORAGE_KEY = 'sketch-to-3d-result';
const EXPIRY_MS = 3600000; // 1 hour

// Persisted fields exclude transient progress/subscription state.
const PERSISTED_FIELDS = [
  'id', 'status', 'createdAt', 'garmentType', 'color', 'material',
  'generationMode', 'moodboardId', 'selectedVariantIndex', 'variantUrls',
  'result', 'errorMessage',
];

// Persist in-progress jobs too (not just terminal/actionable ones) so a job
// survives a page reload and can be re-polled — otherwise a reload during
// "generating_variants" silently drops the job from the queue.
const PERSIST_STATUSES = new Set([
  'generating_variants',
  'action_required',
  'generating_3d',
  'ready',
  'error',
]);

/** Serialize jobs to localStorage; no-op if storage is unavailable. */
function persistJobs(jobs) {
  try {
    const persisted = jobs.map((job) => {
      const entry = {};
      for (const key of PERSISTED_FIELDS) {
        if (key in job) entry[key] = job[key];
      }
      return entry;
    });
    localStorage.setItem(QUEUE_STORAGE_KEY, JSON.stringify({
      jobs: persisted,
      updatedAt: Date.now(),
    }));
  } catch (e) {
    // Quota exceeded or storage disabled — fall back to in-memory only.
    console.warn('[useJobQueue] Failed to persist jobs:', e);
  }
}

/** Drop ready/error jobs older than EXPIRY_MS. */
function filterExpiredJobs(jobs) {
  const now = Date.now();
  return jobs.filter((job) => {
    if (job.status === 'ready' || job.status === 'error') {
      return (now - job.createdAt) < EXPIRY_MS;
    }
    return true;
  });
}

/** Read persisted jobs from localStorage; returns [] on missing/corrupt. */
function readPersistedJobs() {
  try {
    const raw = localStorage.getItem(QUEUE_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (parsed && Array.isArray(parsed.jobs)) {
      return parsed.jobs;
    }
    return [];
  } catch (e) {
    console.warn('[useJobQueue] Corrupted localStorage, clearing:', e);
    try { localStorage.removeItem(QUEUE_STORAGE_KEY); } catch (_) { /* ignore */ }
    return [];
  }
}

/** Migrate old single-job localStorage keys into the new queue format. */
function migrateOldKeys() {
  try {
    const oldJob = localStorage.getItem(OLD_STORAGE_KEY);
    const oldResult = localStorage.getItem(OLD_RESULT_STORAGE_KEY);

    if (!oldJob && !oldResult) return null;

    let migratedJob = null;

    // Prefer the old result key — it carries more data than the in-progress key.
    if (oldResult) {
      try {
        const { result, jobId, timestamp } = JSON.parse(oldResult);
        if (jobId && result && (Date.now() - timestamp) < EXPIRY_MS) {
          migratedJob = {
            id: jobId,
            status: 'ready',
            createdAt: timestamp,
            garmentType: result.metadata?.garmentType || 'jacket',
            color: result.metadata?.color || '',
            material: result.metadata?.material || '',
            generationMode: 'custom',
            selectedVariantIndex: null,
            variantUrls: null,
            result,
            errorMessage: null,
          };
        }
      } catch (e) {
        console.warn('[useJobQueue] Failed to parse old result key:', e);
      }
    }

    if (!migratedJob && oldJob) {
      try {
        const { jobId, timestamp, status } = JSON.parse(oldJob);
        if (jobId && (Date.now() - timestamp) < EXPIRY_MS) {
          let newStatus = 'generating_variants';
          if (status === 'selecting') newStatus = 'action_required';
          else if (status === 'finalizing') newStatus = 'generating_3d';

          migratedJob = {
            id: jobId,
            status: newStatus,
            createdAt: timestamp,
            garmentType: 'jacket',
            color: '',
            material: '',
            generationMode: 'custom',
            selectedVariantIndex: null,
            variantUrls: null,
            result: null,
            errorMessage: null,
          };
        }
      } catch (e) {
        console.warn('[useJobQueue] Failed to parse old job key:', e);
      }
    }

    // Always drop old keys, even if migration produced no job.
    try { localStorage.removeItem(OLD_STORAGE_KEY); } catch (_) { /* ignore */ }
    try { localStorage.removeItem(OLD_RESULT_STORAGE_KEY); } catch (_) { /* ignore */ }

    return migratedJob;
  } catch (e) {
    console.warn('[useJobQueue] Migration failed:', e);
    return null;
  }
}

// Calibrated from SageMaker logs (averages + safety buffer):
// FLUX.2 multi-display ~11s → 13s; TRELLIS.2 3D ~120s → 138s.
const VARIANT_PROGRESS_DURATION = 13000;
const TRELLIS_PROGRESS_DURATION = 138000;

/**
 * Manages an array of independent job state machines, AppSync
 * subscriptions, and localStorage persistence.
 */
export default function useJobQueue() {
  const [sketch, setSketch] = useState(null);
  const [productOptions, setProductOptions] = useState({
    garmentType: '',
    color: 'black',
    material: 'cotton',
    pattern: 'None (solid)',
    patternDetail: '',
  });
  const [advancedSettings, setAdvancedSettings] = useState({
    seed: null,
    sketchStrength: 0.5,
    generateVideo: false,
  });
  const [sketchAnalyzing, setSketchAnalyzing] = useState(false);
  const [sketchDetected, setSketchDetected] = useState(false);

  const [jobs, setJobs] = useState([]);

  const [activeDrawerJobId, setActiveDrawerJobId] = useState(null);
  const [activeModalJobId, setActiveModalJobId] = useState(null);

  const progressIntervalsRef = useRef(new Map()); // jobId → intervalId
  const subscriptionsRef = useRef(new Map());     // jobId → subscription
  const isSubmittingRef = useRef(false);
  // Stable ref so subscription handlers always see the latest closure.
  const handleJobUpdateRef = useRef(null);

  const runSketchAnalysis = async (sketchFile) => {
    setSketchAnalyzing(true);
    setSketchDetected(false);

    return new Promise((resolve) => {
      const reader = new FileReader();
      reader.onload = async () => {
        const base64 = reader.result.split(',')[1];
        const analysis = await analyzeSketch(base64);
        setSketchAnalyzing(false);

        if (analysis && analysis.detectedType && analysis.confidence >= 0.5) {
          setProductOptions((prev) => ({ ...prev, garmentType: analysis.detectedType }));
          setSketchDetected(true);
        }
        resolve();
      };
      reader.onerror = () => {
        setSketchAnalyzing(false);
        resolve();
      };
      reader.readAsDataURL(sketchFile);
    });
  };

  useEffect(() => {
    if (!sketch) {
      setSketchDetected(false);
      // Reset garmentType so the field reveals empty again on next sketch —
      // preserves the live-fill animation when Haiku detects the type.
      setProductOptions((prev) => ({ ...prev, garmentType: '' }));
      return;
    }
    runSketchAnalysis(sketch);
  }, [sketch]);

  const redetectSketch = () => {
    if (sketch && !sketchAnalyzing) {
      runSketchAnalysis(sketch);
    }
  };

  useEffect(() => {
    return () => {
      for (const intervalId of progressIntervalsRef.current.values()) {
        clearInterval(intervalId);
      }
      progressIntervalsRef.current.clear();
      for (const sub of subscriptionsRef.current.values()) {
        if (sub && sub.unsubscribe) sub.unsubscribe();
      }
      subscriptionsRef.current.clear();
    };
  }, []);

  const updateJob = useCallback((jobId, updater) => {
    setJobs((prev) =>
      prev.map((job) => (job.id === jobId ? { ...job, ...updater(job) } : job))
    );
  }, []);

  // On mount: migrate old keys, restore persisted jobs, expire stale ones,
  // and re-subscribe + poll for any non-terminal jobs that may have moved
  // forward while the tab was closed.
  useEffect(() => {
    const migratedJob = migrateOldKeys();

    let persisted = readPersistedJobs();

    if (migratedJob && !persisted.some((j) => j.id === migratedJob.id)) {
      persisted = [...persisted, migratedJob];
    }

    persisted = filterExpiredJobs(persisted);

    if (persisted.length === 0) return;

    const restoredJobs = persisted.map((j) => ({
      ...j,
      progress: 0,
      progressStartTime: null,
      progressDuration: j.status === 'generating_3d' ? TRELLIS_PROGRESS_DURATION : VARIANT_PROGRESS_DURATION,
      isIndeterminate: false,
      variantMeta: j.variantMeta || null,
    }));

    setJobs(restoredJobs);

    persistJobs(persisted);

    const NON_TERMINAL = new Set(['generating_variants', 'generating_3d', 'action_required']);
    for (const job of restoredJobs) {
      if (NON_TERMINAL.has(job.status)) {
        subscribeToJobUpdates(job.id);

        // Also poll once: covers transitions that landed while the tab was closed.
        getJob(job.id).then((backendJob) => {
          if (backendJob) {
            handleJobUpdate(job.id, backendJob);
          }
        }).catch((err) => {
          console.warn('[useJobQueue] Failed to poll job on restore:', job.id, err);
        });
      }
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Cubic ease-out simulation: progress = 88 * (1 - (1 - t)^3),
  // t = elapsed / duration. Switches to indeterminate shimmer once t >= 1
  // so the UI doesn't sit at 88% if the backend runs long.
  const startProgressSimulation = useCallback((jobId, duration) => {
    const existing = progressIntervalsRef.current.get(jobId);
    if (existing) clearInterval(existing);

    const startTime = Date.now();

    const intervalId = setInterval(() => {
      const elapsed = Date.now() - startTime;
      const t = Math.min(elapsed / duration, 1);
      const eased = 1 - Math.pow(1 - t, 3);
      const simulated = Math.min(eased * 88, 88);

      setJobs((prev) =>
        prev.map((job) => {
          if (job.id !== jobId) return job;
          if (t >= 1) {
            return { ...job, progress: 88, isIndeterminate: true };
          }
          return {
            ...job,
            progress: Math.max(job.progress, simulated),
            isIndeterminate: false,
          };
        })
      );

      if (t >= 1) {
        clearInterval(intervalId);
        progressIntervalsRef.current.delete(jobId);
      }
    }, 400);

    progressIntervalsRef.current.set(jobId, intervalId);
  }, []);

  const clearProgressSimulation = useCallback((jobId) => {
    const intervalId = progressIntervalsRef.current.get(jobId);
    if (intervalId) {
      clearInterval(intervalId);
      progressIntervalsRef.current.delete(jobId);
    }
  }, []);

  // Close drawer/modal when their target job moves out of the relevant state.
  const autoCloseDrawerAndModal = useCallback((jobId, newStatus) => {
    if (newStatus !== 'action_required') {
      setActiveDrawerJobId((prev) => (prev === jobId ? null : prev));
    }
    if (newStatus !== 'ready') {
      setActiveModalJobId((prev) => (prev === jobId ? null : prev));
    }
  }, []);

  // Update jobs, run expiry, and persist when any job transitioned into a
  // status in PERSIST_STATUSES.
  const setJobsAndPersist = useCallback((updater) => {
    setJobs((prev) => {
      const updated = updater(prev);
      const cleaned = filterExpiredJobs(updated);
      const shouldPersist = cleaned.some((j) => {
        const old = prev.find((p) => p.id === j.id);
        return (!old || old.status !== j.status) && PERSIST_STATUSES.has(j.status);
      });
      if (shouldPersist) {
        persistJobs(cleaned);
      }
      return cleaned;
    });
  }, []);

  // Map AppSync backend statuses (SELECTING/FINALIZING/COMPLETED/FAILED)
  // onto our frontend states.
  const handleJobUpdate = useCallback((jobId, job) => {
    if (job.status === 'SELECTING') {
      // Phase 1 complete — 5 variants ready for user selection.
      clearProgressSimulation(jobId);

      let parsedVariantMeta = null;
      if (job.variantMeta) {
        try {
          parsedVariantMeta = JSON.parse(job.variantMeta);
        } catch (e) {
          console.error('[useJobQueue] Failed to parse variantMeta:', e);
        }
      }

      setJobsAndPersist((prev) =>
        prev.map((j) => {
          if (j.id !== jobId) return j;
          return {
            ...j,
            status: 'action_required',
            progress: 100,
            isIndeterminate: false,
            variantUrls: job.variantUrls || j.variantUrls,
            variantMeta: parsedVariantMeta || j.variantMeta,
          };
        })
      );

      autoCloseDrawerAndModal(jobId, 'action_required');
    } else if (job.status === 'FINALIZING') {
      setJobsAndPersist((prev) =>
        prev.map((j) => {
          if (j.id !== jobId) return j;
          if (j.status === 'generating_3d') return j;
          return {
            ...j,
            status: 'generating_3d',
            progress: 0,
            isIndeterminate: false,
            progressStartTime: Date.now(),
            progressDuration: TRELLIS_PROGRESS_DURATION,
          };
        })
      );
      // startProgressSimulation clears any existing interval, so it's safe
      // to call unconditionally here.
      startProgressSimulation(jobId, TRELLIS_PROGRESS_DURATION);
      autoCloseDrawerAndModal(jobId, 'generating_3d');
    } else if (job.status === 'COMPLETED') {
      // Backend emits multiple COMPLETED updates as artefacts land:
      //   1st: imageUrl (display image)
      //   2nd: modelUrl (GLB)
      //   3rd: videoUrl (MP4, optional)
      // Stay in generating_3d until modelUrl arrives.

      let parsedMetadata = {};
      try {
        if (job.metadata) parsedMetadata = JSON.parse(job.metadata);
      } catch (e) {
        console.error('[useJobQueue] Failed to parse job metadata:', e);
      }

      setJobsAndPersist((prev) => {
        const updated = prev.map((j) => {
          if (j.id !== jobId) return j;
          const existingResult = j.result || {};
          const mergedResult = {
            imageS3Key: job.imageUrl || existingResult.imageS3Key,
            modelS3Key: job.modelUrl || existingResult.modelS3Key,
            videoS3Key: job.videoUrl || existingResult.videoS3Key,
            metadata: { ...existingResult.metadata, ...parsedMetadata },
          };

          // Only transition to ready once the GLB is in.
          const hasModel = !!mergedResult.modelS3Key;
          if (hasModel) {
            clearProgressSimulation(jobId);
            return {
              ...j,
              status: 'ready',
              progress: 100,
              isIndeterminate: false,
              result: mergedResult,
            };
          }

          // Model not in yet — stay in generating_3d, just merge what arrived.
          return {
            ...j,
            result: mergedResult,
          };
        });

        const updatedJob = updated.find((j) => j.id === jobId);
        if (updatedJob && updatedJob.status === 'ready') {
          autoCloseDrawerAndModal(jobId, 'ready');
        }

        return updated;
      });
    } else if (job.status === 'FAILED') {
      clearProgressSimulation(jobId);

      setJobsAndPersist((prev) =>
        prev.map((j) => {
          if (j.id !== jobId) return j;
          return {
            ...j,
            status: 'error',
            progress: 0,
            isIndeterminate: false,
            errorMessage: job.errorMessage || 'Generation failed. Please try again.',
          };
        })
      );

      const sub = subscriptionsRef.current.get(jobId);
      if (sub && sub.unsubscribe) {
        sub.unsubscribe();
        subscriptionsRef.current.delete(jobId);
      }

      autoCloseDrawerAndModal(jobId, 'error');
    }
  }, [clearProgressSimulation, startProgressSimulation, autoCloseDrawerAndModal, setJobsAndPersist]);

  handleJobUpdateRef.current = handleJobUpdate;

  const subscribeToJobUpdates = useCallback((jobId) => {
    const existing = subscriptionsRef.current.get(jobId);
    if (existing && existing.unsubscribe) {
      existing.unsubscribe();
    }

    const subscription = subscribeToJob(
      jobId,
      (jobData) => {
        // Route by the payload's real jobId, never the captured one: if a
        // subscription ever delivers another job's event, this guarantees the
        // update lands on the correct job card instead of overwriting this one.
        const targetId = jobData?.jobId || jobId;
        handleJobUpdateRef.current(targetId, jobData);
      },
      (error) => {
        console.error('[useJobQueue] Subscription error for job:', jobId, error);
        const sub = subscriptionsRef.current.get(jobId);
        if (sub && sub.unsubscribe) {
          sub.unsubscribe();
          subscriptionsRef.current.delete(jobId);
        }
        updateJob(jobId, () => ({
          status: 'error',
          progress: 0,
          isIndeterminate: false,
          errorMessage: 'Real-time connection failed. Please refresh and try again.',
        }));
        clearProgressSimulation(jobId);
        autoCloseDrawerAndModal(jobId, 'error');
      }
    );

    subscriptionsRef.current.set(jobId, subscription);
  }, [updateJob, clearProgressSimulation, autoCloseDrawerAndModal]);

  // Snapshot current studio state, create the job record, upload sketch +
  // metadata to S3, then start progress simulation and AppSync subscription.
  const addJob = useCallback(async () => {
    if (!sketch) return;
    if (isSubmittingRef.current) return;
    isSubmittingRef.current = true;

    const jobId = crypto.randomUUID();
    const now = Date.now();

    // Snapshot at call time so subsequent edits don't mutate this job.
    const snapshotGarmentType = productOptions.garmentType;
    const snapshotColor = productOptions.color;
    const snapshotMaterial = productOptions.material;
    const snapshotSketch = sketch;
    const snapshotOptions = { ...productOptions };
    const snapshotSettings = { ...advancedSettings };

    const newJob = {
      id: jobId,
      status: 'generating_variants',
      createdAt: now,
      garmentType: snapshotGarmentType,
      color: snapshotColor,
      material: snapshotMaterial,
      generationMode: 'custom',
      moodboardId: undefined,
      progress: 0,
      progressStartTime: now,
      progressDuration: VARIANT_PROGRESS_DURATION,
      isIndeterminate: false,
      variantUrls: null,
      variantMeta: null,
      selectedVariantIndex: null,
      result: null,
      errorMessage: null,
    };

    setJobs((prev) => [...prev, newJob]);

    try {
      try {
        await createJob(jobId);
      } catch (e) {
        // Non-blocking; the S3 upload below also lands the job in the system.
      }

      await uploadSketch(snapshotSketch, jobId);

      // Uploading the metadata JSON triggers the s3_trigger Lambda.
      const params = {
        ...snapshotOptions,
        ...snapshotSettings,
        mode: 'multi_display',
        generationMode: 'custom',
      };
      await uploadJobMetadata(jobId, params);

      startProgressSimulation(jobId, VARIANT_PROGRESS_DURATION);

      subscribeToJobUpdates(jobId);
    } catch (err) {
      console.error('[useJobQueue] addJob failed:', err);
      setJobs((prev) => prev.filter((j) => j.id !== jobId));
    } finally {
      isSubmittingRef.current = false;
    }
  }, [sketch, productOptions, advancedSettings, startProgressSimulation, subscribeToJobUpdates]);

  const addMoodboardJob = useCallback(async (moodboardId) => {
    if (!sketch) return;
    if (isSubmittingRef.current) return;
    isSubmittingRef.current = true;

    const jobId = crypto.randomUUID();
    const now = Date.now();

    const snapshotGarmentType = productOptions.garmentType;
    const snapshotSketch = sketch;
    const snapshotSettings = { ...advancedSettings };

    const newJob = {
      id: jobId,
      status: 'generating_variants',
      createdAt: now,
      garmentType: snapshotGarmentType,
      color: '',
      material: '',
      generationMode: 'moodboard',
      moodboardId,
      progress: 0,
      progressStartTime: now,
      progressDuration: VARIANT_PROGRESS_DURATION,
      isIndeterminate: false,
      variantUrls: null,
      variantMeta: null,
      selectedVariantIndex: null,
      result: null,
      errorMessage: null,
    };

    setJobs((prev) => [...prev, newJob]);

    try {
      try {
        await createJob(jobId);
      } catch (e) {
        // Non-blocking
      }

      await uploadSketch(snapshotSketch, jobId);

      const params = {
        garmentType: snapshotGarmentType,
        moodboardId,
        generationMode: 'moodboard',
        mode: 'multi_display',
        ...snapshotSettings,
      };
      await uploadJobMetadata(jobId, params);

      startProgressSimulation(jobId, VARIANT_PROGRESS_DURATION);

      subscribeToJobUpdates(jobId);
    } catch (err) {
      console.error('[useJobQueue] addMoodboardJob failed:', err);
      setJobs((prev) => prev.filter((j) => j.id !== jobId));
    } finally {
      isSubmittingRef.current = false;
    }
  }, [sketch, productOptions, advancedSettings, startProgressSimulation, subscribeToJobUpdates]);

  const selectVariant = useCallback(async (jobId, index) => {
    const job = jobs.find((j) => j.id === jobId);
    if (!job || job.status !== 'action_required') return;
    if (!job.variantMeta) return;

    const variant = job.variantMeta.variants?.[index];
    if (!variant) return;

    clearProgressSimulation(jobId);
    updateJob(jobId, () => ({
      status: 'generating_3d',
      selectedVariantIndex: index,
      progress: 0,
      progressStartTime: Date.now(),
      progressDuration: TRELLIS_PROGRESS_DURATION,
      isIndeterminate: false,
    }));

    setJobs((prev) => {
      const cleaned = filterExpiredJobs(prev);
      persistJobs(cleaned);
      return cleaned;
    });

    try {
      await updateJobStatus(jobId, 'FINALIZING');

      const finalizeParams = {
        garmentType: job.garmentType,
        color: variant.color,
        material: variant.material,
        sketchStrength: variant.sketch_strength,
        seed: variant.seed,
        generateVideo: advancedSettings.generateVideo,
        mode: 'finalize',
        selectedVariant: index,
        ...(variant.pattern && variant.pattern !== 'None (solid)' ? { pattern: variant.pattern } : {}),
      };

      await uploadFinalizeMetadata(jobId, finalizeParams);

      startProgressSimulation(jobId, TRELLIS_PROGRESS_DURATION);
    } catch (err) {
      console.error('[useJobQueue] selectVariant failed:', err);
      updateJob(jobId, () => ({
        status: 'error',
        errorMessage: err.message || 'Failed to finalize variant. Please try again.',
        progress: 0,
        isIndeterminate: false,
      }));
      clearProgressSimulation(jobId);
    }
  }, [jobs, advancedSettings, updateJob, clearProgressSimulation, startProgressSimulation]);

  const removeJob = useCallback((jobId) => {
    clearProgressSimulation(jobId);

    const sub = subscriptionsRef.current.get(jobId);
    if (sub && sub.unsubscribe) {
      sub.unsubscribe();
      subscriptionsRef.current.delete(jobId);
    }

    setJobs((prev) => {
      const filtered = prev.filter((j) => j.id !== jobId);
      persistJobs(filtered);
      return filtered;
    });

    setActiveDrawerJobId((prev) => (prev === jobId ? null : prev));
    setActiveModalJobId((prev) => (prev === jobId ? null : prev));
  }, [clearProgressSimulation]);

  const openDrawer = useCallback((jobId) => {
    setActiveDrawerJobId(jobId);
  }, []);

  const closeDrawer = useCallback(() => {
    setActiveDrawerJobId(null);
  }, []);

  const openModal = useCallback((jobId) => {
    setActiveModalJobId(jobId);
  }, []);

  const closeModal = useCallback(() => {
    setActiveModalJobId(null);
  }, []);

  return {
    sketch,
    setSketch,
    productOptions,
    setProductOptions,
    advancedSettings,
    setAdvancedSettings,
    sketchAnalyzing,
    sketchDetected,
    redetectSketch,

    jobs,
    addJob,
    addMoodboardJob,
    selectVariant,
    removeJob,

    activeDrawerJobId,
    openDrawer,
    closeDrawer,
    activeModalJobId,
    openModal,
    closeModal,
  };
}
