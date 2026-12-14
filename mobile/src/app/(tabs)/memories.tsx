import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ScrollView, View } from 'react-native';

import { PhotoGrid } from '../../components/PhotoGrid';
import { Chip, Empty, ErrorBanner } from '../../components/ui';
import { api, Photo, UEvent } from '../../lib/api';
import { space } from '../../lib/theme';

type Mode = 'best' | 'favourites' | 'approved';

export default function Memories() {
  const [events, setEvents] = useState<UEvent[]>([]);
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [mode, setMode] = useState<Mode>('best');
  const [eventId, setEventId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const evs = await api.events();
      setEvents(evs);
      const scope = evs.filter((e) => (!eventId || e.id === eventId) && e.photo_count > 0);
      const lists = await Promise.all(scope.map((e) => api.photos(e.id, mode === 'approved' ? 'approved' : mode === 'best' ? 'best' : 'all')));
      let all = lists.flat();
      if (mode === 'favourites') all = all.filter((p) => p.favourite);
      setPhotos(all);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [mode, eventId]);

  useFocusEffect(
    useCallback(() => {
      load();
    }, [load]),
  );

  const header = (
    <View style={{ padding: space(4), gap: space(3) }}>
      {error ? <ErrorBanner message={error} onRetry={load} /> : null}
      <ScrollView horizontal showsHorizontalScrollIndicator={false}>
        <Chip label="Best photos" active={mode === 'best'} onPress={() => setMode('best')} />
        <Chip label="Approved" active={mode === 'approved'} onPress={() => setMode('approved')} />
        <Chip label="♥ Favourites" active={mode === 'favourites'} onPress={() => setMode('favourites')} />
      </ScrollView>
      {events.length > 1 ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false}>
          <Chip label="All events" active={!eventId} onPress={() => setEventId(null)} />
          {events.map((e) => (
            <Chip key={e.id} label={e.name} active={eventId === e.id} onPress={() => setEventId(e.id)} />
          ))}
        </ScrollView>
      ) : null}
    </View>
  );

  return (
    <PhotoGrid
      photos={photos}
      header={header}
      onPress={(p) => router.push(`/photo/${p.id}`)}
      empty={<Empty title="No memories yet" body="Best photos from your events show up here once UMe has processed them." />}
    />
  );
}
