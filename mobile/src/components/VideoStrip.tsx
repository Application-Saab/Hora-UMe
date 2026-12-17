import { Image } from 'expo-image';
import { router } from 'expo-router';
import { useCallback, useEffect, useState } from 'react';
import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { api, imageUrl, type Video } from '../lib/api';
import { colors, radius, space } from '../lib/theme';

/** Videos captured with the UMe camera for an event, with their processing status. */
export function VideoStrip({ eventId, refreshKey }: { eventId: string; refreshKey?: unknown }) {
  const [videos, setVideos] = useState<Video[]>([]);
  const load = useCallback(() => {
    api.videos(eventId).then(setVideos).catch(() => undefined);
  }, [eventId]);
  useEffect(load, [load, refreshKey]);
  const working = videos.some((v) => v.status === 'queued' || v.status === 'processing');
  useEffect(() => {
    if (!working) return;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [working, load]);

  if (!videos.length) return null;
  return (
    <View style={{ marginBottom: space(3) }}>
      <Text style={s.section}>Videos</Text>
      <ScrollView horizontal showsHorizontalScrollIndicator={false}>
        {videos.map((v) => (
          <Pressable key={v.id} onPress={() => router.push(`/video/${v.id}`)} style={s.card}>
            {v.status === 'done' ? (
              <Image source={{ uri: imageUrl(`/videos/${v.id}/thumb`) }} style={s.thumb} contentFit="cover" />
            ) : (
              <View style={[s.thumb, s.pending]}>
                <Text style={s.pendingText}>{v.status === 'error' ? 'Failed' : 'Processing…'}</Text>
              </View>
            )}
            <Text style={s.meta} numberOfLines={1}>
              {v.duration ? `${Math.round(v.duration)} s` : ''}
              {v.metrics?.stabilised ? ' · stabilised' : ''}
              {v.face_count ? ` · ${v.face_count} 🙂` : ''}
            </Text>
          </Pressable>
        ))}
      </ScrollView>
    </View>
  );
}

const s = StyleSheet.create({
  section: { color: colors.muted, fontSize: 12, fontWeight: '700', textTransform: 'uppercase', letterSpacing: 0.6, marginBottom: space(2) },
  card: { width: 120, marginRight: space(2) },
  thumb: { width: 120, height: 160, borderRadius: radius.sm, backgroundColor: colors.card },
  pending: { alignItems: 'center', justifyContent: 'center', borderWidth: 1, borderColor: colors.border },
  pendingText: { color: colors.muted, fontSize: 12 },
  meta: { color: colors.muted, fontSize: 11, marginTop: 4 },
});
