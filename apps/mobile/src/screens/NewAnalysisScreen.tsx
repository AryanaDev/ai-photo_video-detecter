import React, { useState } from "react";
import { Alert, Pressable, StyleSheet, Text, View } from "react-native";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { NativeStackScreenProps } from "@react-navigation/native-stack";
import * as ImagePicker from "expo-image-picker";

import { Card, MutedText, Screen, SectionTitle } from "@forensic-trust/ui";

import type { RootStackParamList } from "../navigation/AppNavigator";
import { useAuth } from "../lib/auth";
import { api } from "../lib/api";
import { observe } from "../lib/observability";
import { supabase } from "../lib/supabase";

type Props = NativeStackScreenProps<RootStackParamList, "NewAnalysis">;

const safeFileName = (value: string) =>
  value.replace(/[^a-zA-Z0-9._-]/g, "_") || `upload-${Date.now()}`;

export function NewAnalysisScreen({ navigation }: Props) {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  const [statusMessage, setStatusMessage] = useState("Choose an image or video.");

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!session?.user.id || !session.access_token) {
        throw new Error("No authenticated session available.");
      }

      const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
      if (!permission.granted) {
        throw new Error("Photo library permission is required to select media.");
      }

      setStatusMessage("Opening media library...");
      const picker = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ImagePicker.MediaTypeOptions.All,
        quality: 1,
      });

      if (picker.canceled || !picker.assets?.length) {
        throw new Error("Selection was cancelled.");
      }

      const asset = picker.assets[0];
      if (!asset.uri || !asset.type) {
        throw new Error("Selected asset did not provide a usable URI.");
      }
      if (asset.type !== "image" && asset.type !== "video") {
        throw new Error(`Unsupported media type '${asset.type}'. Please choose an image or video.`);
      }

      const fileName = safeFileName(asset.fileName ?? `${asset.type}-${Date.now()}`);
      const contentType =
        asset.mimeType ?? (asset.type === "video" ? "video/mp4" : "image/jpeg");
      const arrayBuffer = await (await fetch(asset.uri)).arrayBuffer();
      const storagePath = `${session.user.id}/${Date.now()}-${fileName}`;

      setStatusMessage("Uploading file to Supabase Storage...");
      const uploadResult = await supabase.storage
        .from("media-uploads")
        .upload(storagePath, arrayBuffer, { contentType, upsert: false });

      if (uploadResult.error) {
        throw uploadResult.error;
      }

      setStatusMessage("Creating analysis session...");
      const createdSession = await api.createSession(session.access_token, {
        originalFilename: fileName,
        storageBucket: "media-uploads",
        storagePath,
        mediaKind: asset.type,
        mimeType: contentType,
        sizeBytes: asset.fileSize ?? arrayBuffer.byteLength,
      });

      setStatusMessage("Starting backend analysis...");
      await api.startSession(session.access_token, createdSession.id);

      return createdSession.id;
    },
    onSuccess: async (sessionId) => {
      await queryClient.invalidateQueries({ queryKey: ["sessions"] });
      navigation.replace("AnalysisDetail", { sessionId });
    },
    onError: (error) => {
      observe.captureError(error);
      Alert.alert(
        "Upload failed",
        error instanceof Error ? error.message : "The upload flow did not complete."
      );
      setStatusMessage("Choose an image or video.");
    },
  });

  return (
    <Screen>
      <Card>
        <SectionTitle>Upload Flow</SectionTitle>
        <MutedText>
          The app uploads your media to Supabase Storage, creates a session, and asks the API to start
          the forensic pipeline.
        </MutedText>
        <View style={styles.steps}>
          <Text style={styles.step}>1. Pick an image or video from the iPhone library.</Text>
          <Text style={styles.step}>2. Upload to the private `media-uploads` bucket.</Text>
          <Text style={styles.step}>3. Create and start an analysis session.</Text>
          <Text style={styles.step}>4. Navigate to the detail screen for live progress.</Text>
        </View>
        <Pressable
          disabled={uploadMutation.isPending}
          style={styles.primaryButton}
          onPress={() => uploadMutation.mutate()}
        >
          <Text style={styles.primaryButtonText}>
            {uploadMutation.isPending ? "Working..." : "Choose Media"}
          </Text>
        </Pressable>
      </Card>

      <Card>
        <SectionTitle>Current Stage</SectionTitle>
        <Text style={styles.statusText}>{statusMessage}</Text>
      </Card>
    </Screen>
  );
}

const styles = StyleSheet.create({
  steps: {
    gap: 8,
  },
  step: {
    color: "#35332f",
    fontSize: 14,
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
  },
  statusText: {
    fontSize: 15,
    color: "#20201d",
  },
});
