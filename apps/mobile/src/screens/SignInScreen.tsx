import React, { useState } from "react";
import { Alert, Pressable, StyleSheet, Text, TextInput, View } from "react-native";

import { Card, MutedText, Screen, SectionTitle } from "@forensic-trust/ui";

import { useAuth } from "../lib/auth";
import { env } from "../lib/env";
import { observe } from "../lib/observability";

export function SignInScreen() {
  const { signIn } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const onSubmit = async () => {
    try {
      setSubmitting(true);
      await signIn(email.trim(), password);
    } catch (error) {
      observe.captureError(error);
      Alert.alert("Sign in failed", error instanceof Error ? error.message : "Unknown error");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Screen>
      <View style={styles.header}>
        <Text style={styles.title}>Forensic Trust</Text>
        <Text style={styles.subtitle}>Minimal MVP client for media authenticity analysis.</Text>
      </View>

      <Card>
        <SectionTitle>{env.localDevMode ? "Local Test Mode" : "Account Sign In"}</SectionTitle>
        <MutedText>
          {env.localDevMode
            ? "Supabase is bypassed for local iPhone testing. Continue directly into the app."
            : "Use a Supabase email/password account created in your project."}
        </MutedText>
        {!env.localDevMode ? (
          <>
            <TextInput
              autoCapitalize="none"
              autoComplete="email"
              keyboardType="email-address"
              placeholder="Email"
              style={styles.input}
              value={email}
              onChangeText={setEmail}
            />
            <TextInput
              autoCapitalize="none"
              autoComplete="password"
              placeholder="Password"
              secureTextEntry
              style={styles.input}
              value={password}
              onChangeText={setPassword}
            />
          </>
        ) : null}
        <Pressable disabled={submitting} style={styles.primaryButton} onPress={onSubmit}>
          <Text style={styles.primaryButtonText}>
            {submitting
              ? env.localDevMode
                ? "Opening..."
                : "Signing In..."
              : env.localDevMode
              ? "Enter Local Test Mode"
              : "Sign In"}
          </Text>
        </Pressable>
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: {
    paddingTop: 72,
    gap: 8,
  },
  title: {
    fontSize: 32,
    fontWeight: "800",
    color: "#20201d",
  },
  subtitle: {
    fontSize: 15,
    color: "#5b5851",
  },
  input: {
    borderWidth: 1,
    borderColor: "#d6d3cb",
    borderRadius: 12,
    paddingHorizontal: 12,
    paddingVertical: 12,
    fontSize: 16,
    backgroundColor: "#faf9f6",
  },
  primaryButton: {
    backgroundColor: "#20201d",
    borderRadius: 12,
    paddingVertical: 14,
    alignItems: "center",
  },
  primaryButtonText: {
    color: "#ffffff",
    fontWeight: "700",
    fontSize: 15,
  },
});
