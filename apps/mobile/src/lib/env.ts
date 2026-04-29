const PLACEHOLDER_FRAGMENTS = [
  "your-project-id",
  "your-supabase",
  "your-lan-ip",
  "example.supabase.co",
  "your-supabase-anon-key",
];

const requireEnv = (value: string | undefined, key: string) => {
  if (!value) {
    throw new Error(`Missing required env var: ${key}`);
  }

  return value;
};

const isConfiguredValue = (value: string | undefined) => {
  if (!value) {
    return false;
  }

  const normalized = value.trim().toLowerCase();
  if (!normalized) {
    return false;
  }

  return !PLACEHOLDER_FRAGMENTS.some((fragment) => normalized.includes(fragment));
};

const isTruthy = (value: string | undefined) =>
  value !== undefined && ["1", "true", "yes", "on"].includes(value.trim().toLowerCase());

const normalizeUrl = (value: string) => value.replace(/\/$/, "");

const isLoopbackHost = (hostname: string) => hostname === "localhost" || hostname === "127.0.0.1";

const isPrivateIpv4Host = (hostname: string) => {
  const parts = hostname.split(".").map((part) => Number.parseInt(part, 10));
  if (parts.length !== 4 || parts.some((part) => Number.isNaN(part) || part < 0 || part > 255)) {
    return false;
  }

  if (parts[0] === 10 || parts[0] === 127) {
    return true;
  }
  if (parts[0] === 192 && parts[1] === 168) {
    return true;
  }

  return parts[0] === 172 && parts[1] >= 16 && parts[1] <= 31;
};

const configuredSupabaseUrl = process.env.EXPO_PUBLIC_SUPABASE_URL;
const configuredSupabaseAnonKey = process.env.EXPO_PUBLIC_SUPABASE_ANON_KEY;
const localDevMode =
  isTruthy(process.env.EXPO_PUBLIC_LOCAL_DEV_MODE) ||
  !isConfiguredValue(configuredSupabaseUrl) ||
  !isConfiguredValue(configuredSupabaseAnonKey);

const resolveApiBaseUrl = () => {
  const configuredApiBaseUrl = normalizeUrl(
    requireEnv(process.env.EXPO_PUBLIC_API_BASE_URL, "EXPO_PUBLIC_API_BASE_URL")
  );

  if (typeof window === "undefined" || !localDevMode) {
    return configuredApiBaseUrl;
  }

  try {
    const configuredUrl = new URL(configuredApiBaseUrl);
    const currentUrl = new URL(window.location.origin);
    const currentHost = currentUrl.hostname;
    const shouldUseCurrentHost =
      configuredUrl.hostname !== currentHost &&
      (isLoopbackHost(currentHost) || isPrivateIpv4Host(currentHost));

    if (!shouldUseCurrentHost) {
      return configuredApiBaseUrl;
    }

    configuredUrl.hostname = currentHost;
    return normalizeUrl(configuredUrl.toString());
  } catch {
    return configuredApiBaseUrl;
  }
};

export const env = {
  localDevMode,
  localDevUserId: process.env.EXPO_PUBLIC_LOCAL_DEV_USER_ID?.trim() || "iphone12-tester",
  supabaseUrl: configuredSupabaseUrl,
  supabaseAnonKey: configuredSupabaseAnonKey,
  apiBaseUrl: resolveApiBaseUrl(),
  sentryDsn: process.env.EXPO_PUBLIC_SENTRY_DSN,
  posthogKey: process.env.EXPO_PUBLIC_POSTHOG_KEY,
  posthogHost: process.env.EXPO_PUBLIC_POSTHOG_HOST,
};
