import { Image } from 'expo-image';
import { FlatList, Pressable, StyleSheet, Text, useWindowDimensions, View } from 'react-native';

import { imageUrl, Photo } from '../lib/api';
import { colors } from '../lib/theme';

type Props = {
  photos: Photo[];
  onPress: (p: Photo) => void;
  header?: React.ReactElement | null;
  empty?: React.ReactElement | null;
  refreshing?: boolean;
  onRefresh?: () => void;
};

export function PhotoGrid({ photos, onPress, header, empty, refreshing, onRefresh }: Props) {
  const { width } = useWindowDimensions();
  const cols = width > 1100 ? 6 : width > 800 ? 5 : width > 500 ? 4 : 3;
  const gap = 3;
  const size = (Math.min(width, 1400) - gap * (cols - 1)) / cols;
  return (
    <FlatList
      key={cols}
      data={photos}
      numColumns={cols}
      keyExtractor={(p) => p.id}
      ListHeaderComponent={header ?? undefined}
      ListEmptyComponent={empty ?? undefined}
      refreshing={refreshing}
      onRefresh={onRefresh}
      columnWrapperStyle={{ gap }}
      contentContainerStyle={{ gap, paddingBottom: 40 }}
      renderItem={({ item }) => (
        <Pressable onPress={() => onPress(item)} style={{ width: size, height: size }} accessibilityLabel={item.filename}>
          <Image source={{ uri: imageUrl(`/photos/${item.id}/thumb`) }} style={StyleSheet.absoluteFill} contentFit="cover" transition={150} />
          <View style={s.badges}>
            {item.is_best && item.rank ? <Text style={[s.badge, { backgroundColor: colors.primary }]}>★ {item.rank}</Text> : null}
            {item.duplicate_of ? <Text style={[s.badge, { backgroundColor: '#0009' }]}>Similar</Text> : null}
            {item.favourite ? <Text style={[s.badge, { backgroundColor: '#0009' }]}>♥</Text> : null}
          </View>
          {item.review_status !== 'pending' ? (
            <View style={[s.review, { backgroundColor: item.review_status === 'approved' ? colors.success : colors.danger }]}>
              <Text style={{ color: '#000', fontWeight: '800', fontSize: 12 }}>{item.review_status === 'approved' ? '✓' : '✕'}</Text>
            </View>
          ) : null}
          {item.issues && item.issues.length > 0 && !item.is_best ? <View style={s.issueDot} /> : null}
        </Pressable>
      )}
    />
  );
}

const s = StyleSheet.create({
  badges: { position: 'absolute', top: 6, left: 6, flexDirection: 'row', gap: 4 },
  badge: { color: '#fff', fontSize: 11, fontWeight: '700', paddingHorizontal: 6, paddingVertical: 2, borderRadius: 6, overflow: 'hidden' },
  review: { position: 'absolute', bottom: 6, right: 6, width: 20, height: 20, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  issueDot: { position: 'absolute', bottom: 8, left: 8, width: 8, height: 8, borderRadius: 4, backgroundColor: colors.warning },
});
