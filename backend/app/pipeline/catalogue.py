"""The UMe tag catalogue: 100 event tags in 10 groups.

Every tag can be used in any event and tagged by hand. `status` says how UMe fills it:

* now      UMe finds the photos itself, with the models it already runs (faces, objects, poses)
* scene    needs an image-text model (planned); until then guests tag photos by hand
* phase2   needs to know who is who (Phase 2 face identification); guests tag by hand until then
* guests   always tagged by guests

`events` lists the event types a tag is suggested for (empty = every event type).
"""
from __future__ import annotations

from dataclasses import dataclass

WED, BDAY, ANNIV, FAMILY, REUNION, OFFICE, OTHER = (
    "wedding", "birthday", "anniversary", "family_gathering", "reunion", "office_party", "other")
CAKE_EVENTS = (BDAY, ANNIV, OFFICE, OTHER)


@dataclass(frozen=True)
class Entry:
    key: str
    name: str
    emoji: str
    kind: str  # moment | award
    group: str
    status: str  # now | scene | phase2 | guests
    description: str
    events: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()  # words in a custom tag's name that mean this tag

    @property
    def auto(self) -> bool:
        return self.status == "now"


GROUPS = ["Rituals and ceremonies", "Dance and music", "Emotions", "People and relationships", "Candid and fun",
          "Food and drink", "Décor and venue", "Style and outfits", "Awards", "Story of the day"]
R, D, E, P, C, F, V, S, A, T = GROUPS
M, AW = "moment", "award"

