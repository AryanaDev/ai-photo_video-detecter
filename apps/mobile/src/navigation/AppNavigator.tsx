import React from "react";
import { ActivityIndicator, Text, View } from "react-native";
import { NavigationContainer } from "@react-navigation/native";
import { createNativeStackNavigator } from "@react-navigation/native-stack";

import { useAuth } from "../lib/auth";
import { AnalysisDetailScreen } from "../screens/AnalysisDetailScreen";
import { HistoryScreen } from "../screens/HistoryScreen";
import { HomeScreen } from "../screens/HomeScreen";
import { NewAnalysisScreen } from "../screens/NewAnalysisScreen";
import { SignInScreen } from "../screens/SignInScreen";

export type RootStackParamList = {
  SignIn: undefined;
  Home: undefined;
  NewAnalysis: undefined;
  History: undefined;
  AnalysisDetail: { sessionId: string };
};

const Stack = createNativeStackNavigator<RootStackParamList>();

function LoadingScreen() {
  return (
    <View
      style={{
        flex: 1,
        alignItems: "center",
        justifyContent: "center",
        gap: 12,
        backgroundColor: "#f4f4f1",
      }}
    >
      <ActivityIndicator size="large" color="#20201d" />
      <Text>Loading session...</Text>
    </View>
  );
}

export function AppNavigator() {
  const { loading, session } = useAuth();

  if (loading) {
    return <LoadingScreen />;
  }

  return (
    <NavigationContainer>
      <Stack.Navigator>
        {session ? (
          <>
            <Stack.Screen name="Home" component={HomeScreen} options={{ title: "Forensic Trust" }} />
            <Stack.Screen
              name="NewAnalysis"
              component={NewAnalysisScreen}
              options={{ title: "New Analysis" }}
            />
            <Stack.Screen name="History" component={HistoryScreen} options={{ title: "History" }} />
            <Stack.Screen
              name="AnalysisDetail"
              component={AnalysisDetailScreen}
              options={{ title: "Analysis Detail" }}
            />
          </>
        ) : (
          <Stack.Screen
            name="SignIn"
            component={SignInScreen}
            options={{ title: "Sign In", headerShown: false }}
          />
        )}
      </Stack.Navigator>
    </NavigationContainer>
  );
}
