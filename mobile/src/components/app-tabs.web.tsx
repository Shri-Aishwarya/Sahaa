import { Tabs, TabList, TabTrigger, TabSlot, TabTriggerSlotProps, TabListProps } from 'expo-router/ui';
import { Pressable, StyleSheet, View } from 'react-native';

import { AppText, usePalette } from '@/components/ui';
import { MaxContentWidth } from '@/constants/theme';
import { useAppState } from '@/lib/app-state';

export default function AppTabs() {
  const { pendingCount } = useAppState();
  return (
    <Tabs>
      {/* The slot fills the space above the tab bar. Its default style does not
          shrink, so with a fixed height it pushed the tab bar off-screen. */}
      <TabSlot style={styles.slot} />
      <TabList asChild>
        <CustomTabList>
          <TabTrigger name="index" href="/" asChild>
            <TabButton>பேசு · Talk</TabButton>
          </TabTrigger>
          <TabTrigger name="memories" href="/memories" asChild>
            <TabButton>{`நினைவுகள் · Memories${pendingCount > 0 ? ` (${pendingCount})` : ''}`}</TabButton>
          </TabTrigger>
          <TabTrigger name="history" href="/history" asChild>
            <TabButton>உரையாடல்கள் · History</TabButton>
          </TabTrigger>
          <TabTrigger name="settings" href="/settings" asChild>
            <TabButton>அமைப்புகள் · Settings</TabButton>
          </TabTrigger>
        </CustomTabList>
      </TabList>
    </Tabs>
  );
}

export function TabButton({ children, isFocused, ref: _ref, ...props }: TabTriggerSlotProps) {
  const p = usePalette();
  return (
    <Pressable
      {...props}
      accessibilityRole="tab"
      accessibilityState={{ selected: !!isFocused }}
      style={({ pressed }) => [
        styles.tabButton,
        {
          backgroundColor: isFocused ? p.accent : 'transparent',
          borderColor: isFocused ? p.accent : p.border,
          opacity: pressed ? 0.75 : 1,
        },
      ]}>
      <AppText variant="label" color={isFocused ? p.accentText : p.text}>
        {children}
      </AppText>
    </Pressable>
  );
}

export function CustomTabList(props: TabListProps) {
  const p = usePalette();
  return (
    <View {...props} style={[styles.tabList, { backgroundColor: p.background, borderColor: p.border }]}>
      <AppText variant="label" style={styles.brand}>
        சகா · Sahaa
      </AppText>
      <View style={styles.buttons}>{props.children}</View>
    </View>
  );
}

const styles = StyleSheet.create({
  slot: { flexGrow: 1, flexShrink: 1, minHeight: 0 },
  tabList: {
    borderTopWidth: 1,
    padding: 10,
    flexDirection: 'row',
    flexWrap: 'wrap',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 10,
    width: '100%',
  },
  brand: { marginRight: 8 },
  buttons: { flexDirection: 'row', flexWrap: 'wrap', gap: 8, maxWidth: MaxContentWidth },
  tabButton: { minHeight: 48, paddingHorizontal: 16, borderRadius: 24, borderWidth: 2, justifyContent: 'center' },
});
