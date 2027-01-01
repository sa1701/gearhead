"""The manual's own words: what it calls a part, and what owners call the same part.

Each manual uses one name for a part. Owners use another: "handbrake" finds nothing in a
manual that says "parking brake", so the question was searched badly and then refused.

NAMES groups the names people use for one part. Nothing here says which name is right.
An owner's word is swapped only when this manual never uses it and does use another name
from the same group, so the same list works for a manual written in British English.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from .search import all_texts

NAMES: tuple[tuple[str, ...], ...] = (
    # brakes, steering, suspension
    ("parking brake", "handbrake", "hand brake", "emergency brake", "e-brake", "park brake"),
    ("disc", "disk"),
    ("rotor", "brake disc", "brake disk"),
    ("tie-rod", "tie rod", "track rod", "steering rod"),
    ("steering damper", "steering stabiliser", "steering stabilizer"),
    ("stabilizer bar", "stabiliser bar", "sway bar", "anti-roll bar", "anti roll bar", "antiroll bar"),
    ("stabilizer", "stabiliser"),
    ("shock absorber", "shockie", "shocky", "shocker", "damper strut"),
    ("coil spring", "suspension spring"),
    ("leading arm", "radius arm"),
    ("pitman arm", "drop arm"),
    ("knuckle", "swivel hub", "stub axle"),
    ("load sensing valve", "brake bias valve", "load proportioning valve", "brake proportioning valve", "brake compensator"),
    ("brake booster", "brake servo", "vacuum servo"),
    ("panhard rod", "panhard bar", "track bar"),
    ("steering gear", "steering box"),
    ("tire", "tyre"),
    ("road wheel", "rim", "alloy wheel", "alloys"),
    ("wheel nut", "lug nut"),
    # body
    ("hood lock", "bonnet lock", "bonnet catch", "bonnet latch", "hood latch", "hood catch", "bonnet release", "hood release"),
    ("hood", "bonnet"),
    ("fender", "mudguard", "front wing"),
    ("windshield", "windscreen", "front glass"),
    ("back door", "tailgate", "boot lid", "boot door", "trunk lid", "rear hatch", "barn door"),
    ("license", "licence", "number plate", "rego plate"),
    ("bumper", "fender bar", "bumper bar"),
    ("weatherstrip", "door rubber", "door seal", "rubber seal"),
    ("instrument panel", "dashboard", "dash board"),
    ("glove box", "glovebox", "glove compartment", "cubby hole", "cubbyhole", "cubby"),
    ("electric sunroof", "power sunroof", "electric sun roof", "automatic sunroof"),
    ("sunroof", "sun roof", "moonroof"),
    ("power window", "electric window", "electrical window", "automatic window"),
    ("power door lock", "central locking", "central lock", "automatic door lock", "auto door lock", "electric door lock"),
    ("window regulator", "window winder"),
    ("door lock actuator", "door lock motor", "door lock solenoid"),
    ("power door mirror", "electric mirror", "power mirror", "electric door mirror", "electric wing mirror", "electric side mirror"),
    ("heated seat", "seat heater", "seat warmer", "electric seat heater", "electric seat warmer"),
    ("power seat", "electric seat", "powered seat"),
    ("door mirror", "wing mirror", "side mirror", "outside mirror"),
    ("seat belt", "seatbelt", "safety belt"),
    # electrical
    ("alternator", "dynamo", "generator"),
    ("starter motor", "starting motor", "self starter", "self motor", "starter"),
    ("power antenna", "electric antenna", "electric aerial", "automatic antenna", "automatic aerial", "auto antenna"),
    ("antenna", "aerial"),
    ("turn signal", "turn indicator", "blinker", "winker", "trafficator"),
    ("headlamp", "headlight", "head light", "head lamp"),
    ("fog lamp", "fog light", "foglight", "foglamp"),
    ("stop lamp", "brake light", "brake lamp", "stop light"),
    ("tail lamp", "tail light", "taillight", "rear light"),
    ("back-up lamp", "reverse light", "reversing light", "reverse lamp", "backup light"),
    ("interior lamp", "interior light", "cabin light", "roof light", "room lamp", "dome light", "courtesy light"),
    ("license lamp", "number plate light", "licence plate light", "license plate light"),
    ("warning lamp", "warning light"),
    ("tachometer", "rev counter", "rpm gauge", "rpm meter", "revs gauge"),
    ("speedometer", "speedo"),
    ("odometer", "mileage counter", "odo"),
    ("fuel gauge", "petrol gauge", "diesel gauge"),
    ("water temperature gauge", "temp gauge", "temperature gauge", "heat gauge"),
    ("washer", "screen wash", "squirter"),
    ("rear window defogger", "rear demister", "rear window demister", "rear defroster", "heated rear window", "back window heater"),
    ("defogger", "demister"),
    ("cigarette lighter", "cig lighter", "lighter socket"),
    ("ascd", "cruise control"),
    ("multi-remote", "remote fob", "key fob", "remote key"),
    ("fusible link", "main fuse"),
    ("fuse block", "fuse box", "fusebox"),
    ("spiral cable", "clock spring", "clockspring"),
    ("combination meter", "instrument cluster", "gauge cluster", "dash cluster"),
    ("fuel tank gauge unit", "fuel level sensor", "fuel level sender", "fuel sender", "tank sender", "float sender"),
    ("thermal transmitter", "temperature sender", "temp sender"),
    ("warning chime", "warning buzzer"),
    ("inhibitor switch", "neutral safety switch", "neutral start switch"),
    # engine
    ("glow plug", "heater plug", "heating plug"),
    ("spark plug", "sparkplug"),
    ("drive belt", "fan belt", "alternator belt", "serpentine belt", "v-belt"),
    ("cooling fan", "radiator fan", "engine fan", "electric fan"),
    ("fluid coupling", "fan coupling", "viscous coupling", "viscous fan clutch", "fan clutch", "viscous hub",
     "viscous fan hub", "viscous fan coupling", "fan viscous coupling", "clutch fan"),
    ("muffler", "silencer", "exhaust box"),
    ("catalyst", "catalytic converter", "cat converter"),
    ("three way catalyst", "catalytic converter"),
    ("air cleaner", "air filter"),
    ("oil pan", "sump"),
    ("rocker cover", "tappet cover", "valve cover", "cam cover"),
    ("crankshaft pulley", "harmonic balancer", "crank pulley"),
    ("cylinder head gasket", "head gasket"),
    ("cylinder block", "engine block"),
    ("connecting rod", "conrod", "con rod"),
    ("connecting rod bearing", "rod bearing", "big end bearing", "big-end bearing"),
    ("piston pin", "gudgeon pin", "wrist pin"),
    ("intake manifold", "inlet manifold"),
    ("injection nozzle", "fuel injector", "diesel injector"),
    ("oil pressure switch", "oil pressure sender", "oil pressure sensor"),
    ("engine mounting", "engine mount"),
    ("accelerator pedal", "gas pedal", "throttle pedal"),
    ("accelerator", "gas pedal"),
    ("gasoline", "petrol", "benzine"),
    ("fuel filler cap", "petrol cap", "fuel cap", "gas cap", "diesel cap"),
    ("fuel pump", "electric fuel pump", "petrol pump"),
    ("fuel tank", "petrol tank", "gas tank"),
    ("injection pump", "injector pump", "diesel pump"),
    ("turbocharger", "turbo charger", "turbo"),
    ("coolant", "antifreeze", "anti-freeze", "radiator water"),
    # drivetrain
    ("automatic transmission", "automatic gearbox", "auto gearbox", "auto box", "auto trans", "auto transmission"),
    ("manual transmission", "manual gearbox", "manual box", "stick shift"),
    ("transmission", "gearbox", "gear box"),
    ("shift lever", "gear lever", "gear stick", "gearstick", "gear shifter"),
    ("selector lever", "auto shifter"),
    ("transfer case", "transfer box", "transfer gearbox", "t-case"),
    ("propeller shaft", "prop shaft", "propshaft", "tail shaft", "tailshaft", "cardan shaft"),
    ("drive shaft", "driveshaft"),
    ("axle shaft", "half shaft", "halfshaft", "half-shaft"),
    ("universal joint", "journal bearing", "uni joint", "u-joint", "u joint", "spider joint", "uj"),
    ("ring gear", "crown wheel"),
    ("operating cylinder", "slave cylinder"),
    ("differential", "diff"),
    ("free-running hub", "free running hub", "free wheeling hub", "freewheeling hub", "freewheel hub", "locking hub"),
    ("auto-lock free-running hub", "auto hub", "automatic hub", "auto locking hub", "automatic locking hub"),
    ("clutch cover", "pressure plate"),
    ("release bearing", "throw-out bearing", "throwout bearing", "thrust bearing", "thrust race"),
    ("clutch disc", "clutch plate", "friction plate"),
    # air conditioning
    ("auto a/c", "automatic a/c", "automatic ac", "automatic air con", "automatic aircon", "automatic air conditioning",
     "automatic air conditioner", "auto air con", "auto aircon"),
    ("air conditioner", "aircon", "air con", "air-con", "air conditioning", "a/c", "ac"),
    ("blower motor", "fan motor", "heater fan", "cabin fan", "ac fan", "blower fan"),
    ("refrigerant", "ac gas", "aircon gas", "freon"),
)


def plain(text: str) -> str:
    """Lower-case words with simple plurals removed, so "heated seats" finds "Heated seat"."""
    text = unicodedata.normalize("NFKC", text)   # the PDFs store "fi" and "fl" as one character
    words = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                    for w in words)


@lru_cache(maxsize=4)
def _manual_text(car: str) -> str:
    """Each chunk twice: as it is, and with words split over a line end ("cir- cuit") joined."""
    texts = all_texts(car)
    joined = [re.sub(r"(?<=[A-Za-z])-\s+(?=[a-z])", "", text) for text in texts]
    return " | ".join(f" {plain(text)} " for text in texts + joined)


def _times_used(name: str, car: str) -> int:
    phrase = plain(name)
    return _manual_text(car).count(f" {phrase} ") if phrase else 0


def words_in_manual(words: str, car: str) -> bool:
    """True if the manual uses these words, in this order, next to each other."""
    return _times_used(words, car) > 0


@lru_cache(maxsize=4)
def _swaps(car: str) -> tuple[re.Pattern | None, dict[str, str]]:
    """Owner's word -> this manual's word, for the words this manual never uses."""
    swaps: dict[str, str] = {}
    for group in NAMES:
        used = {name: _times_used(name, car) for name in group}
        best = max(group, key=used.__getitem__)
        if used[best]:
            for name in group:
                if not used[name]:
                    swaps.setdefault(name, best)
    if not swaps:
        return None, {}
    longest_first = sorted(swaps, key=len, reverse=True)
    names = "|".join(re.escape(name) for name in longest_first)
    return re.compile(rf"(?<![\w-])({names})(s?)(?![\w-])", re.IGNORECASE), swaps


def in_manual_words(question: str, car: str) -> str:
    """The question with everyday part names swapped for the ones this manual uses."""
    pattern, swaps = _swaps(car)
    if pattern is None:
        return question

    def swap(m: re.Match) -> str:       # a few odd letters match without case but lower() leaves them
        name = swaps.get(m.group(1).lower())
        return name + m.group(2).lower() if name else m.group()

    return pattern.sub(swap, question)
