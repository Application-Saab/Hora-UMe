import Slider from '@react-native-community/slider';
import { Image } from 'expo-image';
import { useState } from 'react';
import { LayoutChangeEvent, Pressable, StyleSheet, Text, View } from 'react-native';

import { colors } from '../lib/theme';

/** Before/after viewer: drag the divider to wipe between original and edit,
 *  or press and hold the image to see the original. */
export function CompareView({ before, after, aspect }: { before: string; after: string; aspect: number }) {
  const [split, setSplit] = useState(0.5);
  const [width, setWidth] = useState(0);
  const [holding, setHolding] = useState(false);
  const onLayout = (e: LayoutChangeEvent) => setWidth(e.nativeEvent.layout.width);
  const pos = holding ? 1 : split;
  return (
    <View>
      <Pressable onPressIn={() => setHolding(true)} onPressOut={() => setHolding(false)}>
        <View style={[s.frame, { aspectRatio: aspect }]} onLayout={onLayout}>
          <Image source={{ uri: after }} style={StyleSheet.absoluteFill} contentFit="contain" transition={200} />
          <View style={[s.clip, { width: width * pos }]}>
            <Image source={{ uri: before }} style={{ width, height: '100%' }} contentFit="contain" />
          </View>
          {!holding ? <View style={[s.divider, { left: width * split - 1 }]} /> : null}
          <Text style={[s.tag, { left: 8 }]}>Original</Text>
          <Text style={[s.tag, { right: 8 }]}>UMe edit</Text>
        </View>
      </Pressable>
      <Slider
        value={split}
        onValueChange={setSplit}
        minimumValue={0}
        maximumValue={1}
        minimumTrackTintColor={colors.muted}
        maximumTrackTintColor={colors.primary}
        thumbTintColor={colors.text}
        style={{ marginTop: 6 }}
        accessibilityLabel="Compare original and edit"
      />
    </View>
  );
}

const s = StyleSheet.create({
  frame: { width: '100%', backgroundColor: '#000', overflow: 'hidden', borderRadius: 12, maxHeight: 640 },
  clip: { position: 'absolute', top: 0, bottom: 0, left: 0, overflow: 'hidden' },
  divider: { position: 'absolute', top: 0, bottom: 0, width: 2, backgroundColor: '#fff' },
  tag: { position: 'absolute', top: 8, color: '#fff', fontSize: 11, fontWeight: '700', backgroundColor: '#0008', paddingHorizontal: 8, paddingVertical: 3, borderRadius: 6, overflow: 'hidden' },
});
