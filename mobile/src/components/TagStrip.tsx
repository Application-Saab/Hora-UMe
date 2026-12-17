import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { imageUrl, Tag, TagKind } from '../lib/api';
import { colors, radius, space } from '../lib/theme';
import { Person } from './Person';
import { Sheet } from './Sheet';
import { Button, Chip, Muted } from './ui';

/** The event's tags as cards: cover photo (or the award holder), name and photo count. */
export function TagStrip({ tags, onNew }: { tags: Tag[]; onNew: () => void }) {
  const live = tags.filter((t) => t.photo_count > 0 || !t.auto);
  const empty = tags.filter((t) => t.photo_count === 0 && t.auto);
  return (
    <View style={{ marginBottom: space(3) }}>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space(2.5) }}>
        {live.map((t) => (
          <Pressable key={t.id} onPress={() => router.push(`/tag/${t.id}`)} style={s.card} accessibilityRole="button" accessibilityLabel={`${t.name}, ${t.photo_count} photos`}>
            {t.kind === 'award' && t.holder && (t.holder.photo_id || t.holder.guest) ? (
              <View style={[s.cover, s.award]}>
                <Person photoId={t.holder.photo_id} box={t.holder.box} guest={t.holder.guest} size={72} />
                <Text style={s.holderName} numberOfLines={1}>
                  {t.holder.guest?.name ?? 'Who is this?'}
                </Text>
              </View>
            ) : t.cover_photo_id ? (
              <Image source={{ uri: imageUrl(`/photos/${t.cover_photo_id}/thumb`) }} style={s.cover} contentFit="cover" transition={120} />
            ) : (
              <View style={[s.cover, s.award]}>
                <Text style={{ fontSize: 34 }}>{t.emoji}</Text>
              </View>
            )}
            <Text style={s.name} numberOfLines={1}>
              {t.emoji} {t.name}
            </Text>
            <Muted style={{ fontSize: 12 }}>
              {t.photo_count} photo{t.photo_count === 1 ? '' : 's'}
              {t.reactions.length ? `  ·  ${t.reactions.map((r) => r.emoji).join('')}` : ''}
            </Muted>
          </Pressable>
        ))}
        <Pressable onPress={onNew} style={[s.card, s.newCard]} accessibilityRole="button">
          <Text style={{ color: colors.text, fontSize: 28 }}>＋</Text>
          <Text style={[s.name, { textAlign: 'center' }]}>New tag</Text>
        </Pressable>
      </ScrollView>
      {empty.length ? (
        <Muted style={{ fontSize: 12, marginTop: space(2) }}>
          No photos yet for {empty.map((t) => `${t.emoji} ${t.name}`).join(', ')}.
        </Muted>
      ) : null}
    </View>
  );
}

const EMOJIS = ['🏷️', '🏆', '👑', '💃', '🎂', '🎁', '🥳', '😂', '👗', '🍰', '🎶', '🧒', '👵', '💍', '📸', '🌸'];

/** Create a tag: a set of photos (moment) or a title for one person (award). */
export function NewTagSheet({ visible, onClose, onCreate }: { visible: boolean; onClose: () => void; onCreate: (name: string, kind: TagKind, emoji: string | undefined) => Promise<void> }) {
  const [name, setName] = useState('');
  const [kind, setKind] = useState<TagKind>('moment');
  const [emoji, setEmoji] = useState<string | undefined>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      await onCreate(name.trim(), kind, emoji);
      setName('');
      setEmoji(undefined);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <Sheet visible={visible} title="New tag" onClose={onClose}>
      <View style={{ flexDirection: 'row', marginBottom: space(3) }}>
        <Chip label="Photos of a moment" active={kind === 'moment'} onPress={() => setKind('moment')} />
        <Chip label="Award for a person" active={kind === 'award'} onPress={() => setKind('award')} />
      </View>
      <TextInput
        value={name}
        onChangeText={setName}
        placeholder={kind === 'award' ? 'For example: Best dressed' : 'For example: Cake cutting'}
        placeholderTextColor={colors.muted}
        style={s.input}
        maxLength={60}
      />
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginVertical: space(3) }}>
        {EMOJIS.map((e) => (
          <Pressable key={e} onPress={() => setEmoji(e === emoji ? undefined : e)} style={[s.emoji, e === emoji && { borderColor: colors.primary, backgroundColor: colors.primarySoft }]}>
            <Text style={{ fontSize: 20 }}>{e}</Text>
          </Pressable>
        ))}
      </View>
      <Muted style={{ fontSize: 12, marginBottom: space(3) }}>
        UMe fills tags it understands, like cake, dancing, smiles, group photos, toasts and food. For anything else, guests add photos from the photo screen.
      </Muted>
      {error ? <Text style={{ color: colors.danger, marginBottom: space(2) }}>{error}</Text> : null}
      <Button label="Create tag" onPress={create} disabled={!name.trim()} loading={busy} />
    </Sheet>
  );
}

const s = StyleSheet.create({
  card: { width: 132 },
  cover: { width: 132, height: 132, borderRadius: radius.md, backgroundColor: colors.card, marginBottom: 6, overflow: 'hidden' },
  award: { alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: colors.border, backgroundColor: colors.primarySoft },
  holderName: { color: colors.text, fontWeight: '700', fontSize: 12, marginTop: 6, maxWidth: 120 },
  name: { color: colors.text, fontWeight: '700', fontSize: 13 },
  newCard: { height: 132, borderRadius: radius.md, borderWidth: 1, borderStyle: 'dashed', borderColor: colors.border, alignItems: 'center', justifyContent: 'center' },
  input: { backgroundColor: colors.bg, color: colors.text, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, paddingHorizontal: space(3), paddingVertical: space(3), fontSize: 15 },
  emoji: { width: 40, height: 40, borderRadius: 10, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: colors.border },
});
