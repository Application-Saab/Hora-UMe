import { ActivityIndicator, Pressable, StyleSheet, Text, TextStyle, View, ViewStyle } from 'react-native';

import { colors, radius, space } from '../lib/theme';

type BtnProps = {
  label: string;
  onPress?: () => void;
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger';
  disabled?: boolean;
  loading?: boolean;
  icon?: string;
  style?: ViewStyle;
  small?: boolean;
};

export function Button({ label, onPress, variant = 'primary', disabled, loading, icon, style, small }: BtnProps) {
  const bg = { primary: colors.primary, secondary: colors.cardHi, ghost: 'transparent', danger: colors.danger }[variant];
  return (
    <Pressable
      accessibilityRole="button"
      onPress={onPress}
      disabled={disabled || loading}
      style={({ pressed }) => [
        s.btn,
        small && s.btnSmall,
        { backgroundColor: bg, opacity: disabled ? 0.45 : pressed ? 0.8 : 1 },
        variant === 'ghost' && { borderWidth: 1, borderColor: colors.border },
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator color={colors.text} size="small" />
      ) : (
        <Text style={[s.btnText, small && { fontSize: 13 }]}>
          {icon ? `${icon}  ` : ''}
          {label}
        </Text>
      )}
    </Pressable>
  );
}

export function Chip({ label, active, onPress, style }: { label: string; active?: boolean; onPress?: () => void; style?: ViewStyle }) {
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected: !!active }}
      style={[s.chip, active && { backgroundColor: colors.primary, borderColor: colors.primary }, style]}
    >
      <Text style={[s.chipText, active && { color: '#fff' }]}>{label}</Text>
    </Pressable>
  );
}

export function Card({ children, style }: { children: React.ReactNode; style?: ViewStyle }) {
  return <View style={[s.card, style]}>{children}</View>;
}

export function H1({ children, style }: { children: React.ReactNode; style?: TextStyle }) {
  return <Text style={[s.h1, style]}>{children}</Text>;
}

export function Muted({ children, style }: { children: React.ReactNode; style?: TextStyle }) {
  return <Text style={[s.muted, style]}>{children}</Text>;
}

export function ProgressBar({ value, color = colors.primary }: { value: number; color?: string }) {
  return (
    <View style={s.track}>
      <View style={[s.fill, { width: `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%`, backgroundColor: color }]} />
    </View>
  );
}

export function ScoreBar({ label, value }: { label: string; value: number | null | undefined }) {
  const v = typeof value === 'number' ? value : 0;
  const color = v >= 0.7 ? colors.success : v >= 0.45 ? colors.warning : colors.danger;
  return (
    <View style={{ marginBottom: space(2) }}>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', marginBottom: 4 }}>
        <Text style={{ color: colors.text, fontSize: 13 }}>{label}</Text>
        <Text style={{ color: colors.muted, fontSize: 13 }}>{typeof value === 'number' ? Math.round(v * 100) : '–'}</Text>
      </View>
      <ProgressBar value={v} color={color} />
    </View>
  );
}

export function Empty({ title, body, children }: { title: string; body?: string; children?: React.ReactNode }) {
  return (
    <View style={s.empty}>
      <Text style={s.emptyTitle}>{title}</Text>
      {body ? <Muted style={{ textAlign: 'center', marginTop: space(2) }}>{body}</Muted> : null}
      {children ? <View style={{ marginTop: space(5) }}>{children}</View> : null}
    </View>
  );
}

export function ErrorBanner({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <View style={s.error}>
      <Text style={{ color: colors.text, flex: 1 }}>{message}</Text>
      {onRetry ? <Button small variant="secondary" label="Retry" onPress={onRetry} /> : null}
    </View>
  );
}

const s = StyleSheet.create({
  btn: { borderRadius: radius.md, paddingVertical: space(3.5), paddingHorizontal: space(5), alignItems: 'center', justifyContent: 'center' },
  btnSmall: { paddingVertical: space(2), paddingHorizontal: space(3.5), borderRadius: radius.sm },
  btnText: { color: colors.text, fontWeight: '600', fontSize: 15 },
  chip: { borderWidth: 1, borderColor: colors.border, borderRadius: 999, paddingVertical: 7, paddingHorizontal: 14, marginRight: 8, backgroundColor: colors.card },
  chipText: { color: colors.muted, fontSize: 13, fontWeight: '600' },
  card: { backgroundColor: colors.card, borderRadius: radius.lg, padding: space(4), borderWidth: 1, borderColor: colors.border },
  h1: { color: colors.text, fontSize: 26, fontWeight: '800', letterSpacing: -0.5 },
  muted: { color: colors.muted, fontSize: 14, lineHeight: 20 },
  track: { height: 6, backgroundColor: colors.cardHi, borderRadius: 3, overflow: 'hidden' },
  fill: { height: 6, borderRadius: 3 },
  empty: { alignItems: 'center', justifyContent: 'center', padding: space(8), flex: 1 },
  emptyTitle: { color: colors.text, fontSize: 18, fontWeight: '700', textAlign: 'center' },
  error: { flexDirection: 'row', alignItems: 'center', gap: 12, backgroundColor: '#3A1724', borderRadius: radius.md, padding: space(3), margin: space(4) },
});
