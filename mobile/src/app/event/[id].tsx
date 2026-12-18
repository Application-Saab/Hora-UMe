import * as ImagePicker from 'expo-image-picker';
import { router, Stack, useFocusEffect, useLocalSearchParams } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, Platform, ScrollView, StyleSheet, Text, View } from 'react-native';

import { NewTagSheet, TagStrip } from '../../components/TagStrip';
import { VideoStrip } from '../../components/VideoStrip';
import { WhoAreYou } from '../../components/WhoAreYou';
import { PhotoGrid } from '../../components/PhotoGrid';
import { Button, Card, Chip, Empty, ErrorBanner, Muted, ProgressBar } from '../../components/ui';
import { api, eventEmoji, imageUrl, Photo, PhotoFilter, Style, Tag, TagKind, UEvent } from '../../lib/api';
import { downloadAndShare } from '../../lib/files';
import { useMe } from '../../lib/me';
import { colors, space } from '../../lib/theme';

const FILTERS: { key: PhotoFilter; label: string }[] = [
  { key: 'best', label: 'Best picks' },
  { key: 'all', label: 'All' },
  { key: 'duplicates', label: 'Similar' },
  { key: 'issues', label: 'Needs attention' },
  { key: 'approved', label: 'Approved' },
  { key: 'rejected', label: 'Rejected' },
];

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

