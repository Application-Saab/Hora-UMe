import { Image } from 'expo-image';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';

import { Button, Empty, ErrorBanner, Muted, ProgressBar } from '../../components/ui';
import { api, eventEmoji, imageUrl, UEvent } from '../../lib/api';
import { colors, radius, space } from '../../lib/theme';

export default function EventsScreen() {
  const [events, setEvents] = useState<UEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      setEvents(await api.events());
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      load();
      const t = setInterval(() => {
        setEvents((cur) => {
          if (cur?.some((e) => e.status === 'processing')) load();
          return cur;
        });
      }, 2000);
      return () => clearInterval(t);
    }, [load]),
  );

  return (
    <View style={{ flex: 1 }}>
      {error ? <ErrorBanner message={error} onRetry={load} /> : null}
      <FlatList
        data={events ?? []}
        keyExtractor={(e) => e.id}
        contentContainerStyle={{ padding: space(4), gap: space(4), maxWidth: 900, width: '100%', alignSelf: 'center' }}
        refreshing={refreshing}
        onRefresh={async () => {
          setRefreshing(true);
          await load();
          setRefreshing(false);
        }}
        ListHeaderComponent={
          <View style={{ marginBottom: space(1) }}>
            <Text style={s.tagline}>Capture moments. We take care of the memories.</Text>
            <Button label="New event" icon="+" onPress={() => router.push('/event/new')} style={{ marginTop: space(3) }} />
          </View>
        }
        ListEmptyComponent={
          events ? (
            <Empty
              title="No events yet"
              body="Create an event, add its photos, and UMe will pick and edit the best ones for you."
            />
          ) : undefined
        }
        renderItem={({ item }) => <EventCard ev={item} />}
      />
    </View>
  );
}

function EventCard({ ev }: { ev: UEvent }) {
  return (
    <Pressable onPress={() => router.push(`/event/${ev.id}`)} style={({ pressed }) => [s.card, pressed && { opacity: 0.85 }]}>
      <View style={s.cover}>
        {ev.cover_photo_id ? (
          <Image source={{ uri: imageUrl(`/photos/${ev.cover_photo_id}/thumb`) }} style={StyleSheet.absoluteFill} contentFit="cover" />
        ) : (
          <Text style={{ fontSize: 44 }}>{eventEmoji(ev.event_type)}</Text>
        )}
      </View>
      <View style={{ padding: space(4) }}>
        <Text style={s.title}>
          {eventEmoji(ev.event_type)} {ev.name}
        </Text>
        <Muted>
          {ev.photo_count} photos
          {ev.best_count ? ` · ${ev.best_count} best picks` : ''}
          {ev.approved_count ? ` · ${ev.approved_count} approved` : ''}
          {ev.event_date ? ` · ${ev.event_date}` : ''}
        </Muted>
        {ev.status === 'processing' ? (
          <View style={{ marginTop: space(3) }}>
            <ProgressBar value={ev.progress} />
            <Muted style={{ marginTop: 6, fontSize: 12 }}>{ev.status_message}</Muted>
          </View>
        ) : ev.status === 'ready' ? (
          <Text style={[s.status, { color: colors.accent }]}>New photos ready to process</Text>
        ) : ev.status === 'error' ? (
          <Text style={[s.status, { color: colors.danger }]}>{ev.status_message}</Text>
        ) : null}
      </View>
    </Pressable>
  );
}

const s = StyleSheet.create({
  tagline: { color: colors.muted, fontSize: 14 },
  card: { backgroundColor: colors.card, borderRadius: radius.lg, overflow: 'hidden', borderWidth: 1, borderColor: colors.border },
  cover: { height: 170, backgroundColor: colors.cardHi, alignItems: 'center', justifyContent: 'center' },
  title: { color: colors.text, fontSize: 18, fontWeight: '700', marginBottom: 4 },
  status: { marginTop: space(2), fontSize: 13, fontWeight: '600' },
});
