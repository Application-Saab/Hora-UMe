import AsyncStorage from '@react-native-async-storage/async-storage';
import { useCallback, useEffect, useState } from 'react';

import { api, Guest } from './api';

// Who is using this phone, per event. Until accounts arrive (Phase 3), a guest is just a name.
const key = (eventId: string) => `ume.me.${eventId}`;

export async function getMe(eventId: string): Promise<string | null> {
  return AsyncStorage.getItem(key(eventId));
}

export async function setMe(eventId: string, guestId: string | null) {
  if (guestId) await AsyncStorage.setItem(key(eventId), guestId);
  else await AsyncStorage.removeItem(key(eventId));
}

/** The current guest for an event, the event's guest list, and a way to sign in by name. */
export function useMe(eventId: string | undefined) {
  const [me, setMeState] = useState<string | null>(null);
  const [guests, setGuests] = useState<Guest[]>([]);
  const [ready, setReady] = useState(false);

  const refresh = useCallback(async () => {
    if (!eventId) return;
    const [id, list] = await Promise.all([getMe(eventId), api.guests(eventId).catch(() => [] as Guest[])]);
    setGuests(list);
    // forget a guest that was deleted on the server
    const valid = id && list.some((g) => g.id === id) ? id : null;
    if (id && !valid) await setMe(eventId, null);
    setMeState(valid);
    setReady(true);
  }, [eventId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  const choose = useCallback(
    async (guest: Guest | string) => {
      if (!eventId) return null;
      const g = typeof guest === 'string' ? await api.addGuest(eventId, guest) : guest;
      await setMe(eventId, g.id);
      setMeState(g.id);
      setGuests((cur) => (cur.some((x) => x.id === g.id) ? cur : [...cur, g].sort((a, b) => a.name.localeCompare(b.name))));
      return g.id;
    },
    [eventId],
  );

  const meGuest = guests.find((g) => g.id === me) ?? null;
  return { me, meGuest, guests, ready, choose, refresh, setGuests };
}
