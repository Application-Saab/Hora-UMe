import { Image } from 'expo-image';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Platform, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { Person } from '../../components/Person';
import { reactionNames, Reactions } from '../../components/Reactions';
import { Sheet } from '../../components/Sheet';
import { Button, Card, Empty, ErrorBanner, Muted } from '../../components/ui';
import { GuestPicker, WhoAreYou } from '../../components/WhoAreYou';
import { api, Guest, imageUrl, TagDetail, TaggedPhoto } from '../../lib/api';
import { useMe } from '../../lib/me';
import { colors, radius, space } from '../../lib/theme';

function confirm(title: string, message: string, onOk: () => void) {
  if (Platform.OS === 'web') {
    // eslint-disable-next-line no-alert
    if (window.confirm(`${title}\n\n${message}`)) onOk();
    return;
  }
  Alert.alert(title, message, [
    { text: 'Cancel', style: 'cancel' },
    { text: 'OK', style: 'destructive', onPress: onOk },
  ]);
}

function ago(iso: string) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString();
}

export default function TagScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [tag, setTag] = useState<TagDetail | null>(null);
  const [eventId, setEventId] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);
  const [reassigning, setReassigning] = useState<'give' | 'name' | null>(null);
  const pending = useRef<((me: string) => void) | null>(null);
  const { me, guests, choose } = useMe(eventId);
  const { width } = useWindowDimensions();

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const t = await api.tag(id, me);
      setTag(t);
      setEventId(t.event_id);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id, me]);

  useEffect(() => {
    load();
  }, [load]);

  /** Run an action that needs a name; ask who they are first if we don't know. */
  const asMe = (fn: (me: string) => void) => {
    if (me) return fn(me);
    pending.current = fn;
    setAsking(true);
  };
  const run = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await load();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  if (!tag) return error ? <ErrorBanner message={error} onRetry={load} /> : null;

  const holder = tag.holder;
  const award = tag.kind === 'award';
  const cols = width > 900 ? 4 : width > 560 ? 3 : 2;
  const tile = (Math.min(width, 1000) - space(4) * 2 - space(2) * (cols - 1)) / cols;
  const people = tag.photos.filter((p) => p.box && !(p.photo_id === holder?.photo_id && JSON.stringify(p.box) === JSON.stringify(holder?.box)));

  const giveTo = (target: Guest | string | { photo: TaggedPhoto }) =>
    asMe((by) =>
      run(async () => {
        if (typeof target === 'object' && 'photo' in target) {
          await api.reassign(tag.id, { photo_id: target.photo.photo_id, box: target.photo.box, by_guest_id: by });
        } else {
          const g = typeof target === 'string' ? await api.addGuest(eventId!, target) : target;
          await api.reassign(tag.id, { guest_id: g.id, by_guest_id: by, mode: reassigning === 'name' ? 'name' : 'give' });
        }
        setReassigning(null);
      }),
    );

  return (
    <View style={{ flex: 1 }}>
      <Stack.Screen
        options={{
          title: `${tag.emoji} ${tag.name}`,
          headerRight: () => (
            <Text
              onPress={() => confirm('Delete tag?', `"${tag.name}" will be removed for everyone. The photos stay.`, () => run(async () => { await api.deleteTag(tag.id); router.back(); }))}
              style={{ color: colors.danger, paddingHorizontal: 12 }}
            >
              Delete
            </Text>
          ),
        }}
      />
      <ScrollView contentContainerStyle={s.wrap}>
        {error ? <ErrorBanner message={error} /> : null}
        {tag.description ? <Muted style={{ marginBottom: 4 }}>{tag.description}</Muted> : null}
        <Muted style={{ fontSize: 12, marginBottom: space(3) }}>
          {tag.status === 'now' ? '✨ UMe finds these photos. Anyone can add or remove one.' : 'Guests tag these photos: open a photo and tap "Add tag".'}
        </Muted>

        {award ? (
          <Card style={{ alignItems: 'center', marginBottom: space(4) }}>
            {holder && (holder.photo_id || holder.guest) ? (
              <>
                <Text style={s.crown}>{tag.emoji}</Text>
                <Pressable onPress={() => holder.photo_id && router.push(`/photo/${holder.photo_id}`)}>
                  <Person photoId={holder.photo_id} box={holder.box} guest={holder.guest} size={132} />
                </Pressable>
                <Text style={s.holder}>{holder.guest?.name ?? 'Who is this?'}</Text>
                <Muted style={{ fontSize: 12, marginBottom: space(3), textAlign: 'center' }}>
                  {holder.source === 'auto' ? 'Picked by UMe from the photos' : `Given by ${holder.set_by ?? 'a guest'}`}
                  {holder.set_at ? ` · ${ago(holder.set_at)}` : ''}
                </Muted>
                <Reactions reactions={tag.reactions} onToggle={(e) => asMe((m) => run(() => api.react(tag.id, m, e)))} />
                {tag.reactions.length ? <Muted style={{ fontSize: 12, marginTop: 6 }}>{reactionNames(tag.reactions)}</Muted> : null}
                <View style={s.row}>
                  {!holder.guest && holder.photo_id ? <Button small label="Name this person" onPress={() => setReassigning('name')} /> : null}
                  <Button small variant="secondary" label="Give to someone else" onPress={() => setReassigning('give')} />
                </View>
              </>
            ) : (
              <>
                <Text style={s.crown}>{tag.emoji}</Text>
                <Text style={s.holder}>Nobody yet</Text>
                <Muted style={{ textAlign: 'center', marginBottom: space(3) }}>UMe didn't find a clear winner in the photos. Pick someone.</Muted>
                <Button small label="Give it to someone" onPress={() => setReassigning('give')} />
              </>
            )}
          </Card>
        ) : null}

        {award && tag.activity.length ? (
          <View style={{ marginBottom: space(4) }}>
            <Text style={s.section}>History</Text>
            {tag.activity.slice(0, 5).map((a) => (
              <Text key={a.id} style={s.activity}>
                {a.text} <Text style={{ color: colors.muted }}>· {ago(a.created_at)}</Text>
              </Text>
            ))}
          </View>
        ) : null}

        <Text style={s.section}>
          {tag.photos.length} photo{tag.photos.length === 1 ? '' : 's'}
        </Text>
        {tag.photos.length === 0 ? (
          <Empty title="No photos yet" body="Open any photo and tap “Add tag” to put it here." />
        ) : (
          <View style={s.grid}>
            {tag.photos.map((p) => (
              <View key={p.photo_tag_id} style={{ width: tile }}>
                <Pressable onPress={() => router.push(`/photo/${p.photo_id}`)} accessibilityLabel="Open photo">
                  <Image source={{ uri: imageUrl(`/photos/${p.photo_id}/thumb`) }} style={{ width: tile, height: tile, borderRadius: radius.sm }} contentFit="cover" transition={120} />
                  {p.photo_id === holder?.photo_id ? <Text style={[s.badge, { backgroundColor: colors.primary }]}>{tag.emoji} Winner</Text> : p.is_best ? <Text style={s.badge}>★ Best</Text> : null}
                </Pressable>
                <View style={s.photoFoot}>
                  <Reactions compact reactions={p.reactions} onToggle={(e) => asMe((m) => run(() => api.react(tag.id, m, e, p.photo_id)))} />
                  <Text onPress={() => asMe((m) => run(() => api.untagPhoto(tag.id, p.photo_id, m)))} style={s.remove} accessibilityRole="button" accessibilityLabel="Remove from this tag">
                    Remove
                  </Text>
                </View>
                {p.added_by ? <Muted style={{ fontSize: 11 }}>Added by {p.added_by}</Muted> : null}
              </View>
            ))}
          </View>
        )}
      </ScrollView>

      <Sheet visible={reassigning !== null} title={reassigning === 'name' ? 'Who is this?' : `Give “${tag.name}” to…`} onClose={() => setReassigning(null)}>
        {reassigning === 'name' && holder?.photo_id && holder.box ? (
          <View style={{ alignItems: 'center', marginBottom: space(3) }}>
            <Person photoId={holder.photo_id} box={holder.box} size={96} />
          </View>
        ) : null}
        <GuestPicker guests={guests} exclude={holder?.guest?.id} onPick={(g) => giveTo(g)} />
        {reassigning === 'give' && people.length ? (
          <>
            <Text style={[s.section, { marginTop: space(4) }]}>Or someone in these photos</Text>
            <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space(3) }}>
              {people.map((p) => (
                <Pressable key={p.photo_tag_id} onPress={() => giveTo({ photo: p })} accessibilityRole="button" accessibilityLabel="Give to this person">
                  <Person photoId={p.photo_id} box={p.box} size={64} />
                </Pressable>
              ))}
            </View>
          </>
        ) : null}
      </Sheet>
      <WhoAreYou
        visible={asking}
        guests={guests}
        onClose={() => setAsking(false)}
        onChoose={async (g) => {
          const id = await choose(g);
          const fn = pending.current;
          pending.current = null;
          if (id && fn) fn(id);
        }}
      />
    </View>
  );
}

const s = StyleSheet.create({
  wrap: { padding: space(4), paddingBottom: space(12), maxWidth: 1000, width: '100%', alignSelf: 'center' },
  crown: { fontSize: 30, marginBottom: space(2) },
  holder: { color: colors.text, fontSize: 22, fontWeight: '800', marginTop: space(3) },
  row: { flexDirection: 'row', gap: space(2), marginTop: space(4), flexWrap: 'wrap', justifyContent: 'center' },
  section: { color: colors.muted, fontSize: 12, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6, marginBottom: space(2) },
  activity: { color: colors.text, fontSize: 13, marginBottom: 4 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', gap: space(2) },
  badge: { position: 'absolute', top: 6, left: 6, color: '#fff', fontSize: 11, fontWeight: '700', paddingHorizontal: 6, paddingVertical: 2, borderRadius: 6, overflow: 'hidden', backgroundColor: '#0009' },
  photoFoot: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginTop: 6, marginBottom: 2, gap: 4 },
  remove: { color: colors.muted, fontSize: 11, padding: 4 },
});
