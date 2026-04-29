import React, { useState } from "react";
import { Alert, Platform, Pressable, StyleSheet, Text, View } from "react-native";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { NativeStackScreenProps } from "@react-navigation/native-stack";
import * as ImagePicker from "expo-image-picker";

import { Card, MutedText, Screen, SectionTitle } from "@forensic-trust/ui";

import type { RootStackParamList } from "../navigation/AppNavigator";
import { useAuth } from "../lib/auth";
import { api } from "../lib/api";
import { validateSupportedMediaFile } from "../lib/mediaFileTypes";
import { observe } from "../lib/observability";

type Props = NativeStackScreenProps<RootStackParamList, "NewAnalysis">;

const safeFileName = (value: string) =>
  value.replace(/[^a-zA-Z0-9._-]/g, "_") || `upload-${Date.now()}`;

const resolveWebFile = (asset: ImagePicker.ImagePickerAsset): File | null => {
  const maybeFile = (asset as ImagePicker.ImagePickerAsset & { file?: File }).file;
  return maybeFile instanceof File ? maybeFile : null;
};

export function NewAnalysisScreen({ navigation }: Props) {
  const { session } = useAuth();
  const queryClient = useQueryClient();
  const [statusMessage, setStatusMessage] = useState("Choose an image or video.");

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!session?.user.id) {
        throw new Error("No authenticated session available.");
      }

      if (Platform.OS !== "web") {
        const permission = await ImagePicker.requestMediaLibraryPermissionsAsync();
        if (!permission.granted) {
          throw new Error("Photo library permission is required to select media.");
        }
      }

      setStatusMessage(Platform.OS === "web" ? "Opening file picker..." : "Opening media library...");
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
      validateSupportedMediaFile({
        fileName,
        mimeType: contentType,
        mediaKind: asset.type,
      });
      const webFile = Platform.OS === "web" ? resolveWebFile(asset) : null;
      const uploadFile =
        webFile ??
        ({
          uri: asset.uri,
          name: fileName,
          type: contentType,
        } as const);

      setStatusMessage("Uploading file to the backend for validation and analysis...");
      const created = await api.uploadAndStartLocalSession(session, {
        fileName,
        file: uploadFile,
        mediaKind: asset.type,
        mimeType: contentType,
      });
      if (!created.accepted) {
        throw new Error("The backend did not accept the analysis job.");
      }
      return created.session.id;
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
          The app sends your media to the backend, which validates the file, hashes it, stores the
          original analysis asset, and reuses cached analysis when possible.
        </MutedText>
        <View style={styles.steps}>
          <Text style={styles.step}>
            {Platform.OS === "web"
              ? "1. Pick an image or video from your computer."
              : "1. Pick an image or video from your device library."}
          </Text>
          <Text style={styles.step}>
            2. Let the backend validate the media type, hash the original, and place it in storage.
          </Text>
          <Text style={styles.step}>
            3. Reuse an existing report or start the forensic pipeline server-side.
          </Text>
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
