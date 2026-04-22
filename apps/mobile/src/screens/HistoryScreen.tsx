import React from "react";
import { Pressable, StyleSheet, Text } from "react-native";
import { useQuery } from "@tanstack/react-query";
import { NativeStackScreenProps } from "@react-navigation/native-stack";

import { Card, MutedText, Screen, SectionTitle, ValueBadge } from "@forensic-trust/ui";

import type { RootStackParamList } from "../navigation/AppNavigator";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";

type Props = NativeStackScreenProps<RootStackParamList, "History">;

export function HistoryScreen({ navigation }: Props) {
  const { session } = useAuth();
  const accessToken = session?.access_token ?? "";

  const historyQuery = useQuery({
    queryKey: ["sessions", accessToken, "history"],
    queryFn: () => api.listSessions(accessToken),
    enabled: Boolean(accessToken),
  });

  return (
    <Screen>
      <Card>
        <SectionTitle>History</SectionTitle>
        <MutedText>Every session stored for the current authenticated user.</MutedText>
      </Card>

      {historyQuery.data?.map((item) => (
        <Pressable
          key={item.id}
          style={styles.entry}
          onPress={() => navigation.navigate("AnalysisDetail", { sessionId: item.id })}
        >
          <Text style={styles.filename}>{item.mediaAsset.originalFilename}</Text>
          <ValueBadge severity={item.status === "failed" ? "bad" : item.status === "completed" ? "good" : "warn"}>
            {item.status}
          </ValueBadge>
          <Text style={styles.summary}>{item.summary ?? "Analysis still in progress."}</Text>
        </Pressable>
      ))}

      {!historyQuery.data?.length && !historyQuery.isLoading ? (
        <Card>
          <MutedText>No session history yet.</MutedText>
        </Card>
      ) : null}
    </Screen>
  );
}

const styles = StyleSheet.create({
  entry: {
    backgroundColor: "#ffffff",
    borderColor: "#d8d6d0",
    borderWidth: 1,
    borderRadius: 14,
    padding: 14,
    gap: 8,
  },
  filename: {
    fontWeight: "700",
    color: "#20201d",
  },
  summary: {
    color: "#4b4842",
    fontSize: 13,
  },
});
