export const UNSUPPORTED_MEDIA_MESSAGE =
  "Unsupported file type. Please upload JPG, PNG, WEBP, HEIC, MP4, MOV, or WEBM.";

const IMAGE_EXTENSIONS = new Set(["jpg", "jpeg", "png", "webp", "heic", "heif"]);
const VIDEO_EXTENSIONS = new Set(["mp4", "mov", "webm"]);
const MIME_ALIASES: Record<string, string> = {
  "image/jpg": "image/jpeg",
  "image/pjpeg": "image/jpeg",
  "image/x-png": "image/png",
  "image/heic-sequence": "image/heic",
  "image/heif-sequence": "image/heif",
  "video/x-quicktime": "video/quicktime",
};

const normalizeMime = (value: string | undefined | null) => {
  const normalized = value?.trim().toLowerCase();
  if (!normalized) {
    return null;
  }

  return MIME_ALIASES[normalized] ?? normalized;
};

const extensionOf = (fileName: string) => {
  const parts = fileName.toLowerCase().split(".");
  return parts.length > 1 ? parts.at(-1) ?? null : null;
};

export function validateSupportedMediaFile(params: {
  fileName: string;
  mimeType?: string | null;
  mediaKind?: "image" | "video" | null;
}) {
  const extension = extensionOf(params.fileName);
  const normalizedMime = normalizeMime(params.mimeType);

  if (!extension || (!IMAGE_EXTENSIONS.has(extension) && !VIDEO_EXTENSIONS.has(extension))) {
    throw new Error(UNSUPPORTED_MEDIA_MESSAGE);
  }

  const inferredKind = IMAGE_EXTENSIONS.has(extension) ? "image" : "video";
  if (params.mediaKind && params.mediaKind !== inferredKind) {
    throw new Error(UNSUPPORTED_MEDIA_MESSAGE);
  }

  if (normalizedMime && normalizedMime !== "application/octet-stream" && normalizedMime !== "binary/octet-stream") {
    if (inferredKind === "image" && !normalizedMime.startsWith("image/")) {
      throw new Error(UNSUPPORTED_MEDIA_MESSAGE);
    }
    if (inferredKind === "video" && !normalizedMime.startsWith("video/")) {
      throw new Error(UNSUPPORTED_MEDIA_MESSAGE);
    }
  }

  return { extension, mediaKind: inferredKind };
}
