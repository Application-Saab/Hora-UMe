import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { Button, Chip, ErrorBanner, Muted } from '../../components/ui';
import { api, EVENT_TYPES, Style } from '../../lib/api';
import { colors, radius, space } from '../../lib/theme';

export default function NewEvent() {
  const [name, setName] = useState('');
  const [type, setType] = useState('birthday');
  const [date, setDate] = useState(new Date().toISOString().slice(0, 10));
  const [styles, setStyles] = useState<Style[]>([]);
  const [style, setStyle] = useState('natural_premium');
  const [target, setTarget] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.styles().then(setStyles).catch((e) => setError(e.message));
  }, []);

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      const n = parseInt(target, 10);
      const ev = await api.createEvent({
        name: name.trim(),
        event_type: type,
        event_date: date || null,
        default_style: style,
        target_count: Number.isFinite(n) && n > 0 ? n : null,
      });
      router.replace(`/event/${ev.id}`);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  };

  return (
    <ScrollView contentContainerStyle={s.wrap} keyboardShouldPersistTaps="handled">
      {error ? <ErrorBanner message={error} /> : null}
      <Text style={s.label}>Event name</Text>
      <TextInput value={name} onChangeText={setName} placeholder="e.g. Sahaj's 5th birthday" placeholderTextColor={colors.muted} style={s.input} autoFocus />

      <Text style={s.label}>Occasion</Text>
      <View style={s.wrapRow}>
        {EVENT_TYPES.map((t) => (
          <Chip key={t.key} label={`${t.emoji} ${t.label}`} active={type === t.key} onPress={() => setType(t.key)} style={{ marginBottom: 8 }} />
        ))}
      </View>

      <Text style={s.label}>Date</Text>
      <TextInput value={date} onChangeText={setDate} placeholder="YYYY-MM-DD" placeholderTextColor={colors.muted} style={s.input} />

      <Text style={s.label}>Editing style</Text>
      {styles.map((st) => (
        <Pressable key={st.key} onPress={() => setStyle(st.key)} style={[s.styleRow, style === st.key && { borderColor: colors.primary, backgroundColor: colors.primarySoft }]}>
          <Text style={{ color: colors.text, fontWeight: '700' }}>
            {style === st.key ? '● ' : '○ '}
            {st.name}
          </Text>
          <Muted style={{ fontSize: 13 }}>{st.description}</Muted>
        </Pressable>
      ))}

      <Text style={s.label}>How many best photos?</Text>
      <TextInput value={target} onChangeText={setTarget} placeholder="Auto (about 1 in 6)" placeholderTextColor={colors.muted} keyboardType="number-pad" style={s.input} />

      <Button label="Create event" onPress={create} disabled={!name.trim()} loading={busy} style={{ marginTop: space(6) }} />
    </ScrollView>
  );
}

const s = StyleSheet.create({
  wrap: { padding: space(5), maxWidth: 640, width: '100%', alignSelf: 'center' },
  label: { color: colors.text, fontWeight: '700', marginTop: space(5), marginBottom: space(2) },
  input: { backgroundColor: colors.card, color: colors.text, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, padding: space(3.5), fontSize: 16 },
  wrapRow: { flexDirection: 'row', flexWrap: 'wrap' },
  styleRow: { borderWidth: 1, borderColor: colors.border, borderRadius: radius.md, padding: space(3), marginBottom: space(2), backgroundColor: colors.card },
});
