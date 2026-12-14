import { Stack, useLocalSearchParams } from 'expo-router';
import { useVideoPlayer, VideoView } from 'expo-video';
import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, Text, View } from 'react-native';

import { Button, ErrorBanner, Muted } from '../../components/ui';
import { api, imageUrl, type Video } from '../../lib/api';
import { downloadAndShare } from '../../lib/files';
import { colors, space } from '../../lib/theme';

export default function VideoScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const [v, setV] = useState<Video | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [original, setOriginal] = useState(false);
  useEffect(() => {
    if (id) api.video(id).then(setV).catch((e) => setError(e.message));
  }, [id]);
  const src = id ? imageUrl(`/videos/${id}/file`, { version: original ? 'original' : 'processed' }) : null;
  const player = useVideoPlayer(src, (p) => {
    p.loop = true;
  });

  const m = v?.metrics;
  return (
    <ScrollView contentContainerStyle={{ paddingBottom: space(10) }}>
      <Stack.Screen options={{ title: 'Video' }} />
      {error ? <ErrorBanner message={error} /> : null}
      <VideoView player={player} style={s.video} nativeControls contentFit="contain" />
      <View style={{ padding: space(4) }}>
        <View style={{ flexDirection: 'row', gap: space(2), marginBottom: space(3) }}>
          <Button small variant={original ? 'ghost' : 'primary'} label="UMe" onPress={() => setOriginal(false)} />
          <Button small variant={original ? 'primary' : 'ghost'} label="Original" onPress={() => setOriginal(true)} />
          <Button small variant="secondary" label="Share" icon="⇪" onPress={() => src && downloadAndShare(src, `${v?.filename ?? 'video'}`.replace(/\.\w+$/, '') + '_UMe.mp4', 'video/mp4')} />
        </View>
        {v ? <Text style={s.status}>{v.status_message ?? v.status}</Text> : null}
        {m ? (
          <>
            <Muted>{m.stabilised ? `Stabilised: shake reduced from ${(m.shake_before! * 1000).toFixed(1)} to ${(m.shake_after! * 1000).toFixed(1)} (‰ of frame width)` : 'Already steady: no stabilisation needed'}</Muted>
            {m.flicker_before ? <Muted>Brightness flicker: {(m.flicker_before * 100).toFixed(1)}% → {(m.flicker_after! * 100).toFixed(1)}%</Muted> : null}
            {m.faces ? <Muted>Faces: up to {m.faces.max_faces}, visible for {m.faces.seconds_with_faces} s</Muted> : null}
            {m.thumbnail_time !== undefined ? <Muted>Cover picked at {m.thumbnail_time} s</Muted> : null}
          </>
        ) : null}
      </View>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  video: { width: '100%', aspectRatio: 9 / 16, maxHeight: 560, backgroundColor: '#000' },
  status: { color: colors.text, fontWeight: '700', marginBottom: space(2) },
});
