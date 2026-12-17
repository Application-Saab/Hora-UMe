import { useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { REACTIONS, ReactionSummary } from '../lib/api';
import { colors } from '../lib/theme';

type Props = {
  reactions: ReactionSummary[];
  onToggle: (emoji: string) => void;
  compact?: boolean;
};

/** Emoji reactions: tap one to add yours, tap again to take it back. "+" shows every choice. */
export function Reactions({ reactions, onToggle, compact }: Props) {
  const [open, setOpen] = useState(false);
  const shown = open ? REACTIONS.map((e) => reactions.find((r) => r.emoji === e) ?? { emoji: e, count: 0, mine: false, names: [] }) : reactions;
  return (
    <View style={s.row}>
      {shown.map((r) => (
        <Pressable
          key={r.emoji}
          onPress={() => {
            onToggle(r.emoji);
            setOpen(false);
          }}
          accessibilityRole="button"
          accessibilityLabel={`${r.emoji} ${r.count}${r.names.length ? `: ${r.names.join(', ')}` : ''}`}
          style={[s.pill, compact && s.small, r.mine && s.mine]}
        >
          <Text style={{ fontSize: compact ? 13 : 16 }}>{r.emoji}</Text>
          {r.count ? <Text style={[s.count, r.mine && { color: colors.text }]}>{r.count}</Text> : null}
        </Pressable>
      ))}
      <Pressable onPress={() => setOpen((v) => !v)} style={[s.pill, compact && s.small]} accessibilityRole="button" accessibilityLabel="Add a reaction">
        <Text style={s.add}>{open ? '×' : '☺︎+'}</Text>
      </Pressable>
    </View>
  );
}

export function reactionNames(reactions: ReactionSummary[]) {
  const names = [...new Set(reactions.flatMap((r) => r.names))];
  if (!names.length) return '';
  return names.length <= 3 ? names.join(', ') : `${names.slice(0, 2).join(', ')} and ${names.length - 2} more`;
}

const s = StyleSheet.create({
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  pill: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 999, backgroundColor: colors.cardHi, borderWidth: 1, borderColor: colors.border },
  small: { paddingHorizontal: 7, paddingVertical: 2 },
  mine: { borderColor: colors.primary, backgroundColor: colors.primarySoft },
  count: { color: colors.muted, fontWeight: '700', fontSize: 12 },
  add: { color: colors.muted, fontWeight: '700', fontSize: 13 },
});
