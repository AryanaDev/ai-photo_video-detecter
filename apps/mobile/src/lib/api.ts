import type {
  AnalysisReport,
  AnalysisResultsResponse,
  AnalysisSession,
  ContradictionItem,
  CreateSessionRequest,
  LayerResult,
  MediaKind,
  ProcessingTimelineItem,
  SessionStatusResponse,
} from "@forensic-trust/shared-types";

import { env } from "./env";

type ApiAuth = {
  accessToken: string;
  user: {
    id: string;
  };
};

type UploadValue = Blob | { uri: string; name: string; type: string };
type TimedRequestInit = RequestInit & { timeoutMs?: number };

type RawSession = Record<string, any>;

const terminalStatuses = new Set(["completed", "warning", "failed"]);
const DEFAULT_REQUEST_TIMEOUT_MS = 15_000;
const UPLOAD_REQUEST_TIMEOUT_MS = 60_000;

const ensureOk = async (response: Response) => {
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Request failed with ${response.status}`);
  }

  return response;
};

const authHeaders = (auth: ApiAuth, headers?: Record<string, string>) => ({
  ...(headers ?? {}),
  ...(env.localDevMode
    ? {
        "x-dev-user-id": auth.user.id || env.localDevUserId,
      }
    : {
        Authorization: `Bearer ${auth.accessToken}`,
      }),
});

const fetchWithTimeout = async (url: string, init: RequestInit, timeoutMs: number) => {
  if (typeof AbortController === "undefined") {
    return fetch(url, init);
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  try {
    return await fetch(url, {
      ...init,
      signal: controller.signal,
    });
  } catch (error) {
    if (controller.signal.aborted) {
      throw new Error(
        `Timed out after ${Math.round(timeoutMs / 1000)}s reaching ${url}. ` +
          `Check that the backend is running and EXPO_PUBLIC_API_BASE_URL (${env.apiBaseUrl}) is correct.`
      );
    }

    if (error instanceof Error) {
      throw new Error(
        `Unable to reach ${url}: ${error.message}. ` +
          `Check that the backend is running and EXPO_PUBLIC_API_BASE_URL (${env.apiBaseUrl}) is correct.`
      );
    }

    throw error;
  } finally {
    clearTimeout(timeout);
  }
};

const request = async <T>(path: string, auth: ApiAuth, init?: TimedRequestInit): Promise<T> => {
  const url = `${env.apiBaseUrl}${path}`;
  const response = await fetchWithTimeout(
    url,
    {
      ...init,
      headers: authHeaders(auth, {
        "Content-Type": "application/json",
        ...(init?.headers as Record<string, string> | undefined),
      }),
    },
    init?.timeoutMs ?? DEFAULT_REQUEST_TIMEOUT_MS
  );

  await ensureOk(response);
  return response.json() as Promise<T>;
};

const mapMediaAsset = (raw: Record<string, any>) => ({
  id: raw.id,
  originalFilename: raw.original_filename,
  storageBucket: raw.storage_bucket,
  storagePath: raw.storage_path,
  previewStoragePath: raw.preview_storage_path ?? null,
  mediaKind: raw.media_kind as MediaKind,
  mimeType: raw.mime_type,
  sizeBytes: raw.size_bytes,
  sha256: raw.sha256 ?? null,
  extension: raw.extension ?? null,
});

const mapReportJson = (raw: Record<string, any> | null | undefined): AnalysisReport | null => {
  if (!raw) {
    return null;
  }

  return {
    ...raw,
    aiScore: raw.ai_score ?? raw.ai_likelihood_score ?? null,
    aiLikelihoodScore: raw.ai_likelihood_score ?? raw.ai_score ?? null,
    humanScore: raw.human_score ?? null,
    realScore: raw.real_score ?? raw.human_origin_score ?? raw.human_score ?? null,
    humanOriginScore: raw.human_origin_score ?? raw.real_score ?? raw.human_score ?? null,
    resultLabel: raw.result_label ?? null,
    aiLikelihoodLabel: raw.ai_likelihood_label ?? null,
    aiLikelihoodReason: raw.ai_likelihood_reason ?? null,
    finalTrustScore: raw.final_trust_score ?? null,
    verdict: raw.verdict ?? null,
    internalVerdict: raw.internal_verdict ?? null,
    confidenceLabel: raw.confidence_label ?? null,
    binaryDecision: raw.binary_decision ?? null,
    binaryConfidence: raw.binary_confidence ?? null,
    binaryReason: raw.binary_reason ?? null,
  };
};

const mapSession = (raw: RawSession): AnalysisSession => ({
  id: raw.id,
  userId: raw.user_id,
  status: raw.status,
  verdictLabel: raw.verdict_label ?? null,
  trustScore: raw.trust_score ?? null,
  summary: raw.summary ?? null,
  reportJson: mapReportJson(raw.report_json as Record<string, any> | null | undefined),
  createdAt: raw.created_at,
  updatedAt: raw.updated_at,
  startedAt: raw.started_at ?? null,
  completedAt: raw.completed_at ?? null,
  progressPercent: raw.progress_percent,
  mediaAsset: mapMediaAsset(raw.media_asset),
});

const mapLayer = (raw: Record<string, any>): LayerResult => ({
  id: raw.id,
  sessionId: raw.session_id,
  layerKey: raw.layer_key,
  status: raw.status,
  summary: raw.summary,
  scoreContribution: raw.score_contribution,
  confidence: raw.confidence,
  warnings: raw.warnings ?? [],
  details: raw.details ?? {},
  createdAt: raw.created_at,
  updatedAt: raw.updated_at,
});

const mapEvidence = (raw: Record<string, any>) => ({
  id: raw.id,
  layerKey: raw.layer_key,
  title: raw.title,
  detail: raw.detail,
  severity: raw.severity,
  signal: raw.signal,
  metricValue: raw.metric_value ?? null,
  createdAt: raw.created_at,
});

const mapContradiction = (raw: Record<string, any>): ContradictionItem => ({
  id: raw.id,
  title: raw.title,
  detail: raw.detail,
  severity: raw.severity,
  impactedLayers: raw.impacted_layers ?? [],
  createdAt: raw.created_at,
});

const mapTimeline = (raw: Record<string, any>): ProcessingTimelineItem => ({
  id: raw.id,
  stage: raw.stage,
  status: raw.status,
  message: raw.message,
  progressPercent: raw.progress_percent,
  startedAt: raw.started_at ?? null,
  completedAt: raw.completed_at ?? null,
});

export const api = {
  terminalStatuses,
  async listSessions(auth: ApiAuth): Promise<AnalysisSession[]> {
    const raw = await request<Record<string, any>[]>("/sessions", auth);
    return raw.map(mapSession);
  },
  async getSessionResults(auth: ApiAuth, sessionId: string): Promise<AnalysisResultsResponse> {
    const raw = await request<Record<string, any>>(`/sessions/${sessionId}/results`, auth);
    return {
      session: mapSession(raw.session),
      layers: (raw.layers ?? []).map(mapLayer),
      evidenceItems: (raw.evidence_items ?? []).map(mapEvidence),
      contradictionItems: (raw.contradiction_items ?? []).map(mapContradiction),
      timeline: (raw.timeline ?? []).map(mapTimeline),
    };
  },
  async getSessionStatus(auth: ApiAuth, sessionId: string): Promise<SessionStatusResponse> {
    const raw = await request<Record<string, any>>(`/sessions/${sessionId}/status`, auth);
    return {
      session: mapSession(raw.session),
      timeline: (raw.timeline ?? []).map(mapTimeline),
    };
  },
  async createSession(auth: ApiAuth, payload: CreateSessionRequest): Promise<AnalysisSession> {
    const raw = await request<Record<string, any>>("/sessions", auth, {
      method: "POST",
      body: JSON.stringify({
        original_filename: payload.originalFilename,
        storage_bucket: payload.storageBucket,
        storage_path: payload.storagePath,
        media_kind: payload.mediaKind,
        mime_type: payload.mimeType,
        size_bytes: payload.sizeBytes,
      }),
    });
    return mapSession(raw.session);
  },
  async startSession(auth: ApiAuth, sessionId: string) {
    return request<Record<string, any>>(`/sessions/${sessionId}/start`, auth, {
      method: "POST",
    });
  },
  async uploadAndStartLocalSession(
    auth: ApiAuth,
    payload: {
      fileName: string;
      file: UploadValue;
      mediaKind: MediaKind;
      mimeType: string;
    }
  ): Promise<{ session: AnalysisSession; accepted: boolean }> {
    const formData = new FormData();
    formData.append("media_kind", payload.mediaKind);
    if (typeof Blob !== "undefined" && payload.file instanceof Blob) {
      formData.append("file", payload.file, payload.fileName);
    } else {
      formData.append("file", payload.file as any);
    }

    const url = `${env.apiBaseUrl}/sessions/upload`;
    const response = await fetchWithTimeout(
      url,
      {
        method: "POST",
        headers: authHeaders(auth),
        body: formData,
      },
      UPLOAD_REQUEST_TIMEOUT_MS
    );

    await ensureOk(response);
    const raw = (await response.json()) as Record<string, any>;
    return {
      session: mapSession(raw.session),
      accepted: Boolean(raw.accepted),
    };
  },
};
