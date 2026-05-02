export type MediaKind = "image" | "video";

export type LayerKey =
  | "l1_metadata"
  | "l2_visual"
  | "l3_physics"
  | "l4_provenance"
  | "l5_audio"
  | "l6_scoring";

export type LayerStatus =
  | "pending"
  | "running"
  | "completed"
  | "warning"
  | "failed"
  | "unsupported"
  | "not_applicable";

export type SessionStatus =
  | "pending"
  | "ready"
  | "running"
  | "completed"
  | "warning"
  | "failed";

export type VerdictLabel =
  | "likely_real"
  | "likely_ai"
  | "manipulated"
  | "replayed_screen"
  | "suspicious"
  | "inconclusive";

export interface AnalysisReport {
  aiScore?: number | null;
  aiLikelihoodScore?: number | null;
  humanScore?: number | null;
  realScore?: number | null;
  humanOriginScore?: number | null;
  resultLabel?: string | null;
  aiLikelihoodLabel?: string | null;
  aiLikelihoodReason?: string | null;
  finalTrustScore?: number | null;
  verdict?: string | null;
  internalVerdict?: string | null;
  confidenceLabel?: string | null;
  binaryDecision?: "ai" | "real" | "uncertain" | null;
  binaryConfidence?: number | null;
  binaryReason?: string | null;
  [key: string]: unknown;
}

export interface EvidenceItem {
  id: string;
  layerKey: LayerKey;
  title: string;
  detail: string;
  severity: "low" | "medium" | "high";
  signal: "supports_authenticity" | "supports_suspicion" | "neutral";
  metricValue?: number | null;
  createdAt: string;
}

export interface ContradictionItem {
  id: string;
  title: string;
  detail: string;
  severity: "low" | "medium" | "high";
  impactedLayers: LayerKey[];
  createdAt: string;
}

export interface LayerResult {
  id: string;
  sessionId: string;
  layerKey: LayerKey;
  status: LayerStatus;
  summary: string;
  scoreContribution: number;
  confidence: number;
  warnings: string[];
  details: Record<string, unknown>;
  createdAt: string;
  updatedAt: string;
}

export interface ProcessingTimelineItem {
  id: string;
  stage: string;
  status: "queued" | "running" | "completed" | "warning" | "failed";
  message: string;
  progressPercent: number;
  startedAt?: string | null;
  completedAt?: string | null;
}

export interface MediaAsset {
  id: string;
  originalFilename: string;
  storageBucket: string;
  storagePath: string;
  previewStoragePath?: string | null;
  mediaKind: MediaKind;
  mimeType: string;
  sizeBytes: number;
  sha256?: string | null;
  extension?: string | null;
}

export interface AnalysisSession {
  id: string;
  userId: string;
  status: SessionStatus;
  verdictLabel: VerdictLabel | null;
  trustScore: number | null;
  summary: string | null;
  reportJson?: AnalysisReport | null;
  createdAt: string;
  updatedAt: string;
  startedAt?: string | null;
  completedAt?: string | null;
  progressPercent: number;
  mediaAsset: MediaAsset;
}

export interface CreateSessionRequest {
  originalFilename: string;
  storageBucket: string;
  storagePath: string;
  mediaKind: MediaKind;
  mimeType: string;
  sizeBytes: number;
}

export interface CreateSessionResponse {
  session: AnalysisSession;
}

export interface SessionStatusResponse {
  session: AnalysisSession;
  timeline: ProcessingTimelineItem[];
}

export interface AnalysisResultsResponse {
  session: AnalysisSession;
  layers: LayerResult[];
  evidenceItems: EvidenceItem[];
  contradictionItems: ContradictionItem[];
  timeline: ProcessingTimelineItem[];
}
