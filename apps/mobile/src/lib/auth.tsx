import React, { createContext, useContext, useEffect, useState } from "react";
import type { PropsWithChildren } from "react";
import type { Session } from "@supabase/supabase-js";

import { env } from "./env";
import { supabase } from "./supabase";

export type AppSession = {
  accessToken: string;
  user: {
    id: string;
    email: string | null;
  };
  isLocalDev: boolean;
};

type AuthContextValue = {
  session: AppSession | null;
  loading: boolean;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const buildLocalSession = (emailOverride?: string): AppSession => ({
  accessToken: "local-dev-token",
  user: {
    id: env.localDevUserId,
    email: emailOverride?.trim() || `${env.localDevUserId}@local.dev`,
  },
  isLocalDev: true,
});

const mapSupabaseSession = (session: Session | null): AppSession | null =>
  session
    ? {
        accessToken: session.access_token,
        user: {
          id: session.user.id,
          email: session.user.email ?? null,
        },
        isLocalDev: false,
      }
    : null;

export function AuthProvider({ children }: PropsWithChildren) {
  const [session, setSession] = useState<AppSession | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (env.localDevMode || !supabase) {
      setSession(buildLocalSession());
      setLoading(false);
      return;
    }

    supabase.auth.getSession().then(({ data }) => {
      setSession(mapSupabaseSession(data.session));
      setLoading(false);
    });

    const { data } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      setSession(mapSupabaseSession(nextSession));
      setLoading(false);
    });

    return () => data.subscription.unsubscribe();
  }, []);

  const value: AuthContextValue = {
    session,
    loading,
    async signIn(email: string, password: string) {
      if (env.localDevMode || !supabase) {
        setSession(buildLocalSession(email));
        return;
      }

      const { error } = await supabase.auth.signInWithPassword({ email, password });
      if (error) {
        throw error;
      }
    },
    async signOut() {
      if (env.localDevMode || !supabase) {
        setSession(null);
        return;
      }

      const { error } = await supabase.auth.signOut();
      if (error) {
        throw error;
      }
    },
  };

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider");
  }

  return context;
}
