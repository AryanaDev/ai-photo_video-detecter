import React from "react";
import { ScrollView, StyleSheet, Text, View } from "react-native";
import { useQuery } from "@tanstack/react-query";
import { NativeStackScreenProps } from "@react-navigation/native-stack";

import { Card, MutedText, Screen, SectionTitle, ValueBadge } from "@forensic-trust/ui";

import type { RootStackParamList } from "../navigation/AppNavigator";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

type Props = NativeStackScreenProps<RootStackParamList, "AnalysisDetail">;

export function AnalysisDetailScreen({ route }: Props) {
  const { session } = useAuth();
  const accessToken = session?.access_token ?? "";
  const { sessionId } = route.params;

  const statusQuery = useQuery({
    queryKey: ["session-status", sessionId, accessToken],
    queryFn: () => api.getSessionStatus(accessToken, sessionId),
    enabled: Boolean(accessToken),
    refetchInterval: (query) => {
      const currentStatus = query.state.data?.session.status;
      return currentStatus && api.terminalStatuses.has(currentStatus) ? false : 3_000;
    },
  });

  const resultsQuery = useQuery({
    queryKey: ["session-results", sessionId, accessToken],
    queryFn: () => api.getSessionResults(accessToken, sessionId),
    enabled: Boolean(accessToken),
    refetchInterval: (query) => {
      const currentStatus = query.state.data?.session.status ?? statusQuery.data?.session.status;
      return currentStatus && api.terminalStatuses.has(currentStatus) ? false : 3_000;
    },
  });

  const payload = resultsQuery.data;
  const statusPayload = statusQuery.data;
  const sessionView = payload?.session ?? statusPayload?.session;

  return (
    <Screen>
      <ScrollView contentContainerStyle={styles.scrollContent}>
        <Card>
          <SectionTitle>Verdict</SectionTitle>
          <Text style={styles.filename}>{sessionView?.mediaAsset.originalFilename ?? sessionId}</Text>
          <View style={styles.row}>
            <ValueBadge severity={severityForSession(sessionView?.status)}>{sessionView?.status ?? "loading"}</ValueBadge>
            <Text style={styles.score}>
              {sessionView?.trustScore === null || sessionView?.trustScore === undefined
                ? "Calculating"
                : `${sessionView.trustScore}/100`}
            </Text>
          </View>
          <Text style={styles.summary}>{sessionView?.summary ?? "Waiting for the first layer result."}</Text>
          <MutedText>Progress: {sessionView?.progressPercent ?? 0}%</MutedText>
        </Card>

        <Card>
          <SectionTitle>Layer Results</SectionTitle>
          {payload?.layers.map((layer) => (
            <View key={layer.id} style={styles.layer}>
              <View style={styles.row}>
                <Text style={styles.layerName}>{layer.layerKey}</Text>
                <ValueBadge severity={severityForLayer(layer.status)}>{layer.status}</ValueBadge>
              </View>
              <Text style={styles.layerSummary}>{layer.summary}</Text>
              <MutedText>
                Signal {layer.scoreContribution.toFixed(1)} | Confidence {(layer.confidence * 100).toFixed(0)}%
              </MutedText>
            </View>
          ))}
          {!payload?.layers.length ? <MutedText>No layer results stored yet.</MutedText> : null}
        </Card>

        <Card>
          <SectionTitle>Evidence</SectionTitle>
          {payload?.evidenceItems.map((item) => (
            <View key={item.id} style={styles.entry}>
              <Text style={styles.entryTitle}>{item.title}</Text>
              <MutedText>{item.detail}</MutedText>
              <MutedText>
                {item.layerKey} | {item.signal} | {item.severity}
              </MutedText>
            </View>
          ))}
          {!payload?.evidenceItems.length ? <MutedText>No evidence items stored yet.</MutedText> : null}
        </Card>

        <Card>
          <SectionTitle>Contradictions</SectionTitle>
          {payload?.contradictionItems.map((item) => (
            <View key={item.id} style={styles.entry}>
              <Text style={styles.entryTitle}>{item.title}</Text>
              <MutedText>{item.detail}</MutedText>
              <MutedText>
                {item.impactedLayers.join(", ")} | {item.severity}
              </MutedText>
            </View>
          ))}
          {!payload?.contradictionItems.length ? (
            <MutedText>No contradiction penalties recorded yet.</MutedText>
          ) : null}
        </Card>

        <Card>
          <SectionTitle>Processing Timeline</SectionTitle>
          {(payload?.timeline ?? statusPayload?.timeline ?? []).map((item) => (
            <View key={item.id} style={styles.entry}>
              <Text style={styles.entryTitle}>
                {item.stage} · {item.status}
              </Text>
              <MutedText>{item.message}</MutedText>
              <MutedText>{item.progressPercent}%</MutedText>
            </View>
          ))}
        </Card>

        <Card>
          <SectionTitle>Heatmap Overlay</SectionTitle>
          <MutedText>
            Placeholder only. The API already reserves a future-ready location for overlay artifacts, but no
            visual heatmap rendering is implemented in this MVP.
          </MutedText>
        </Card>
      </ScrollView>
    </Screen>
  );
}

const severityForSession = (status?: string) => {
  switch (status) {
    case "completed":
      return "good";
    case "warning":
      return "warn";
    case "failed":
      return "bad";
    default:
      return "default";
  }
};

const severityForLayer = (status: string) => {
  switch (status) {
    case "completed":
      return "good";
    case "warning":
    case "unsupported":
      return "warn";
    case "failed":
      return "bad";
    default:
      return "default";
  }
};

const styles = StyleSheet.create({
  scrollContent: {
    gap: 12,
    paddingBottom: 32,
  },
  filename: {
    fontWeight: "700",
    fontSize: 18,
    color: "#20201d",
  },
  row: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: 12,
  },
  score: {
    fontWeight: "700",
    color: "#20201d",
  },
  summary: {
    fontSize: 15,
    color: "#31302c",
  },
  layer: {
    borderTopWidth: 1,
    borderTopColor: "#ece9e2",
    paddingTop: 10,
    gap: 6,
  },
  layerName: {
    fontWeight: "700",
    color: "#20201d",
  },
  layerSummary: {
    color: "#36332f",
  },
  entry: {
    borderTopWidth: 1,
    borderTopColor: "#ece9e2",
    paddingTop: 10,
    gap: 4,
  },
  entryTitle: {
    fontWeight: "700",
    color: "#20201d",
  },
});
