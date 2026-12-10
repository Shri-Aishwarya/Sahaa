/**
 * Accessible building blocks: large readable text that follows the user's
 * font scale, 48dp+ touch targets, and colours with strong contrast.
 */
import type { ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  View,
  type StyleProp,
  type TextStyle,
  type ViewStyle,
} from 'react-native';

import { useAppState } from '@/lib/app-state';
import { useTheme } from '@/hooks/use-theme';

// Contrast against the light background (#FFFFFF) / dark (#000000), WCAG AA or better.
export const Palette = {
  light: { accent: '#8A3510', accentText: '#FFFFFF', danger: '#A1161B', ok: '#1E6B35', border: '#6F737A', notice: '#FFF4D6', noticeText: '#4A3600' },
  dark: { accent: '#F0A070', accentText: '#000000', danger: '#FF8A8A', ok: '#7FD69A', border: '#9EA2A8', notice: '#3A2E00', noticeText: '#FFE9A8' },
} as const;

export function usePalette() {
  const theme = useTheme();
  return { ...theme, ...(theme.background === '#000000' ? Palette.dark : Palette.light) };
}

type Variant = 'body' | 'title' | 'heading' | 'small' | 'label';

const sizes: Record<Variant, { fontSize: number; lineHeight: number; fontWeight: TextStyle['fontWeight'] }> = {
  title: { fontSize: 28, lineHeight: 38, fontWeight: '700' },
  heading: { fontSize: 22, lineHeight: 32, fontWeight: '700' },
  body: { fontSize: 18, lineHeight: 28, fontWeight: '400' },
  label: { fontSize: 18, lineHeight: 26, fontWeight: '600' },
  small: { fontSize: 16, lineHeight: 24, fontWeight: '400' },
};

export function AppText({
  children,
  variant = 'body',
  color,
  style,
  ...rest
}: {
  children: ReactNode;
  variant?: Variant;
  color?: string;
  style?: StyleProp<TextStyle>;
  accessibilityRole?: 'header' | 'text' | 'alert';
  selectable?: boolean;
}) {
  const { fontScale } = useAppState();
  const theme = usePalette();
  const base = sizes[variant];
  return (
    <Text
      style={[
        {
          color: color ?? theme.text,
          fontSize: base.fontSize * fontScale,
          lineHeight: base.lineHeight * fontScale,
          fontWeight: base.fontWeight,
        },
        style,
      ]}
      {...rest}>
      {children}
    </Text>
  );
}

export function Button({
  label,
  onPress,
  variant = 'primary',
  disabled,
  busy,
  accessibilityHint,
  style,
}: {
  label: string;
  onPress: () => void;
  variant?: 'primary' | 'secondary' | 'danger';
  disabled?: boolean;
  busy?: boolean;
  accessibilityHint?: string;
  style?: StyleProp<ViewStyle>;
}) {
  const p = usePalette();
  const isDisabled = disabled || busy;
  const background = variant === 'primary' ? p.accent : 'transparent';
  const foreground = variant === 'primary' ? p.accentText : variant === 'danger' ? p.danger : p.text;
  const border = variant === 'danger' ? p.danger : variant === 'secondary' ? p.border : p.accent;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityHint={accessibilityHint}
      accessibilityState={{ disabled: !!isDisabled, busy: !!busy }}
      disabled={isDisabled}
      onPress={onPress}
      style={({ pressed }) => [
        styles.button,
        { backgroundColor: background, borderColor: border, opacity: isDisabled ? 0.5 : pressed ? 0.75 : 1 },
        style,
      ]}>
      {busy ? (
        <ActivityIndicator color={foreground} />
      ) : (
        <AppText variant="label" color={foreground} style={{ textAlign: 'center' }}>
          {label}
        </AppText>
      )}
    </Pressable>
  );
}

export function Choice({
  label,
  selected,
  onPress,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
}) {
  const p = usePalette();
  return (
    <Pressable
      accessibilityRole="radio"
      accessibilityState={{ checked: selected }}
      accessibilityLabel={label}
      onPress={onPress}
      style={[
        styles.choice,
        { borderColor: selected ? p.accent : p.border, backgroundColor: selected ? p.backgroundSelected : 'transparent' },
      ]}>
      <AppText variant="label">{selected ? '● ' : '○ '}{label}</AppText>
    </Pressable>
  );
}

export function Card({ children, style }: { children: ReactNode; style?: StyleProp<ViewStyle> }) {
  const p = usePalette();
  return (
    <View style={[styles.card, { backgroundColor: p.backgroundElement, borderColor: p.border }, style]}>{children}</View>
  );
}

/** `warning` looks like `error` but is not announced as an alert (e.g. repeated labels). */
export function Notice({ children, tone = 'info' }: { children: ReactNode; tone?: 'info' | 'error' | 'warning' }) {
  const p = usePalette();
  const strong = tone !== 'info';
  return (
    <View
      accessibilityRole={tone === 'error' ? 'alert' : undefined}
      style={[
        styles.notice,
        strong
          ? { borderColor: p.danger, backgroundColor: p.background }
          : { borderColor: p.noticeText, backgroundColor: p.notice },
      ]}>
      {typeof children === 'string' ? (
        <AppText variant="small" color={strong ? p.danger : p.noticeText}>
          {children}
        </AppText>
      ) : (
        children
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  button: {
    minHeight: 52,
    paddingHorizontal: 20,
    paddingVertical: 10,
    borderRadius: 12,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
  },
  choice: {
    minHeight: 52,
    paddingHorizontal: 16,
    paddingVertical: 10,
    borderRadius: 12,
    borderWidth: 2,
    justifyContent: 'center',
  },
  card: { borderRadius: 16, borderWidth: 1, padding: 16, gap: 8 },
  notice: { borderRadius: 12, borderWidth: 2, padding: 12, gap: 6 },
});
