import { DarkTheme, DefaultTheme, ThemeProvider } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { ActivityIndicator, StyleSheet, useColorScheme, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AnimatedSplashOverlay } from '@/components/animated-icon';
import AppTabs from '@/components/app-tabs';
import { Onboarding } from '@/components/onboarding';
import { AppText, Button, Notice, usePalette } from '@/components/ui';
import { API_BASE_URL } from '@/lib/api';
import { AppStateProvider, useAppState } from '@/lib/app-state';

SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const colorScheme = useColorScheme();
  return (
    <ThemeProvider value={colorScheme === 'dark' ? DarkTheme : DefaultTheme}>
      <AppStateProvider>
        <AnimatedSplashOverlay />
        <Gate />
      </AppStateProvider>
    </ThemeProvider>
  );
}

/** Keeps the tab navigator mounted and covers it until the profile is ready. */
function Gate() {
  const { state, error, reload } = useAppState();
  const p = usePalette();

  return (
    <View style={styles.fill}>
      <AppTabs />
      {state === 'ready' ? null : (
        <View style={[StyleSheet.absoluteFill, { backgroundColor: p.background }]}>
          {state === 'needs_onboarding' ? (
            <Onboarding />
          ) : state === 'error' ? (
            <SafeAreaView style={styles.center}>
              <AppText variant="heading" accessibilityRole="header">
                இணைக்க முடியவில்லை · Can&apos;t connect
              </AppText>
              <Notice tone="error">{error?.message ?? 'Unknown error'}</Notice>
              <AppText variant="small" color={p.textSecondary}>
                Check that the Sahaa backend is running at {API_BASE_URL}.
              </AppText>
              <Button label="மீண்டும் முயற்சி · Try again" onPress={reload} />
            </SafeAreaView>
          ) : (
            <View style={styles.center} accessibilityLabel="Loading">
              <ActivityIndicator size="large" color={p.accent} />
            </View>
          )}
        </View>
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  center: { flex: 1, padding: 24, gap: 16, justifyContent: 'center', maxWidth: 700, width: '100%', alignSelf: 'center' },
});
