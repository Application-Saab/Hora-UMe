import { Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';

import { colors, radius, space } from '../lib/theme';

/** A bottom sheet built on the core Modal (no extra native module needed). */
export function Sheet({ visible, title, onClose, children }: { visible: boolean; title: string; onClose: () => void; children: React.ReactNode }) {
  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={s.backdrop} onPress={onClose} accessibilityLabel="Close" />
      <View style={s.sheet}>
        <View style={s.head}>
          <Text style={s.title}>{title}</Text>
          <Text onPress={onClose} style={s.close} accessibilityRole="button">
            Close
          </Text>
        </View>
        <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: space(8) }}>
          {children}
        </ScrollView>
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: '#000a' },
  sheet: { maxHeight: '80%', backgroundColor: colors.card, borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg, padding: space(4), borderTopWidth: 1, borderColor: colors.border, width: '100%', maxWidth: 720, alignSelf: 'center' },
  head: { flexDirection: 'row', alignItems: 'center', marginBottom: space(3) },
  title: { color: colors.text, fontSize: 17, fontWeight: '700', flex: 1 },
  close: { color: colors.muted, padding: space(1) },
});
