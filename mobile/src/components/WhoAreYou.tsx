import { useState } from 'react';
import { StyleSheet, Text, TextInput, View } from 'react-native';

import { Guest } from '../lib/api';
import { colors, radius, space } from '../lib/theme';
import { Person } from './Person';
import { Sheet } from './Sheet';
import { Button, Chip, Muted } from './ui';

/** Ask once per event who is using the phone, so reactions and changes carry a name. */
export function WhoAreYou({ visible, guests, onClose, onChoose }: { visible: boolean; guests: Guest[]; onClose: () => void; onChoose: (g: Guest | string) => Promise<unknown> }) {
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const pick = async (g: Guest | string) => {
    setBusy(true);
    try {
      await onChoose(g);
      setName('');
      onClose();
    } finally {
      setBusy(false);
    }
  };
  return (
    <Sheet visible={visible} title="Who are you?" onClose={onClose}>
      <Muted style={{ marginBottom: space(3) }}>Your name shows next to your reactions and when you give a tag to someone.</Muted>
      {guests.length ? (
        <View style={s.wrap}>
          {guests.map((g) => (
            <Chip key={g.id} label={g.name} onPress={() => pick(g)} style={{ marginBottom: 8 }} />
          ))}
        </View>
      ) : null}
      <Text style={s.label}>{guests.length ? 'Not in the list?' : 'Your name'}</Text>
      <View style={{ flexDirection: 'row', gap: space(2) }}>
        <TextInput value={name} onChangeText={setName} placeholder="Your name" placeholderTextColor={colors.muted} style={s.input} onSubmitEditing={() => name.trim() && pick(name.trim())} autoFocus={!guests.length} />
        <Button label="Join" onPress={() => pick(name.trim())} disabled={!name.trim()} loading={busy} />
      </View>
    </Sheet>
  );
}

/** Pick a guest (or type a new name). Used to give an award to someone. */
export function GuestPicker({ guests, onPick, exclude }: { guests: Guest[]; onPick: (g: Guest | string) => void; exclude?: string | null }) {
  const [name, setName] = useState('');
  return (
    <View>
      <View style={s.wrap}>
        {guests
          .filter((g) => g.id !== exclude)
          .map((g) => (
            <View key={g.id} style={s.guest}>
              <Person guest={g} size={44} />
              <Text onPress={() => onPick(g)} style={s.guestName} accessibilityRole="button">
                {g.name}
              </Text>
            </View>
          ))}
      </View>
      <View style={{ flexDirection: 'row', gap: space(2), marginTop: space(2) }}>
        <TextInput value={name} onChangeText={setName} placeholder="Someone else: type a name" placeholderTextColor={colors.muted} style={s.input} />
        <Button label="Give" onPress={() => name.trim() && onPick(name.trim())} disabled={!name.trim()} />
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  wrap: { flexDirection: 'row', flexWrap: 'wrap', marginBottom: space(2), gap: space(2) },
  label: { color: colors.muted, fontSize: 12, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6, marginTop: space(2), marginBottom: space(2) },
  input: { flex: 1, backgroundColor: colors.bg, color: colors.text, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, paddingHorizontal: space(3), paddingVertical: space(3), fontSize: 15 },
  guest: { alignItems: 'center', width: 72 },
  guestName: { color: colors.text, fontSize: 12, marginTop: 4, textAlign: 'center' },
});
