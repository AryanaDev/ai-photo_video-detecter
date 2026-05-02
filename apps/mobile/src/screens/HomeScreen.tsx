import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useQuery } from "@tanstack/react-query";
import { NativeStackScreenProps } from "@react-navigation/native-stack";

import { Card, MutedText, Screen, SectionTitle, ValueBadge } from "@forensic-trust/ui";
import type { AnalysisReport } from "@forensic-trust/shared-types";

import type { RootStackParamList } from "../navigation/AppNavigator";
import { useAuth } from "../lib/auth";
import { api } from "../lib/api";

type Props = NativeStackScreenProps<RootStackParamList, "Home">;

export function HomeScreen({ navigation }: Props) {
  const { session, signOut } = useAuth();

  const sessionsQuery = useQuery({
    queryKey: ["sessions", session?.user.id],
    queryFn: () => api.listSessions(session!),
    enabled: Boolean(session),
  });

  return (
    <Screen>
      <Card>
        <SectionTitle>Account</SectionTitle>
        <Text style={styles.heading}>{session?.user.email ?? "Authenticated user"}</Text>
        <MutedText>Upload media, launch analysis, and track forensic signals layer-by-layer.</MutedText>
        <View style={styles.actions}>
          <Pressable style={styles.primaryAction} onPress={() => navigation.navigate("NewAnalysis")}>
            <Text style={styles.primaryText}>New Analysis</Text>
          </Pressable>
          <Pressable style={styles.secondaryAction} onPress={() => navigation.navigate("History")}>
            <Text style={styles.secondaryText}>History</Text>
          </Pressable>
          <Pressable style={styles.ghostAction} onPress={() => void signOut()}>
            <Text style={styles.ghostText}>Sign Out</Text>
          </Pressable>
        </View>
      </Card>

      <Card>
        <SectionTitle>Recent Sessions</SectionTitle>
        {sessionsQuery.isLoading ? <MutedText>Loading recent analyses...</MutedText> : null}
        {sessionsQuery.data?.slice(0, 3).map((item) => {
          const aiScore = readNumber(item.reportJson ?? null, "aiLikelihoodScore", "aiScore");
          const humanScore = readNumber(item.reportJson ?? null, "humanOriginScore", "realScore", "humanScore");
          const resultLabel = readString(item.reportJson ?? null, "resultLabel", "aiLikelihoodLabel");

          return (
            <Pressable
              key={item.id}
              style={styles.sessionCard}
              onPress={() => navigation.navigate("AnalysisDetail", { sessionId: item.id })}
            >
              <Text style={styles.sessionTitle}>{item.mediaAsset.originalFilename}</Text>
              <View style={styles.row}>
                <ValueBadge severity={severityForStatus(item.status)}>{item.status}</ValueBadge>
                <Text style={styles.scoreText}>{resultLabel ?? "Pending"}</Text>
              </View>
              <MutedText>
                {aiScore === null || humanScore === null
                  ? item.summary ?? "No summary yet."
                  : `AI ${aiScore}/100 · Real/Human-Origin ${humanScore}/100`}
              </MutedText>
              {item.summary ? <MutedText>{item.summary}</MutedText> : null}
            </Pressable>
          );
        })}
        {!sessionsQuery.data?.length && !sessionsQuery.isLoading ? (
          <MutedText>No analyses yet. Start with a photo or video upload.</MutedText>
        ) : null}
      </Card>
    </Screen>
  );
}

const severityForStatus = (status: string) => {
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

const readNumber = (report: AnalysisReport | null, ...keys: string[]): number | null => {
  if (!report) {
    return null;
  }

  for (const key of keys) {
    const value = report[key];
    if (typeof value === "number") {
      return value;
    }
  }

  return null;
};

const readString = (report: AnalysisReport | null, ...keys: string[]): string | null => {
  if (!report) {
    return null;
  }

  for (const key of keys) {
    const value = report[key];
    if (typeof value === "string" && value.trim()) {
      return value;
    }
  }

  return null;
};

const styles = StyleSheet.create({
  heading: {
    fontSize: 20,
    fontWeight: "700",
    color: "#20201d",
  },
  actions: {
    gap: 10,
    marginTop: 8,
  },
  primaryAction: {
    backgroundColor: "#20201d",
    paddingVertical: 14,
    borderRadius: 12,
    alignItems: "center",
  },
  primaryText: {
    color: "#ffffff",
    fontWeight: "700",
  },
  secondaryAction: {
    borderWidth: 1,
    borderColor: "#cbc7bd",
    paddingVertical: 14,
    borderRadius: 12,
    alignItems: "center",
  },
  secondaryText: {
    color: "#20201d",
    fontWeight: "700",
  },
  ghostAction: {
    paddingVertical: 10,
    alignItems: "center",
  },
  ghostText: {
    color: "#5f5a52",
    fontWeight: "600",
  },
  sessionCard: {
    borderTopWidth: 1,
    borderTopColor: "#efede6",
    paddingTop: 10,
    gap: 6,
  },
  sessionTitle: {
    fontSize: 15,
    fontWeight: "600",
    color: "#1f1f1c",
  },
  row: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  scoreText: {
    color: "#49463f",
    fontWeight: "600",
  },
});
