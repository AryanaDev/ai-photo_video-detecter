import React, { PropsWithChildren } from "react";
import { StyleSheet, Text, View, ViewStyle } from "react-native";

type Severity = "default" | "good" | "warn" | "bad";

export function Screen({ children }: PropsWithChildren) {
  return <View style={styles.screen}>{children}</View>;
}

export function Card({
  children,
  style,
}: PropsWithChildren<{ style?: ViewStyle }>) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function SectionTitle({ children }: PropsWithChildren) {
  return <Text style={styles.sectionTitle}>{children}</Text>;
}

export function ValueBadge({
  children,
  severity = "default",
}: PropsWithChildren<{ severity?: Severity }>) {
  return <Text style={[styles.badge, badgeStyles[severity]]}>{children}</Text>;
}

export function MutedText({ children }: PropsWithChildren) {
  return <Text style={styles.muted}>{children}</Text>;
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: "#f4f4f1",
    padding: 16,
    gap: 12,
  },
  card: {
    backgroundColor: "#ffffff",
    borderWidth: 1,
    borderColor: "#d8d6d0",
    borderRadius: 14,
    padding: 14,
    gap: 8,
  },
  sectionTitle: {
    fontSize: 18,
    fontWeight: "700",
    color: "#20201d",
  },
  muted: {
    color: "#69665f",
    fontSize: 13,
  },
  badge: {
    alignSelf: "flex-start",
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: 999,
    fontSize: 12,
    fontWeight: "700",
    overflow: "hidden",
  },
});

const badgeStyles = StyleSheet.create({
  default: {
    backgroundColor: "#ebe9e1",
    color: "#20201d",
  },
  good: {
    backgroundColor: "#d6f5de",
    color: "#105827",
  },
  warn: {
    backgroundColor: "#fff0c8",
    color: "#7c5600",
  },
  bad: {
    backgroundColor: "#ffd9d3",
    color: "#7d1a0d",
  },
});
