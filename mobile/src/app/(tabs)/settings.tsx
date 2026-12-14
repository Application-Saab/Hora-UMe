import { useState } from 'react';
import { ScrollView, StyleSheet, Text, TextInput } from 'react-native';

import { Button, Card, Muted } from '../../components/ui';
import { api, getSettings, saveSettings } from '../../lib/api';
import { colors, radius, space } from '../../lib/theme';

export default function Settings() {
  const initial = getSettings();
  const [url, setUrl] = useState(initial.baseUrl);
  const [key, setKey] = useState(initial.apiKey);
  const [status, setStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setBusy(true);
    await saveSettings(url, key);
    try {
      await api.health();
      await api.styles(); // also checks the key
      setStatus('Connected ✓');
    } catch (e) {
      setStatus((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <ScrollView contentContainerStyle={s.wrap}>
      <Card>
        <Text style={s.title}>UMe server</Text>
        <Muted>Photos are analysed and edited on your own UMe server. No paid AI services are used.</Muted>
        <Text style={s.label}>Server address</Text>
        <TextInput value={url} onChangeText={setUrl} autoCapitalize="none" autoCorrect={false} placeholder="http://192.168.1.20:8000" placeholderTextColor={colors.muted} style={s.input} />
        <Text style={s.label}>Access key (if your server uses one)</Text>
        <TextInput value={key} onChangeText={setKey} autoCapitalize="none" autoCorrect={false} secureTextEntry placeholder="optional" placeholderTextColor={colors.muted} style={s.input} />
        <Button label="Save and test" onPress={save} loading={busy} style={{ marginTop: space(4) }} />
        {status ? <Muted style={{ marginTop: space(3) }}>{status}</Muted> : null}
      </Card>

      <Card style={{ marginTop: space(4) }}>
        <Text style={s.title}>Privacy</Text>
        <Muted>
          Your photos stay on your UMe server and are only used to pick and edit your memories. They are never used to train AI models. This version does not
          recognise who is in a photo; face recognition will ask for each person's consent before it is turned on.
        </Muted>
      </Card>
      <Muted style={{ textAlign: 'center', marginTop: space(6), fontSize: 12 }}>UMe 0.1 · Capture moments. We take care of the memories.</Muted>
    </ScrollView>
  );
}

const s = StyleSheet.create({
  wrap: { padding: space(4), maxWidth: 640, width: '100%', alignSelf: 'center' },
  title: { color: colors.text, fontSize: 17, fontWeight: '700', marginBottom: space(2) },
  label: { color: colors.text, fontWeight: '600', marginTop: space(4), marginBottom: space(2) },
  input: { backgroundColor: colors.bg, color: colors.text, borderRadius: radius.md, borderWidth: 1, borderColor: colors.border, padding: space(3), fontSize: 15 },
});
