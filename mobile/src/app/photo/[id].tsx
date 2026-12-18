import Slider from '@react-native-community/slider';
import { router, Stack, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import { CompareView } from '../../components/CompareView';
import { Reactions } from '../../components/Reactions';
import { Sheet } from '../../components/Sheet';
import { Button, Card, Chip, ErrorBanner, Muted, ScoreBar } from '../../components/ui';
import { WhoAreYou } from '../../components/WhoAreYou';
import { CataloguePicker } from '../../components/TagStrip';
import { api, CatalogueGroup, imageUrl, ISSUE_LABELS, Photo, PhotoTag, ReviewStatus, Style, Tag } from '../../lib/api';
import { useMe } from '../../lib/me';
import { saveImageToLibrary } from '../../lib/files';
import { colors, space } from '../../lib/theme';

export default function PhotoScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [styles, setStyles] = useState<Style[]>([]);
  const [eventStyle, setEventStyle] = useState<{ style: string; intensity: number } | null>(null);
  const [intensity, setIntensity] = useState(0.8);
  const [error, setError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [tags, setTags] = useState<PhotoTag[]>([]);
  const [allTags, setAllTags] = useState<Tag[]>([]);
  const [catalogue, setCatalogue] = useState<CatalogueGroup[]>([]);
  const [adding, setAdding] = useState(false);
  const [asking, setAsking] = useState(false);
  const pending = useRef<((me: string) => void) | null>(null);
  const { me, guests, choose } = useMe(photo?.event_id);

  const loadTags = useCallback(async () => {
    if (!id) return;
    setTags(await api.photoTags(id, me).catch(() => []));
  }, [id, me]);
  useEffect(() => {
    loadTags();
  }, [loadTags]);
  const asMe = (fn: (me: string) => void) => {
    if (me) return fn(me);
    pending.current = fn;
    setAsking(true);
  };
  const tagAction = async (fn: () => Promise<unknown>) => {
    try {
      await fn();
      await loadTags();
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const p = await api.photo(id);
      setPhoto(p);
      const ev = await api.event(p.event_id);
      setEventStyle({ style: ev.default_style, intensity: ev.default_intensity });
      setIntensity(p.edit_intensity ?? ev.default_intensity);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [id]);

  useEffect(() => {
    load();
    api.styles().then(setStyles).catch(() => undefined);
  }, [load]);

  if (!photo || !eventStyle) return error ? <ErrorBanner message={error} onRetry={load} /> : null;

  const style = photo.edit_style ?? eventStyle.style;
  const committedIntensity = photo.edit_intensity ?? eventStyle.intensity;
  const editedUrl = imageUrl(`/photos/${photo.id}/edited`, { style, intensity: committedIntensity.toFixed(2) });
  const originalUrl = imageUrl(`/photos/${photo.id}/original`);
  const m = (photo.metrics ?? {}) as Record<string, number | null>;

  const update = async (fn: () => Promise<Photo>) => {
    try {
      const p = await fn();
      setPhoto((cur) => (cur ? { ...cur, ...p } : p));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  const setReview = (s: ReviewStatus) => update(() => api.review(photo.id, photo.review_status === s ? 'pending' : s));

  const save = async () => {
    setSaving(true);
    setMsg(null);
    try {
      const base = photo.filename.replace(/\.[^.]+$/, '');
      const url = imageUrl(`/photos/${photo.id}/edited`, { style, intensity: committedIntensity.toFixed(2), full: true });
      setMsg(await saveImageToLibrary(url, `${base}_UMe.jpg`));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <ScrollView contentContainerStyle={s.wrap}>
      <Stack.Screen options={{ title: photo.is_best && photo.rank ? `Best pick #${photo.rank}` : photo.filename }} />
      {error ? <ErrorBanner message={error} /> : null}

      <CompareView before={originalUrl} after={editedUrl} aspect={photo.width / Math.max(1, photo.height)} />
      <Muted style={{ textAlign: 'center', fontSize: 12, marginBottom: space(3) }}>Drag to compare. Press and hold the photo to see the original.</Muted>

      <View style={s.row}>
        <Button label={photo.review_status === 'approved' ? 'Approved ✓' : 'Approve'} onPress={() => setReview('approved')}
          variant={photo.review_status === 'approved' ? 'primary' : 'secondary'} style={{ flex: 1 }} />
        <Button label={photo.review_status === 'rejected' ? 'Rejected' : 'Reject'} onPress={() => setReview('rejected')}
          variant={photo.review_status === 'rejected' ? 'danger' : 'secondary'} style={{ flex: 1 }} />
      </View>

      <Text style={s.section}>Style</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false}>
        {styles.map((st) => (
          <Chip key={st.key} label={st.name} active={style === st.key} onPress={() => update(() => api.setEdit(photo.id, st.key))} />
        ))}
      </ScrollView>
      <Muted style={{ fontSize: 12, marginTop: 6 }}>{styles.find((x) => x.key === style)?.description}</Muted>

      <Text style={s.section}>Intensity · {Math.round(intensity * 100)}%</Text>
      <Slider
        value={intensity}
        onValueChange={setIntensity}
        onSlidingComplete={(v) => update(() => api.setEdit(photo.id, undefined, Math.round(v * 20) / 20))}
        minimumValue={0}
        maximumValue={1}
        step={0.05}
        minimumTrackTintColor={colors.primary}
        maximumTrackTintColor={colors.cardHi}
        thumbTintColor={colors.text}
      />

      <View style={[s.row, { marginTop: space(4) }]}>
        <Button small variant="ghost" label={saving ? 'Saving…' : 'Save edited photo'} onPress={save} disabled={saving} style={{ flex: 1 }} />
        <Button small variant="ghost" label={photo.favourite ? '♥ Favourite' : '♡ Favourite'} onPress={() => update(() => api.favourite(photo.id, !photo.favourite))} style={{ flex: 1 }} />
      </View>
      <Button small variant="ghost" label={photo.is_best ? 'Remove from best picks' : 'Add to best picks'}
        onPress={() => update(() => api.setBest(photo.id, !photo.is_best))} style={{ marginTop: space(2) }} />
      {msg ? <Muted style={{ textAlign: 'center', marginTop: space(2) }}>{msg}</Muted> : null}

      <Card style={{ marginTop: space(5) }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', marginBottom: space(2) }}>
          <Text style={[s.cardTitle, { flex: 1, marginBottom: 0 }]}>Tags</Text>
          <Button
            small
            variant="ghost"
            label="＋ Add tag"
            onPress={async () => {
              const [t, c] = await Promise.all([api.tags(photo.event_id, me).catch(() => []), api.catalogue(photo.event_id).catch(() => [])]);
              setAllTags(t);
              setCatalogue(c);
              setAdding(true);
            }}
          />
        </View>
        {tags.length === 0 ? <Muted style={{ fontSize: 13 }}>No tags on this photo yet.</Muted> : null}
        {tags.map((t) => (
          <View key={t.photo_tag_id} style={s.tagRow}>
            <Text onPress={() => router.push(`/tag/${t.tag_id}`)} style={s.tagName} accessibilityRole="link">
              {t.emoji} {t.name}
              {t.holder_here ? <Text style={{ color: colors.primary }}>  · winner's photo</Text> : null}
            </Text>
            <Reactions compact reactions={t.reactions} onToggle={(e) => asMe((m) => tagAction(() => api.react(t.tag_id, m, e, photo.id)))} />
          </View>
        ))}
      </Card>

      <Card style={{ marginTop: space(5) }}>
        <Text style={s.cardTitle}>Why UMe {photo.is_best ? 'picked' : 'scored'} this photo</Text>
        {photo.selection_reason ? <Text style={{ color: colors.text, marginBottom: space(3) }}>{photo.selection_reason}</Text> : null}
        {photo.duplicate_of ? <Muted style={{ marginBottom: space(3) }}>A similar shot scored higher, so this one was set aside.</Muted> : null}
        {photo.issues?.length ? (
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', marginBottom: space(3) }}>
            {photo.issues.map((i) => (
              <Text key={i} style={s.issue}>
                {ISSUE_LABELS[i] ?? i}
              </Text>
            ))}
          </View>
        ) : null}
        <ScoreBar label="Overall" value={photo.overall_score} />
        <ScoreBar label="Technical quality" value={photo.quality_score} />
        <ScoreBar label="Aesthetics" value={photo.aesthetic_score} />
        <ScoreBar label="Moment (smiles, people)" value={photo.moment_score} />
        <ScoreBar label="Sharpness" value={m.sharpness} />
        <ScoreBar label="Exposure" value={m.exposure} />
        <ScoreBar label="Composition" value={m.composition} />
        {photo.face_count ? (
          <>
            <ScoreBar label="Eyes open" value={m.eyes_open} />
            <ScoreBar label="Smiles" value={m.smile} />
          </>
        ) : null}
        <Muted style={{ fontSize: 12 }}>
          {photo.face_count} face{photo.face_count === 1 ? '' : 's'} · {photo.width}×{photo.height}
          {photo.taken_at ? ` · ${new Date(photo.taken_at).toLocaleString()}` : ''}
        </Muted>
      </Card>

      <Sheet visible={adding} title="Add a tag to this photo" onClose={() => setAdding(false)}>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
          {allTags
            .filter((t) => !tags.some((x) => x.tag_id === t.id))
            .map((t) => (
              <Chip
                key={t.id}
                label={`${t.emoji} ${t.name}`}
                style={{ marginBottom: 8 }}
                onPress={() =>
                  asMe((m) =>
                    tagAction(async () => {
                      await api.tagPhoto(t.id, photo.id, m);
                      setAdding(false);
                    }),
                  )
                }
              />
            ))}
        </View>
        <Text style={[s.section, { marginTop: space(4) }]}>More tags</Text>
        <CataloguePicker
          groups={catalogue}
          onPick={(entry) =>
            asMe((m) =>
              tagAction(async () => {
                await api.createTag(photo.event_id, { catalogue_key: entry.key, photo_id: photo.id, guest_id: m });
                setAdding(false);
              }),
            )
          }
        />
        <Muted style={{ fontSize: 12, marginTop: space(2) }}>Your own tags can be made on the event screen.</Muted>
      </Sheet>
      <WhoAreYou
        visible={asking}
        guests={guests}
        onClose={() => setAsking(false)}
        onChoose={async (g) => {
          const gid = await choose(g);
          const fn = pending.current;
          pending.current = null;
          if (gid && fn) fn(gid);
        }}
      />
    </ScrollView>
  );
}

const s = StyleSheet.create({
  wrap: { padding: space(4), paddingBottom: space(12), maxWidth: 900, width: '100%', alignSelf: 'center' },
  row: { flexDirection: 'row', gap: space(3) },
  section: { color: colors.muted, fontSize: 12, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6, marginTop: space(5), marginBottom: space(2) },
  tagRow: { paddingVertical: space(2), borderTopWidth: 1, borderTopColor: colors.border, gap: 6 },
  tagName: { color: colors.text, fontWeight: '600', fontSize: 14 },
  cardTitle: { color: colors.text, fontWeight: '700', fontSize: 16, marginBottom: space(2) },
  issue: { color: '#000', backgroundColor: colors.warning, fontWeight: '700', fontSize: 12, paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6, marginRight: 6, marginBottom: 6, overflow: 'hidden' },
});
