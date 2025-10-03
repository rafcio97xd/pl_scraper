#!/usr/bin/env python3
# FBref fouls scraper (Match Report URLs) with Cloudflare bypass (cloudscraper).
# Usage:
#   python pl_fbref_fouls_scraper.py
# Output:
#   fouls_from_urls.xlsx  (in the same folder)

import time
import random
from typing import List, Dict, Any, Tuple

import pandas as pd
from bs4 import BeautifulSoup, Comment

# --- TRY CLOUDSCRAPER FIRST, FALL BACK TO REQUESTS ---
try:
    import cloudscraper
    _CLOUDSCRAPER_AVAILABLE = True
except Exception:
    _CLOUDSCRAPER_AVAILABLE = False

import requests

# =======================================================
# REALNE LINKI "Match Report" (możesz dodać kolejne)
MATCH_URLS = [
    "https://fbref.com/en/matches/3e1efad4/Arsenal-Manchester-United-2024-09-01",
    "https://fbref.com/en/matches/5a94a31d/Chelsea-Liverpool-2024-08-13",
    "https://fbref.com/en/matches/9f72f2d5/Manchester-City-Newcastle-United-2024-08-19",
]
# =======================================================

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 13_6) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.4 Safari/605.1.15",
]

def expand_commented_tables(soup: BeautifulSoup) -> BeautifulSoup:
    for comment in soup.find_all(string=lambda text: isinstance(text, Comment)):
        text = str(comment)
        if "<table" in text:
            try:
                frag = BeautifulSoup(text, "lxml")
                comment.replace_with(frag)
            except Exception:
                pass
    return soup

def make_session():
    if _CLOUDSCRAPER_AVAILABLE:
        s = cloudscraper.create_scraper(
            browser={"browser": "chrome", "platform": "windows", "mobile": False}
        )
    else:
        s = requests.Session()
    s.headers.update({
        "User-Agent": random.choice(USER_AGENTS),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9,pl;q=0.8",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Referer": "https://fbref.com/en/",
    })
    return s

def fetch_html(s, url: str, sleep: float = 3.0, timeout: Tuple[int,int] = (12, 90), retries: int = 3) -> BeautifulSoup:
    last_exc = None
    for _ in range(retries):
        try:
            s.headers["User-Agent"] = random.choice(USER_AGENTS)
            s.headers["Referer"] = "https://fbref.com/"
            resp = s.get(url, timeout=timeout)
            if getattr(resp, "status_code", 200) in (403, 429) or 500 <= resp.status_code < 600:
                time.sleep(sleep)
                continue
            resp.raise_for_status()
            time.sleep(sleep)
            soup = BeautifulSoup(resp.text, "lxml")
            return expand_commented_tables(soup)
        except Exception as e:
            last_exc = e
            time.sleep(sleep + 1.0)
    if last_exc:
        raise last_exc
    raise requests.HTTPError(f"Failed to fetch {url}")

def extract_match_meta(soup: BeautifulSoup) -> Dict[str, Any]:
    meta = {"date": None, "home_team": None, "away_team": None}
    sb = soup.select_one("div.scorebox")
    if sb:
        teams = sb.select("strong a")
        if len(teams) >= 2:
            meta["home_team"] = teams[0].get_text(strip=True)
            meta["away_team"] = teams[1].get_text(strip=True)
    for div in soup.select("div.scorebox_meta div"):
        txt = div.get_text(" ", strip=True)
        if "Date:" in txt:
            meta["date"] = txt.split("Date:", 1)[1].strip()
    return meta

def extract_fouls_from_match(soup: BeautifulSoup) -> Dict[str, Any]:
    data = {"fouls_home": None, "fouls_away": None, "referee": None, "venue": None}
    team_stats_table = None
    for h in soup.find_all(["h2","h3"]):
        if "Team Stats" in h.get_text():
            nxt = h.find_next("table")
            if nxt:
                team_stats_table = nxt
                break
    if not team_stats_table:
        team_stats_table = soup.find("table", id="team_stats")
    if team_stats_table:
        for tr in team_stats_table.select("tbody tr"):
            label = tr.find("th")
            if not label:
                continue
            lab = label.get_text(" ", strip=True).lower()
            if "foul" in lab or "fouls" in lab:
                tds = tr.find_all("td")
                if len(tds) >= 2:
                    try:
                        data["fouls_home"] = int(tds[0].get_text(strip=True))
                        data["fouls_away"] = int(tds[1].get_text(strip=True))
                    except ValueError:
                        pass
                break
    for div in soup.select("div.scorebox_meta div"):
        txt = div.get_text(" ", strip=True)
        if "Referee:" in txt:
            data["referee"] = txt.split("Referee:", 1)[1].strip()
        if "Venue:" in txt:
            data["venue"] = txt.split("Venue:", 1)[1].strip()
    return data

def main():
    if not MATCH_URLS:
        print("⚠️ MATCH_URLS jest puste – dodaj linki 'Match Report' z FBref na górze pliku.")
        return

    s = make_session()
    rows = []
    for url in MATCH_URLS:
        try:
            print(f"[GET] {url}")
            soup = fetch_html(s, url, sleep=3.0)
            base = extract_match_meta(soup)
            extra = extract_fouls_from_match(soup)
            row = {
                "date": base.get("date"),
                "home_team": base.get("home_team"),
                "away_team": base.get("away_team"),
                "referee": extra.get("referee"),
                "venue": extra.get("venue"),
                "fouls_home": extra.get("fouls_home"),
                "fouls_away": extra.get("fouls_away"),
                "fouls_total": (extra.get("fouls_home") or 0) + (extra.get("fouls_away") or 0),
                "source_url": url,
            }
            print("  ->", row["home_team"], row["away_team"], "| fouls:", row["fouls_home"], "+", row["fouls_away"])
            rows.append(row)
        except Exception as e:
            print("HTTP/NET error:", e)

    if not rows:
        print("Brak danych – spróbuj ponownie za kilka minut, albo zwiększ pauzę (sleep) do 4.0.")
        return

    df = pd.DataFrame(rows)
    out = "fouls_from_urls.xlsx"
    df.to_excel(out, index=False)
    print(f"✅ Zapisano {len(df)} meczów do {out}")

if __name__ == "__main__":
    main()
