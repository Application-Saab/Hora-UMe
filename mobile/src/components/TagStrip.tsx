import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, TextInput, View } from 'react-native';

import { api, CatalogueEntry, CatalogueGroup, imageUrl, Tag, TagKind, TagStatus } from '../lib/api';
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

export const STATUS_LABEL: Record<TagStatus, string> = {
  now: 'UMe finds these',
  scene: 'Guests tag these for now',
  phase2: 'Guests tag these for now',
  guests: 'Tagged by guests',
  custom: 'Tagged by guests',
};

/** The tag catalogue as grouped chips with a search box. ✨ marks tags UMe fills by itself. */
export function CataloguePicker({ groups, onPick, busyKey }: { groups: CatalogueGroup[]; onPick: (e: CatalogueEntry) => void; busyKey?: string | null }) {
  const [find, setFind] = useState('');
  const f = find.trim().toLowerCase();
  const shown = groups
    .map((g) => ({ ...g, tags: g.tags.filter((t) => !t.tag_id && (!f || t.name.toLowerCase().includes(f) || t.description.toLowerCase().includes(f))) }))
    .filter((g) => g.tags.length);
  return (
    <View>
      <TextInput value={find} onChangeText={setFind} placeholder="Find a tag: haldi, laughs, best dressed…" placeholderTextColor={colors.muted} style={[s.input, { marginBottom: space(2) }]} />
      <Muted style={{ fontSize: 12, marginBottom: space(2) }}>✨ UMe finds these photos itself. Guests tag the others by hand.</Muted>
      {shown.map((g) => (
        <View key={g.name} style={{ marginBottom: space(2) }}>
          <Text style={s.group}>{g.name}</Text>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
            {g.tags.map((t) => (
              <Chip
                key={t.key}
                label={`${busyKey === t.key ? '…' : t.emoji} ${t.name}${t.auto ? ' ✨' : ''}`}
                style={{ marginBottom: 8 }}
                onPress={() => onPick(t)}
              />
            ))}
          </View>
        </View>
      ))}
      {!shown.length ? <Muted style={{ fontSize: 13 }}>{f ? 'No tag with that name. Make your own instead.' : 'This event has every tag already.'}</Muted> : null}
    </View>
  );
}

/** Create a tag: pick one of UMe's tags, or name your own (a set of photos, or a title for one person). */
export function NewTagSheet({
  visible,
  eventId,
  onClose,
  onCreate,
  onPick,
}: {
  visible: boolean;
  eventId: string;
  onClose: () => void;
  onCreate: (name: string, kind: TagKind, emoji: string | undefined) => Promise<void>;
  onPick: (entry: CatalogueEntry) => Promise<void>;
}) {
  const [mode, setMode] = useState<'list' | 'own'>('list');
  const [groups, setGroups] = useState<CatalogueGroup[]>([]);
  const [name, setName] = useState('');
  const [kind, setKind] = useState<TagKind>('moment');
  const [emoji, setEmoji] = useState<string | undefined>();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (visible) api.catalogue(eventId).then(setGroups).catch(() => setGroups([]));
  }, [visible, eventId]);
  const run = async (key: string, fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(key);
    setError(null);
    try {
      await fn();
      setName('');
      setEmoji(undefined);
      onClose();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  };
  return (
    <Sheet visible={visible} title="New tag" onClose={onClose}>
      <View style={{ flexDirection: 'row', marginBottom: space(3) }}>
        <Chip label="UMe's tags" active={mode === 'list'} onPress={() => setMode('list')} />
        <Chip label="Make your own" active={mode === 'own'} onPress={() => setMode('own')} />
      </View>
      {error ? <Text style={{ color: colors.danger, marginBottom: space(2) }}>{error}</Text> : null}
      {mode === 'list' ? (
        <CataloguePicker groups={groups} busyKey={busy} onPick={(e) => run(e.key, () => onPick(e))} />
      ) : (
        <>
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
            If the name matches something UMe understands, like laughs, dancing, cake or toasts, UMe fills it. For anything else, guests add photos from the photo screen.
          </Muted>
          <Button label="Create tag" onPress={() => run('own', () => onCreate(name.trim(), kind, emoji))} disabled={!name.trim()} loading={busy === 'own'} />
        </>
      )}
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
  group: { color: colors.muted, fontSize: 12, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6, marginBottom: 6 },
  emoji: { width: 40, height: 40, borderRadius: 10, alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: colors.border },
});