CATALOGUE: list[Entry] = [
    # ---- rituals and ceremonies
    Entry("cake", "Cake moments", "🎂", M, R, "now", "The cake, the candles and the cutting", CAKE_EVENTS,
          ("cake", "cutting")),
    Entry("candles", "Candle blowing", "🕯️", M, R, "now", "Making a wish and blowing out the candles", CAKE_EVENTS,
          ("candle", "wish")),
    Entry("cake_feeding", "Cake feeding", "🍰", M, R, "scene", "Feeding each other cake", CAKE_EVENTS),
    Entry("gifts", "Gift opening", "🎁", M, R, "scene", "Unwrapping presents", (BDAY, ANNIV, WED, OTHER)),
    Entry("rings", "Ring exchange", "💍", M, R, "scene", "Rings exchanged by the couple", (WED,)),
    Entry("varmala", "Varmala", "💐", M, R, "scene", "The garland exchange", (WED,)),
    Entry("haldi", "Haldi", "💛", M, R, "scene", "Haldi ceremony and turmeric smiles", (WED,)),
    Entry("mehndi", "Mehndi", "🌿", M, R, "scene", "Henna on hands and the mehndi party", (WED,)),
    Entry("pooja", "Pooja and aarti", "🪔", M, R, "scene", "Prayers, lamps and blessings", (WED, FAMILY, OTHER)),
    Entry("cradle", "Cradle and naming", "👶", M, R, "scene", "The baby, the cradle and the naming", (FAMILY, OTHER)),
    # ---- dance and music
    Entry("dance", "Dance floor", "💃", M, D, "now", "People dancing", (), ("dance floor", "dancing", "dj", "party")),
    Entry("best_dancer", "Best dancer", "🕺", AW, D, "now", "The best moves of the night", (),
          ("dancer", "dance", "moves")),
    Entry("couple_dance", "Couple dance", "👫", M, D, "now", "Two people dancing together", (), ("couple dance",)),
    Entry("group_dance", "Group dance", "👯", M, D, "now", "Three or more people dancing together", (),
          ("group dance", "flash mob")),
    Entry("kids_dancing", "Kids dancing", "🧒", M, D, "scene", "The little ones on the dance floor"),
    Entry("elders_dancing", "Elders dancing", "👵", M, D, "scene", "Grandparents and elders showing their moves"),
    Entry("garba", "Garba and dandiya", "🥢", M, D, "scene", "Dance circles and dandiya sticks", (WED, FAMILY, OTHER)),
    Entry("singing", "Sing-along", "🎤", M, D, "scene", "Singing together, antakshari, karaoke"),
    Entry("live_music", "Live music", "🎸", M, D, "scene", "Musicians and instruments"),
    Entry("dj", "DJ and lights", "🎧", M, D, "scene", "The DJ and the party lights"),
    # ---- emotions
    Entry("laughs", "Big laughs", "😂", M, E, "now", "Laughing out loud", (), ("laugh", "lol", "funny")),
    Entry("happy_tears", "Happy tears", "🥲", M, E, "scene", "Tears of joy"),
    Entry("surprise", "Surprise", "😮", M, E, "now", "Wide eyes and open mouths", (), ("surprise", "shock", "wow")),
    Entry("hugs", "Hugs", "🤗", M, E, "scene", "Warm hugs"),
    Entry("kisses", "Kisses and love", "😘", M, E, "scene", "A kiss on the cheek or forehead"),
    Entry("proud", "Proud moments", "🥹", M, E, "guests", "The moments that made someone proud"),
    Entry("tender", "Tender moments", "💗", M, E, "scene", "Gentle, caring moments"),
    Entry("excitement", "Excitement", "🤩", M, E, "now", "Arms up and big smiles", (), ("excite", "cheer", "yay")),
    Entry("calm", "Calm and quiet", "😌", M, E, "scene", "Peaceful, quiet moments"),
    Entry("silly", "Silly faces", "🤪", M, E, "now", "Tongues out, puffed cheeks and winks", (),
          ("silly", "goofy", "crazy face", "funny face")),
    # ---- people and relationships
    Entry("group", "Group photos", "👥", M, P, "now", "Everyone together, looking at the camera", (),
          ("group", "family", "everyone", "together")),
    Entry("family", "Family portraits", "👨‍👩‍👧", M, P, "phase2", "Each family together"),
    Entry("couples", "Couple shots", "💑", M, P, "now", "Two people together, looking at the camera", (),
          ("couple", "pair", "duo")),
    Entry("siblings", "Siblings", "🧑‍🤝‍🧑", M, P, "phase2", "Brothers and sisters together"),
    Entry("grandparents", "Grandparents and grandkids", "👴", M, P, "phase2", "Grandparents with the grandchildren"),
    Entry("friends", "Friends squad", "🫂", M, P, "phase2", "The friend groups"),
    Entry("kids", "Kids corner", "🧸", M, P, "scene", "Photos of the children"),
    Entry("baby", "Baby moments", "🍼", M, P, "scene", "The babies, awake or asleep"),
    Entry("parents_child", "Parents and child", "👪", M, P, "phase2", "Parents with their children"),
    Entry("guest_of_honour", "Guest of honour", "⭐", M, P, "phase2", "Every photo of the birthday child, couple or baby"),
    # ---- candid and fun
    Entry("candid", "Candid moments", "📸", M, C, "now", "Natural, unposed smiles", (), ("candid", "natural", "unposed")),
    Entry("selfies", "Selfies", "🤳", M, C, "now", "Selfies and close-up group selfies", (), ("selfie", "groupie")),
    Entry("photobombs", "Photobombs", "🫣", M, C, "scene", "Someone sneaking into the shot"),
    Entry("behind_scenes", "Behind the scenes", "🎬", M, C, "scene", "Setting up and getting things ready"),
    Entry("jumps", "Jumps and action", "🦘", M, C, "now", "Caught mid-air", (), ("jump", "action")),
    Entry("pets", "Pets", "🐶", M, C, "now", "Dogs, cats and other furry guests", (), ("pet", "dog", "cat")),
    Entry("games", "Games and activities", "🎲", M, C, "scene", "Party games, quizzes and tambola"),
    Entry("kids_playing", "Kids playing", "⚽", M, C, "scene", "Children running, playing and laughing"),
    Entry("poses", "Poses and peace signs", "✌️", M, C, "scene", "Hand signs and fun poses for the camera"),
    Entry("phones", "Phone moments", "📱", M, C, "now", "Looking at a phone together", (), ("phone", "mobile")),
    # ---- food and drink
    Entry("feast", "Food and feast", "🍽️", M, F, "now", "Food on the table and people eating", (),
          ("food", "feast", "dinner", "lunch", "meal", "eat")),
    Entry("cheers", "Cheers and toasts", "🥂", M, F, "now", "Glasses raised", (), ("cheers", "toast")),
    Entry("sweets", "Sweets and desserts", "🍮", M, F, "scene", "Mithai and desserts"),
    Entry("feeding", "Feeding each other", "🥄", M, F, "scene", "One person feeding another"),
    Entry("buffet", "Buffet line", "🍛", M, F, "scene", "At the buffet"),
    Entry("chai", "Chai and coffee", "☕", M, F, "scene", "Cups of chai and coffee"),
    Entry("drinks", "Drinks and mocktails", "🍹", M, F, "now", "Glasses and bottles in hand", (),
          ("drink", "mocktail", "cocktail", "bar")),
    Entry("live_counter", "Live counter", "👨‍🍳", M, F, "scene", "Chefs cooking for the guests"),
    Entry("kids_eating", "Kids eating", "🍪", M, F, "scene", "Children with their food"),
    Entry("table_talk", "Table talk", "🪑", M, F, "now", "Smiling conversations around the table", (),
          ("table", "conversation", "chat")),
    # ---- décor and venue
    Entry("details", "Décor and details", "🎈", M, V, "now", "Decoration, venue and details without people", (),
          ("decor", "décor", "decoration", "detail")),
    Entry("backdrop", "Balloons and backdrop", "🎊", M, V, "scene", "The photo wall and balloon arch"),
    Entry("flowers", "Flowers", "🌸", M, V, "scene", "Flowers and garlands"),
    Entry("lights", "Lights", "✨", M, V, "scene", "Fairy lights, lanterns and candles"),
    Entry("stage", "Stage", "🎭", M, V, "scene", "The stage and what happened on it"),
    Entry("venue", "Venue wide shots", "🏛️", M, V, "now", "The whole venue and the crowd", (), ("venue", "crowd", "hall")),
    Entry("table_settings", "Table settings", "🍴", M, V, "now", "Laid tables before the guests arrive", (),
          ("table setting", "tablescape")),
    Entry("signs", "Name boards and signs", "🪧", M, V, "scene", "Welcome boards and signs"),
    Entry("rangoli", "Rangoli", "🎨", M, V, "scene", "Rangoli and floor art"),
    Entry("outdoor", "Outdoor and garden", "🌳", M, V, "scene", "Lawns, trees and open sky"),
    # ---- style and outfits
    Entry("traditional", "Traditional wear", "🥻", M, S, "scene", "Sarees, lehengas, kurtas and sherwanis"),
    Entry("western", "Western wear", "👔", M, S, "scene", "Suits, dresses and ties"),
    Entry("twinning", "Twinning", "👯‍♀️", M, S, "scene", "Matching outfits"),
    Entry("jewellery", "Jewellery", "💎", M, S, "scene", "Necklaces, earrings and bangles"),
    Entry("makeup", "Hair and makeup", "💄", M, S, "scene", "The look, up close"),
    Entry("footwear", "Footwear", "👠", M, S, "scene", "Shoes and juttis"),
    Entry("accessories", "Sunglasses and hats", "🕶️", M, S, "scene", "Fun accessories"),
    Entry("kids_dressed", "Kids dressed up", "🦸", M, S, "scene", "Children in costumes and festive wear"),
    Entry("colour_theme", "Colour theme", "🎨", M, S, "now", "Guests wearing the event's main colour", (),
          ("colour", "color", "theme", "dress code")),
    Entry("embroidery", "Embroidery and fabric", "🧵", M, S, "scene", "Outfit details up close"),
    # ---- awards
    Entry("smile", "Brightest smile", "😁", AW, A, "now", "The biggest, happiest smile", (), ("smile", "happiest")),
    Entry("best_dressed", "Best dressed", "👗", AW, A, "scene", "The best outfit of the day", (),
          ("dressed", "outfit", "style")),
    Entry("life_of_party", "Life of the party", "🥳", AW, A, "phase2", "The one who kept the party going"),
    Entry("most_photographed", "Most photographed", "📷", AW, A, "phase2", "The guest in the most photos"),
    Entry("loudest_laugh", "Loudest laugh", "🤣", AW, A, "now", "The biggest laugh of the day", (),
          ("laugh", "laughter")),
    Entry("cutest_kid", "Cutest kid", "🧸", AW, A, "scene", "The cutest little guest", (), ("cutest", "kid")),
    Entry("best_couple", "Best couple", "💑", AW, A, "now", "The couple of the day", (), ("couple",)),
    Entry("most_energetic", "Most energetic", "⚡", AW, A, "phase2", "Never stood still"),
    Entry("selfie_champion", "Selfie champion", "🤳", AW, A, "phase2", "In the most selfies"),
    Entry("star", "Star of the day", "🌟", AW, A, "phase2", "The guest of honour's best photo"),
    # ---- story of the day
    Entry("best_photos", "Best photos", "⭐", M, T, "now", "UMe's best picks of the event", (),
          ("best", "top", "favourite")),
    Entry("arrivals", "Arrivals and welcome", "🚪", M, T, "scene", "Guests arriving and being welcomed"),
    Entry("getting_ready", "Getting ready", "🪞", M, T, "scene", "Dressing up before the event"),
    Entry("entrance", "Grand entrance", "🎉", M, T, "scene", "The guest of honour walking in"),
    Entry("speeches", "Speeches", "🎙️", M, T, "scene", "Speeches and toasts"),
    Entry("blessings", "Blessings from elders", "🙏", M, T, "scene", "Touching feet and blessings"),
    Entry("return_gifts", "Return gifts", "🎀", M, T, "scene", "Guests receiving return gifts"),
    Entry("golden_hour", "Golden hour", "🌇", M, T, "now", "Warm evening light", (), ("golden", "sunset")),
    Entry("night", "Night moments", "🌙", M, T, "now", "After dark", (), ("night", "evening")),
    Entry("goodbyes", "Goodbyes", "👋", M, T, "scene", "Farewells at the end of the day"),
]

BY_KEY: dict[str, Entry] = {e.key: e for e in CATALOGUE}
assert len(BY_KEY) == len(CATALOGUE) == 100, "catalogue keys must be unique and there are 100 tags"


def for_event(event_type: str | None) -> list[Entry]:
    """Tags suggested for an event type (all of them when the type is unknown)."""
    return [e for e in CATALOGUE if not e.events or not event_type or event_type in e.events]
