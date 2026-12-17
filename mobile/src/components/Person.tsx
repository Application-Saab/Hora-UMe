import { Image } from 'expo-image';
import { Text, View } from 'react-native';

import { cropUrl, Guest } from '../lib/api';
import { colors } from '../lib/theme';

/** A round picture of a person: their face in a photo if known, else their initial. */
export function Person({ photoId, box, guest, size = 56 }: { photoId?: string | null; box?: number[] | null; guest?: Guest | null; size?: number }) {
  const pid = photoId ?? guest?.photo_id;
  const b = box ?? guest?.box;
  const style = { width: size, height: size, borderRadius: size / 2, overflow: 'hidden' as const, backgroundColor: colors.primarySoft, alignItems: 'center' as const, justifyContent: 'center' as const };
  if (pid && b) {
    return (
      <View style={style}>
        <Image source={{ uri: cropUrl(pid, b, size > 80 ? 384 : 192) }} style={{ width: size, height: size }} contentFit="cover" transition={120} />
      </View>
    );
  }
  return (
    <View style={style}>
      <Text style={{ color: colors.text, fontWeight: '800', fontSize: size * 0.4 }}>{guest?.name?.[0]?.toUpperCase() ?? '?'}</Text>
    </View>
  );
}
