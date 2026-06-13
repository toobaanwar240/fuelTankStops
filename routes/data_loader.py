import os
import math
import requests
import pandas as pd
from rapidfuzz import process, fuzz
from django.conf import settings
from concurrent.futures import ThreadPoolExecutor, as_completed

CACHE_PATH = settings.BASE_DIR / 'data' / 'fuel_prices_geocoded.csv'
US_CITIES_URL = 'https://raw.githubusercontent.com/kelvins/US-Cities-Database/main/csv/us_cities.csv'
NOMINATIM_URL = 'https://nominatim.openstreetmap.org/search'
PHOTON_URL = 'https://photon.komoot.io/api/'


def load_fuel_data() -> pd.DataFrame:
    if CACHE_PATH.exists():
        return pd.read_csv(CACHE_PATH)

    print("[fuel_data] Cache not found. Building geocoded dataset")
    df = _build_geocoded_dataset()
    df.to_csv(CACHE_PATH, index=False)
    print(f"[fuel_data] Saved cache to {CACHE_PATH}")
    return df


def _load_fuel_csv() -> pd.DataFrame:
    df = pd.read_csv(settings.FUEL_DATA_CSV)
    df.columns = df.columns.str.strip().str.lower().str.replace(' ', '_')
    df = df.rename(columns={
        'opis_truckstop_id': 'truckstop_id',
        'truckstop_name':    'name',
        'retail_price':      'retail_price',
    })

    df['city']  = df['city'].str.strip().str.lower()
    df['state'] = df['state'].str.strip().str.upper()

    US_STATES = {
        'AL', 'AK', 'AZ', 'AR', 'CA', 'CO', 'CT', 'DE', 'FL', 'GA',
        'HI', 'ID', 'IL', 'IN', 'IA', 'KS', 'KY', 'LA', 'ME', 'MD',
        'MA', 'MI', 'MN', 'MS', 'MO', 'MT', 'NE', 'NV', 'NH', 'NJ',
        'NM', 'NY', 'NC', 'ND', 'OH', 'OK', 'OR', 'PA', 'RI', 'SC',
        'SD', 'TN', 'TX', 'UT', 'VT', 'VA', 'WA', 'WV', 'WI', 'WY'
    }
    df = df[df['state'].isin(US_STATES)]
    print(f"[fuel_data] US only rows: {len(df)}")

    df = df.dropna(subset=['retail_price'])
    df['retail_price'] = pd.to_numeric(df['retail_price'], errors='coerce')
    df = df.dropna(subset=['retail_price'])

    return df


# load US cities dataset
def _load_us_cities() -> pd.DataFrame:
    cities = pd.read_csv(US_CITIES_URL)
    cities.columns = cities.columns.str.strip().str.lower()

    cities = cities.rename(columns={
        'city':        'city',
        'state_code':  'state',
        'latitude':    'latitude',
        'longitude':   'longitude',
    })

    cities['city']  = cities['city'].str.strip().str.lower()
    cities['state'] = cities['state'].str.strip().str.upper()
    cities = cities.drop_duplicates(subset=['city', 'state'])

    return cities[['city', 'state', 'latitude', 'longitude']]


def _direct_join(fuel_df: pd.DataFrame, cities_df: pd.DataFrame):
    merged = fuel_df.merge(cities_df, on=['city', 'state'], how='left')
    matched   = merged.dropna(subset=['latitude', 'longitude'])
    unmatched = merged[merged['latitude'].isna()].drop(columns=['latitude', 'longitude'])
    print(f"[fuel_data] Direct join → matched: {len(matched)}, unmatched: {len(unmatched)}")
    return matched, unmatched


def _fuzzy_match(unmatched_df: pd.DataFrame, cities_df: pd.DataFrame) -> pd.DataFrame:
    if unmatched_df.empty:
        return unmatched_df

    cities_df['key'] = cities_df['city'] + '||' + cities_df['state']
    city_keys = cities_df['key'].tolist()
    city_lookup = cities_df.set_index('key')[['latitude', 'longitude']].to_dict('index')

    rows = []
    for _, row in unmatched_df.iterrows():
        query = f"{row['city']}||{row['state']}"

        state_keys = [k for k in city_keys if k.endswith(f"||{row['state']}")]
        if not state_keys:
            continue

        best_match, score, _ = process.extractOne(query, state_keys, scorer=fuzz.token_sort_ratio)

        if score >= 80:
            coords = city_lookup[best_match]
            row['latitude']  = coords['latitude']
            row['longitude'] = coords['longitude']
            rows.append(row)

    result = pd.DataFrame(rows)
    print(f"[fuel_data] Fuzzy match;recovered: {len(result)} rows")
    return result

def _geocode_single_photon(row):
    query = f"{row['city']}, {row['state']}, USA"
    try:
        resp = requests.get(
            PHOTON_URL,
            params={'q': query, 'limit': 1, 'lang': 'en'},
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'},
            timeout=5,
        )
        if resp.status_code == 200:
            features = resp.json().get('features', [])
            if features:
                coords = features[0]['geometry']['coordinates']
                row['longitude'] = coords[0]
                row['latitude']  = coords[1]
                return row
    except Exception:
        pass
    return None


def _geocode_stragglers(unmatched_df: pd.DataFrame, state_centers: dict) -> pd.DataFrame:
    if unmatched_df.empty:
        return pd.DataFrame()

    print(f"[fuel_data] Geocoding {len(unmatched_df)} stragglers via Photon...")
    rows = unmatched_df.to_dict('records')
    geocoded_rows = []
    failed_rows   = []

    with ThreadPoolExecutor(max_workers=10) as executor:
        futures = {executor.submit(_geocode_single_photon, row): row for row in rows}
        done = 0
        for future in as_completed(futures):
            result = future.result()
            done += 1
            if result is not None:
                geocoded_rows.append(result)
            else:
                failed_rows.append(futures[future])
            if done % 50 == 0:
                print(f"[fuel_data] Photon progress: {done}/{len(rows)}...")

    print(f"[fuel_data] Photon geocoded: {len(geocoded_rows)} rows")
    print(f"[fuel_data] Still unresolved: {len(failed_rows)} → state center fallback")

    # use dynamically calculated state centers as last resort
    fallback_rows = []
    for row in failed_rows:
        state = row.get('state', '')
        center = state_centers.get(state)
        if center:
            row['latitude']  = center['latitude']
            row['longitude'] = center['longitude']
            fallback_rows.append(row)

    print(f"[fuel_data] State center fallback: {len(fallback_rows)} rows")
    return pd.DataFrame(geocoded_rows + fallback_rows)

def _build_geocoded_dataset() -> pd.DataFrame:
    fuel_df   = _load_fuel_csv()
    cities_df = _load_us_cities()

    # build state centers dynamically from cities dataset
    state_centers = (
        cities_df.groupby('state')[['latitude', 'longitude']]
        .mean()
        .to_dict('index')
    )

    matched, unmatched = _direct_join(fuel_df, cities_df)
    fuzzy_matched      = _fuzzy_match(unmatched, cities_df)
    still_unmatched    = unmatched[~unmatched.index.isin(fuzzy_matched.index)]
    geocoded           = _geocode_stragglers(still_unmatched, state_centers)

    final = pd.concat([matched, fuzzy_matched, geocoded], ignore_index=True)
    final = final.dropna(subset=['latitude', 'longitude'])

    print(f"[fuel_data] Final dataset: {len(final)} rows with coordinates")
    return final

FUEL_DF = load_fuel_data()