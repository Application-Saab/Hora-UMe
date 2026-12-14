import Tabs from 'expo-router/js-tabs';
import { ColorValue, Text } from 'react-native';

import { colors } from '../../lib/theme';

const icon = (glyph: string) => ({ color }: { color: ColorValue }) => <Text style={{ color, fontSize: 20 }}>{glyph}</Text>;

export default function TabsLayout() {
  return (
    <Tabs
      screenOptions={{
        headerStyle: { backgroundColor: colors.bg },
        headerTintColor: colors.text,
        headerShadowVisible: false,
        tabBarStyle: { backgroundColor: colors.bg, borderTopColor: colors.border },
        tabBarActiveTintColor: colors.text,
        tabBarInactiveTintColor: colors.muted,
      }}
    >
      <Tabs.Screen name="index" options={{ title: 'Events', tabBarIcon: icon('◎') }} />
      <Tabs.Screen name="memories" options={{ title: 'Memories', tabBarIcon: icon('✦') }} />
      <Tabs.Screen name="camera" options={{ title: 'Capture', tabBarIcon: icon('◉') }} />
      <Tabs.Screen name="settings" options={{ title: 'Profile', tabBarIcon: icon('☰') }} />
    </Tabs>
  );
}