export default function EventScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [ev, setEv] = useState<UEvent | null>(null);
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [filter, setFilter] = useState<PhotoFilter>('best');
  const [styles, setStyles] = useState<Style[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [upload, setUpload] = useState<{ done: number; total: number } | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [tags, setTags] = useState<Tag[]>([]);
  const [newTag, setNewTag] = useState(false);
  const [asking, setAsking] = useState(false);
  const { me, meGuest, guests, choose } = useMe(id);
  const filterRef = useRef(filter);
  filterRef.current = filter;

  const load = useCallback(async () => {
    if (!id) return;
    try {
      const e = await api.event(id);
      setEv(e);
      // before processing there are no best picks yet; show everything
      const f = e.best_count === 0 && filterRef.current === 'best' ? 'all' : filterRef.current;
      setPhotos(await api.photos(id, f));
      if (e.photo_count) setTags(await api.tags(id, me).catch(() => []));
      setError(null);
    } catch (err) {
      setError((err as Error).message);
    }
  }, [id, me]);

  useFocusEffect(
    useCallback(() => {
      load();
    }, [load]),
  );
  useEffect(() => {
    load();
  }, [filter, load]);
  useEffect(() => {
    api.styles().then(setStyles).catch(() => undefined);
  }, []);
  // poll while processing
  useEffect(() => {
    if (ev?.status !== 'processing') return;
    const t = setInterval(load, 1500);
    return () => clearInterval(t);
  }, [ev?.status, load]);

  const addPhotos = async () => {
    if (!ev) return;
    const res = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'],
      allowsMultipleSelection: true,
      selectionLimit: 0,
      quality: 1,
      exif: true,
    });
    if (res.canceled || !res.assets.length) return;
    setUpload({ done: 0, total: res.assets.length });
    setNotice(null);
    try {
      const out = await api.upload(ev.id, res.assets, (done, total) => setUpload({ done, total }));
      const skipped = out.skipped.length ? ` ${out.skipped.length} skipped (${out.skipped[0].reason}${out.skipped.length > 1 ? ', …' : ''}).` : '';
      setNotice(`Added ${out.added.length} photo${out.added.length === 1 ? '' : 's'}.${skipped}`);
      if (out.added.length) {
        await api.process(ev.id); // start analysing straight away
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setUpload(null);
      setFilter('all');
      load();
    }
  };

  const process = async () => {
    if (!ev) return;
    try {
      setEv(await api.process(ev.id));
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const applyStyle = async (style: string) => {
    if (!ev) return;
    setBusy(style);
    try {
      setEv(await api.applyStyle(ev.id, style));
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const approveAll = async () => {
    if (!ev) return;
    setBusy('approve');
    try {
      const best = await api.photos(ev.id, 'best');
      await api.bulkReview(ev.id, best.filter((p) => p.review_status === 'pending').map((p) => p.id), 'approved');
      await load();
    } finally {
      setBusy(null);
    }
  };

  const exportZip = async () => {
    if (!ev) return;
    setBusy('export');
    try {
      const safe = ev.name.replace(/[^A-Za-z0-9]+/g, '_').slice(0, 60) || 'event';
      await downloadAndShare(imageUrl(`/events/${ev.id}/export`), `UMe_${safe}.zip`, 'application/zip');
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(null);
    }
  };

  const remove = () =>
    ev &&
    confirm('Delete event?', 'This removes the event and all its photos from UMe.', async () => {
      await api.deleteEvent(ev.id);
      router.back();
    });

  if (!ev) {
    return error ? <ErrorBanner message={error} onRetry={load} /> : null;
  }

  const processing = ev.status === 'processing';
  const header = (
    <View style={s.header}>
      <Stack.Screen options={{ title: `${eventEmoji(ev.event_type)} ${ev.name}`, headerRight: () => <Text onPress={remove} style={{ color: colors.danger, paddingHorizontal: 12 }}>Delete</Text> }} />
      {error ? <ErrorBanner message={error} onRetry={load} /> : null}

      <View style={s.stats}>
        <Stat n={ev.photo_count} label="photos" />
        <Stat n={ev.best_count} label="best picks" />
        <Stat n={ev.duplicate_count} label="similar" />
        <Stat n={ev.approved_count} label="approved" />
      </View>

      {upload ? (
        <Card style={{ marginBottom: space(3) }}>
          <Text style={s.cardTitle}>
            Uploading {upload.done} of {upload.total}
          </Text>
          <ProgressBar value={upload.done / upload.total} />
        </Card>
      ) : processing ? (
        <Card style={{ marginBottom: space(3) }}>
          <Text style={s.cardTitle}>UMe is working on your photos</Text>
          <ProgressBar value={ev.progress} />
          <Muted style={{ marginTop: 6, fontSize: 12 }}>{ev.status_message}</Muted>
        </Card>
      ) : null}
      {notice ? <Muted style={{ marginBottom: space(3) }}>{notice}</Muted> : null}

      <View style={s.actions}>
        <Button label="Add photos" icon="+" onPress={addPhotos} disabled={!!upload || processing} style={{ flex: 1 }} />
        {ev.status === 'ready' || ev.status === 'error' ? (
          <Button label="Find best photos" variant="secondary" onPress={process} style={{ flex: 1 }} />
        ) : (
          <Button label="Export" icon="⇩" variant="secondary" onPress={exportZip} loading={busy === 'export'} disabled={!ev.best_count || processing} style={{ flex: 1 }} />
        )}
      </View>

      {ev.best_count > 0 ? (
        <>
          <Text style={s.section}>Style for all best picks</Text>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginBottom: space(3) }}>
            {styles.map((st) => (
              <Chip key={st.key} label={busy === st.key ? '…' : st.name} active={ev.default_style === st.key} onPress={() => applyStyle(st.key)} />
            ))}
          </ScrollView>
          <View style={s.actions}>
            <Button small variant="ghost" label="Approve all best picks" onPress={approveAll} loading={busy === 'approve'} />
          </View>
        </>
      ) : null}

      {ev.status === 'done' || tags.some((t) => t.photo_count > 0) ? (
        <>
          <View style={{ flexDirection: 'row', alignItems: 'center', marginBottom: space(2) }}>
            <Text style={[s.section, { flex: 1, marginBottom: 0, marginTop: 0 }]}>Tags</Text>
            <Text onPress={() => setAsking(true)} style={{ color: colors.muted, fontSize: 12 }} accessibilityRole="button">
              {meGuest ? `You are ${meGuest.name} · change` : 'Who are you?'}
            </Text>
          </View>
          <TagStrip tags={tags} onNew={() => setNewTag(true)} />
        </>
      ) : null}

      {ev.video_count ? <VideoStrip eventId={ev.id} refreshKey={ev.video_count} /> : null}

      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ marginTop: space(2) }}>
        {FILTERS.map((f) => (
          <Chip key={f.key} label={f.label} active={filter === f.key} onPress={() => setFilter(f.key)} />
        ))}
      </ScrollView>
    </View>
  );

  return (
    <View style={{ flex: 1 }}>
      <PhotoGrid
        photos={photos}
        header={header}
        onPress={(p) => router.push(`/photo/${p.id}`)}
        onRefresh={load}
        refreshing={false}
        empty={
          ev.photo_count === 0 ? (
            <Empty title="Add your event photos" body="Pick all the photos from the event. UMe checks each one, groups similar shots, picks the best and edits them." />
          ) : (
            <Empty title="Nothing here" body="No photos match this filter." />
          )
        }
      />
      <NewTagSheet
        visible={newTag}
        eventId={ev.id}
        onClose={() => setNewTag(false)}
        onCreate={async (name: string, kind: TagKind, emoji?: string) => {
          const t = await api.createTag(ev.id, { name, kind, emoji, guest_id: me });
          await load();
          router.push(`/tag/${t.id}`);
        }}
        onPick={async (entry) => {
          const t = await api.createTag(ev.id, { catalogue_key: entry.key, guest_id: me });
          await load();
          router.push(`/tag/${t.id}`);
        }}
      />
      <WhoAreYou visible={asking} guests={guests} onClose={() => setAsking(false)} onChoose={choose} />
    </View>
  );
}

function Stat({ n, label }: { n: number; label: string }) {
  return (
    <View style={{ alignItems: 'center', flex: 1 }}>
      <Text style={{ color: colors.text, fontSize: 22, fontWeight: '800' }}>{n}</Text>
      <Muted style={{ fontSize: 12 }}>{label}</Muted>
    </View>
  );
}

const s = StyleSheet.create({
  header: { padding: space(4), paddingBottom: space(3) },
  stats: { flexDirection: 'row', marginBottom: space(4), backgroundColor: colors.card, borderRadius: 16, paddingVertical: space(3), borderWidth: 1, borderColor: colors.border },
  actions: { flexDirection: 'row', gap: space(3), marginBottom: space(3) },
  cardTitle: { color: colors.text, fontWeight: '700', marginBottom: space(2) },
  section: { color: colors.muted, fontSize: 12, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6, marginBottom: space(2), marginTop: space(1) },
});
