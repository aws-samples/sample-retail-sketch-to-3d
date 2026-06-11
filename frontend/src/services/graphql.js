/** GraphQL service for AppSync queries / mutations / subscriptions. */
import { generateClient } from 'aws-amplify/api';

// Lazy initialization so Amplify.configure() runs before generateClient().
let client = null;
const getClient = () => {
  if (!client) {
    client = generateClient();
  }
  return client;
};

const GET_JOB = /* GraphQL */ `
  query GetJob($jobId: ID!) {
    getJob(jobId: $jobId) {
      jobId
      status
      imageUrl
      modelUrl
      videoUrl
      variantUrls
      variantMeta
      metadata
      errorMessage
      updatedAt
    }
  }
`;

const CREATE_JOB = /* GraphQL */ `
  mutation CreateJob($jobId: ID!, $status: String) {
    createJob(jobId: $jobId, status: $status) {
      jobId
      status
      updatedAt
    }
  }
`;

const ON_JOB_UPDATE = /* GraphQL */ `
  subscription OnJobUpdate($jobId: ID!) {
    onJobUpdate(jobId: $jobId) {
      jobId
      status
      imageUrl
      modelUrl
      videoUrl
      variantUrls
      variantMeta
      metadata
      errorMessage
      updatedAt
    }
  }
`;

const UPDATE_JOB = /* GraphQL */ `
  mutation UpdateJob($input: UpdateJobInput!) {
    updateJob(input: $input) {
      jobId
      status
      updatedAt
    }
  }
`;

const ANALYZE_SKETCH = /* GraphQL */ `
  mutation AnalyzeSketch($imageBase64: String!) {
    analyzeSketch(imageBase64: $imageBase64) {
      detectedType
      confidence
      description
    }
  }
`;

/** Get current job status. */
export async function getJob(jobId) {
  try {
    const result = await getClient().graphql({
      query: GET_JOB,
      variables: { jobId },
    });
    return result.data.getJob;
  } catch (error) {
    console.error('getJob error:', error);
    return null;
  }
}

/** Create a new job record with PENDING status. */
export async function createJob(jobId) {
  try {
    const result = await getClient().graphql({
      query: CREATE_JOB,
      variables: { jobId, status: 'PENDING' },
    });
    return result.data.createJob;
  } catch (error) {
    console.error('createJob error:', error);
    throw error;
  }
}

/** Update a job's status in DynamoDB via AppSync. */
export async function updateJobStatus(jobId, status) {
  try {
    const result = await getClient().graphql({
      query: UPDATE_JOB,
      variables: { input: { jobId, status } },
    });
    return result.data.updateJob;
  } catch (error) {
    console.error('updateJobStatus error:', error);
    throw error;
  }
}

/** Subscribe to job updates; returns { subscribe, unsubscribe }. */
export function subscribeToJob(jobId, onUpdate, onError) {
  const subscription = getClient().graphql({
    query: ON_JOB_UPDATE,
    variables: { jobId },
  }).subscribe({
    next: ({ data }) => {
      if (data?.onJobUpdate) {
        onUpdate(data.onJobUpdate);
      }
    },
    error: (error) => {
      console.error('Subscription error:', error);
      if (onError) onError(error);
    },
  });

  return subscription;
}

/** Analyze sketch via Bedrock; returns { detectedType, confidence, description } or null. */
export async function analyzeSketch(imageBase64) {
  try {
    const result = await getClient().graphql({
      query: ANALYZE_SKETCH,
      variables: { imageBase64 },
    });
    return result.data.analyzeSketch;
  } catch (error) {
    console.error('analyzeSketch error:', error);
    return null;
  }
}

