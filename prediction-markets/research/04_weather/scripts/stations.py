"""Station metadata: Kalshi series city -> NWS CLI station (ICAO), coordinates, LST UTC offset."""
# lat/lon of the ASOS sites (approx, from NWS/IEM station tables); std_off = local standard time offset (h)
STATIONS = {
    "NYC": dict(icao="KNYC", lat=40.7789, lon=-73.9692, std_off=-5),
    "LAX": dict(icao="KLAX", lat=33.9382, lon=-118.3866, std_off=-8),
    "MIA": dict(icao="KMIA", lat=25.7881, lon=-80.3169, std_off=-5),
    "CHI": dict(icao="KMDW", lat=41.7860, lon=-87.7524, std_off=-6),
    "SFO": dict(icao="KSFO", lat=37.6197, lon=-122.3647, std_off=-8),
    "AUS": dict(icao="KAUS", lat=30.1945, lon=-97.6699, std_off=-6),
    "PHL": dict(icao="KPHL", lat=39.8733, lon=-75.2268, std_off=-5),
    "DEN": dict(icao="KDEN", lat=39.8466, lon=-104.6562, std_off=-7),
    "PHX": dict(icao="KPHX", lat=33.4277, lon=-112.0038, std_off=-7),
    "DFW": dict(icao="KDFW", lat=32.8974, lon=-97.0220, std_off=-6),
    "SEA": dict(icao="KSEA", lat=47.4447, lon=-122.3144, std_off=-8),
    "MSP": dict(icao="KMSP", lat=44.8831, lon=-93.2289, std_off=-6),
    "HOU": dict(icao="KHOU", lat=29.6375, lon=-95.2825, std_off=-6),
    "BOS": dict(icao="KBOS", lat=42.3606, lon=-71.0097, std_off=-5),
    "DCA": dict(icao="KDCA", lat=38.8483, lon=-77.0341, std_off=-5),
    "SAT": dict(icao="KSAT", lat=29.5443, lon=-98.4839, std_off=-6),
    "MSY": dict(icao="KMSY", lat=29.9934, lon=-90.2580, std_off=-6),
    "SDF": dict(icao="KSDF", lat=38.1811, lon=-85.7392, std_off=-5),
    "SAN": dict(icao="KSAN", lat=32.7336, lon=-117.1831, std_off=-8),
    "TTN": dict(icao="KTTN", lat=40.2767, lon=-74.8134, std_off=-5),
}
SERIES_CITY = {
    "KXHIGHNY": "NYC", "KXHIGHLAX": "LAX", "KXHIGHMIA": "MIA", "KXHIGHCHI": "CHI", "KXHIGHTSFO": "SFO",
    "KXHIGHAUS": "AUS", "KXHIGHPHIL": "PHL", "KXHIGHDEN": "DEN", "KXHIGHTPHX": "PHX", "KXHIGHTDAL": "DFW",
    "KXHIGHTSEA": "SEA", "KXHIGHTMIN": "MSP", "KXHIGHTHOU": "HOU", "KXHIGHTBOS": "BOS", "KXHIGHTDC": "DCA",
    "KXHIGHTSATX": "SAT", "KXHIGHTNOLA": "MSY", "KXHIGHTSDF": "SDF", "KXHIGHTSAN": "SAN", "KXHIGHTTTN": "TTN",
    "KXLOWTNYC": "NYC", "KXLOWTDEN": "DEN", "KXLOWTAUS": "AUS", "KXLOWTMIA": "MIA", "KXLOWTCHI": "CHI",
    "KXLOWTPHIL": "PHL", "KXLOWTPHX": "PHX", "KXLOWTDAL": "DFW", "KXLOWTMIN": "MSP", "KXLOWTDC": "DCA",
    "KXLOWTHOU": "HOU", "KXLOWTSFO": "SFO", "KXLOWTNOLA": "MSY", "KXLOWTSEA": "SEA", "KXLOWTSDF": "SDF",
    "KXLOWTSAN": "SAN", "KXLOWTBOS": "BOS", "KXLOWTSATX": "SAT", "KXLOWTTTN": "TTN",
}
