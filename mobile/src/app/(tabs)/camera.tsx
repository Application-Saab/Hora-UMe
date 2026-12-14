import * as ImagePicker from 'expo-image-picker';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { Platform, ScrollView, StyleSheet, Text, View } from 'react-native';

import { Button, Card, Chip, ErrorBanner, Muted } from '../../components/ui';
import { api, UEvent } from '../../lib/api';
import { colors, space } from '../../lib/theme';

/** Phase 1 capture: uses the system camera and sends each shot to the chosen event.
 *  The native UMe Camera (device-tuned processing, consistent colour) arrives in Phase 4. */
export default function CaptureScreen() {
  const [events, setEvents] = useState<UEvent[]>([]);
  const [eventId, setEventId] = useState<string | null>(null);
  const [count, setCount] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useFocusEffect(
    useCallback(() => {
      api
        .events()
        .then((evs) => {
          setEvents(evs);
          setEventId((cur) => cur ?? evs[0]?.id ?? null);
        })
        .catch((e) => setError(e.message));
    }, []),
  );

  const shoot = async () => {
    if (!eventId) return;
    setError(null);
    const perm = await ImagePicker.requestCameraPermissionsAsync();
    if (!perm.granted) {
      setError('UMe needs camera access to capture photos.');
      return;
    }
    const res = await ImagePicker.launchCameraAsync({ mediaTypes: ['images'], quality: 1, exif: true });
    if (res.canceled) return;
    setBusy(true);
    try {
      await api.upload(eventId, res.assets);
      setCount((c) => c + res.assets.length);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <ScrollView contentContainerStyle={s.wrap}>
      {error ? <ErrorBanner message={error} /> : null}
      <Text style={s.title}>Capture into an event</Text>
      <Muted>Every photo you take here goes straight into the event, ready for UMe to pick and edit.</Muted>

      <Text style={s.label}>Event</Text>
      {events.length ? (
        <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
          {events.map((e) => (
            <Chip key={e.id} label={e.name} active={eventId === e.id} onPress={() => setEventId(e.id)} style={{ marginBottom: 8 }} />
          ))}
        </View>
      ) : (
        <Button variant="secondary" label="Create an event first" onPress={() => router.push('/event/new')} />
      )}

      <Button label={busy ? 'Uploading…' : 'Take photo'} icon="◉" onPress={shoot} disabled={!eventId || busy || Platform.OS === 'web'} style={{ marginTop: space(6) }} />
      {Platform.OS === 'web' ? <Muted style={{ marginTop: space(2) }}>Capture works in the phone app. On the web, add photos from the event page.</Muted> : null}
      {count ? (
        <Card style={{ marginTop: space(4) }}>
          <Text style={{ color: colors.text }}>
            {count} photo{count === 1 ? '' : 's'} added this session.
          </Text>
          {eventId ? <Button small variant="ghost" label="Open event" onPress={() => router.push(`/event/${eventId}`)} style={{ marginTop: space(3) }} /> : null}
        </Card>
      ) : null}
    </ScrollView>
  );
}

const s = StyleSheet.create({
  wrap: { padding: space(5), maxWidth: 640, width: '100%', alignSelf: 'center' },
  title: { color: colors.text, fontSize: 22, fontWeight: '800', marginBottom: space(2) },
  label: { color: colors.text, fontWeight: '700', marginTop: space(5), marginBottom: space(2) },
});
