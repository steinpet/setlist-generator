import requests
from bs4 import BeautifulSoup
import pandas as pd
import numpy as np
from datetime import datetime
import logging

def setup_logging():
    global LOGGER
    LOGGER = logging.getLogger("setlist_scraper")
    LOGGER.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    handler.setFormatter(formatter)
    if not LOGGER.hasHandlers():
        LOGGER.addHandler(handler)
    logging.getLogger("requests").setLevel(logging.WARNING)
    LOGGER.info("Logging is set up.")

def parse_show_details(soup):
    LOGGER.debug("Parsing show details from soup object.")
    tables = soup.find_all('table')
    show_table = None
    for t in tables:
        b_tags = t.find_all('b')
        if b_tags and b_tags[0].text.strip().count('/') == 2:
            show_table = t
            break
    if not show_table:
        LOGGER.warning("No show table found in the HTML.")
        return pd.DataFrame(), []

    td = show_table.find('td')
    if not td:
        LOGGER.warning("No <td> found in the show table.")
        return pd.DataFrame(), []

    b_tags = td.find_all('b')
    date = b_tags[0].text.strip() if len(b_tags) > 0 else ""
    venue_city = b_tags[1].text.strip() if len(b_tags) > 1 else ""
    venue, city = "", ""
    if ' - ' in venue_city:
        venue, city = [x.strip() for x in venue_city.split(' - ', 1)]

    setlist_rows = []
    for p in td.find_all('p'):
        b = p.find('b')
        if b:
            if 'Comments' in b.text:
                break
            if 'Set' in b.text or 'Encore' in b.text:
                set_name = b.text.strip(':')
                html_after_b = p.decode_contents().split('</b>')[1]
                song_lines = [s.strip() for s in BeautifulSoup(html_after_b, 'html.parser').stripped_strings if s.strip()]
                for song in song_lines:
                    setlist_rows.append({
                        'date': date,
                        'venue': venue,
                        'city': city,
                        'set': set_name,
                        'song': song
                    })

    band_members = []
    band_name = "Grateful Dead"
    for td2 in show_table.find_all('td'):
        if td2.find('b') and 'Band Configuration' in td2.text:
            for line in td2.stripped_strings:
                if 'Band Name' in line:
                    band_name = line.split(':', 1)[1].strip()
                if ':' in line and 'Band Name' not in line:
                    role, member = [x.strip() for x in line.split(':', 1)]
                    if role != 'Note':
                        band_members.append({'role': role, 'member': member, 'band_name': band_name})

    LOGGER.info(f"Parsed show details: date={date}, venue={venue}, city={city}, sets={len(setlist_rows)}, band_members={len(band_members)}")
    return pd.DataFrame(setlist_rows).drop_duplicates(), pd.DataFrame(band_members).drop_duplicates()

def get_show_data(show_id, session):
    headers = {
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10.12; rv:55.0) Gecko/20100101 Firefox/55.0'
    }
    url = f"https://www.setlists.net/?show_id={show_id}"
    LOGGER.info(f"Fetching data for show ID: {show_id}")
    try:
        r = session.get(url, headers=headers)
        r.raise_for_status()
    except requests.RequestException as e:
        LOGGER.error(f"HTTP error for show ID {show_id}: {e}")
        return pd.DataFrame(), []
    soup = BeautifulSoup(r.content, 'html.parser')
    LOGGER.debug(f"Parsing data for show ID: {show_id}")
    setlist_df, band_members = parse_show_details(soup)
    setlist_df['show_id'] = show_id
    band_members['show_id'] = show_id
    return setlist_df, band_members

def get_data():
    session = requests.Session()
    LOGGER.info("Starting data retrieval...")
    all_shows = []
    all_members = []
    for i in range(2400):
        if i % 500 == 0:
            LOGGER.info(f"Refreshing session at show ID {i}")
            session = requests.Session()
        try:
            show_df, band_members = get_show_data(i, session)
            if not show_df.empty:
                LOGGER.info(f"Show ID {i} data retrieved successfully with {len(show_df)} songs.")
                all_shows.append(show_df)
            if not band_members.empty:
                LOGGER.info(f"Show ID {i} band members retrieved successfully with {len(band_members)} members.")
                all_members.append(band_members)
            else:
                LOGGER.debug(f"No data found for show ID {i}.")
        except Exception as e:
            LOGGER.warning(f"Failed to retrieve or parse data for show ID: {i}; {e}")
            continue
    if all_shows:
        shows = pd.concat(all_shows, ignore_index=True)
        LOGGER.info(f"Total shows retrieved: {len(all_shows)}")
    else:
        LOGGER.warning("No shows were retrieved.")
        shows = pd.DataFrame()
    if all_members:
        members = pd.concat(all_members, ignore_index=True).drop_duplicates()
        LOGGER.info(f"Total unique band members retrieved: {len(members)}")
    else:
        LOGGER.warning("No band members were retrieved.")
        members = pd.DataFrame()
    return shows, members

def clean_data(shows):
    LOGGER.info("Cleaning data...")
    shows['date'].replace('', np.nan, inplace=True)
    shows.dropna(subset=['date'], inplace=True)
    shows['date'] = shows['date'].apply(lambda x: datetime.strptime(x, "%m/%d/%y"))
    shows['date'] = shows['date'].apply(
        lambda x: x - pd.DateOffset(years=100) if x > datetime.now() else x
    )
    shows['song'].replace('', 'No Setlist', inplace=True)
    shows['song'] = shows['song'].map(lambda x: x.lstrip())
    shows.reset_index(drop=True, inplace=True)
    shows.rename_axis('order', inplace=True)
    LOGGER.info("Data cleaning complete.")
    return shows

def main():
    setup_logging()
    LOGGER.info('Starting the web scraping process...')
    shows, members = get_data()
    if shows.empty:
        LOGGER.error("No show data was retrieved. Exiting.")
        return
    if members.empty:
        LOGGER.warning("No band member data was retrieved.")
    shows = clean_data(shows)
    LOGGER.info(f"Scraping and cleaning complete. Total records: {len(shows)}")
    LOGGER.info(f"Writing shows to file...")
    shows.to_csv('data/shows.csv', index=False)
    LOGGER.info(f"Writing band members to file...")
    members.to_csv('data/band_members.csv', index=False)
    LOGGER.info("Data written to files successfully.")
    LOGGER.info('Process completed.')

if __name__ == "__main__":
    main()