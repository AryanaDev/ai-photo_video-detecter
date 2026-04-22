import type {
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

type RawSession = Record<string, any>;

const terminalStatuses = new Set(["completed", "warning", "failed"]);

const ensureOk = async (response: Response) => {
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Request failed with ${response.status}`);
  }

  return response;
};

const request = async <T>(path: string, accessToken: string, init?: RequestInit): Promise<T> => {
  const response = await fetch(`${env.apiBaseUrl}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${accessToken}`,
      ...(init?.headers ?? {}),
    },
  });

  await ensureOk(response);
  return response.json() as Promise<T>;
};

const mapMediaAsset = (raw: Record<string, any>) => ({
  id: raw.id,
  originalFilename: raw.original_filename,
  storageBucket: raw.storage_bucket,
  storagePath: raw.storage_path,
  mediaKind: raw.media_kind as MediaKind,
  mimeType: raw.mime_type,
  sizeBytes: raw.size_bytes,
  sha256: raw.sha256 ?? null,
});

const mapSession = (raw: RawSession): AnalysisSession => ({
  id: raw.id,
  userId: raw.user_id,
  status: raw.status,
  verdictLabel: raw.verdict_label ?? null,
  trustScore: raw.trust_score ?? null,
  summary: raw.summary ?? null,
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
  async listSessions(accessToken: string): Promise<AnalysisSession[]> {
    const raw = await request<Record<string, any>[]>("/sessions", accessToken);
    return raw.map(mapSession);
  },
  async getSessionResults(accessToken: string, sessionId: string): Promise<AnalysisResultsResponse> {
    const raw = await request<Record<string, any>>(`/sessions/${sessionId}/results`, accessToken);
    return {
      session: mapSession(raw.session),
      layers: (raw.layers ?? []).map(mapLayer),
      evidenceItems: (raw.evidence_items ?? []).map(mapEvidence),
      contradictionItems: (raw.contradiction_items ?? []).map(mapContradiction),
      timeline: (raw.timeline ?? []).map(mapTimeline),
    };
  },
  async getSessionStatus(accessToken: string, sessionId: string): Promise<SessionStatusResponse> {
    const raw = await request<Record<string, any>>(`/sessions/${sessionId}/status`, accessToken);
    return {
      session: mapSession(raw.session),
      timeline: (raw.timeline ?? []).map(mapTimeline),
    };
  },
  async createSession(accessToken: string, payload: CreateSessionRequest): Promise<AnalysisSession> {
    const raw = await request<Record<string, any>>("/sessions", accessToken, {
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
  async startSession(accessToken: string, sessionId: string) {
    return request<Record<string, any>>(`/sessions/${sessionId}/start`, accessToken, {
      method: "POST",
    });
  },
};
