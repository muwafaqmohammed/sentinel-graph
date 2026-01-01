import time
import json
import random
import os
from datetime import datetime, timezone
from playwright.sync_api import sync_playwright
import config
from db_client import SentinelDB

# --- CONFIGURATION ---
SEARCH_QUERY = config.DEFAULT_SEARCH_QUERY
SESSION_DIR = config.SESSION_DIR
LOOP_INTERVAL_SECONDS = 60  # Check every 60 seconds

def run_simple_scraper_once():
    print(f"[*] SentinelGraph Micro Scout (Pulse Check)...")
    
    # Initialize DB Connection
    try:
        db = SentinelDB()
    except Exception as e:
        print(f"[ERROR] DB Init Failed: {e}")
        return

    with sync_playwright() as p:
        # 1. Launch Browser (Using existing session)
        context = p.chromium.launch_persistent_context(
            user_data_dir=SESSION_DIR,
            headless=False,
            slow_mo=100,
            viewport={'width': 1280, 'height': 800},
            args=["--disable-blink-features=AutomationControlled", "--disable-infobars"]
        )
        
        page = context.pages[0] if context.pages else context.new_page()

        # 2. Turbo Mode (block images, fonts, media)
        page.route("**/*", lambda r: r.abort() if r.request.resource_type in ["image", "media", "font"] else r.continue_())

        # 3. Go directly to search (session managed by setup_session.py)
        print(f"[*] Streaming: '{SEARCH_QUERY}'")
        page.goto(f"https://x.com/search?q={SEARCH_QUERY}&src=typed_query&f=live")
        
        try:
            page.wait_for_selector("article", timeout=15000)
        except:
            print("[WARN] No results found.")
            context.close()
            return

        # Scroll once (micro scroll)
        page.mouse.wheel(0, 2000)
        time.sleep(2)
        
        tweets = page.query_selector_all("article[data-testid='tweet']")

        # Extract
        count_new = 0
        extracted_sparks = []
        # Increased batch slightly to capture more potential data
        for tweet in tweets[:15]: 
            try:
                # --- Extract Timestamp & ID First to check Dupe ---
                tweet_id = f"gen_{random.randint(1000,9999)}"
                absolute_timestamp = None
                
                time_el = tweet.query_selector("time")
                if time_el:
                    link = tweet.query_selector("a[href*='/status/']")
                    if link:
                        url = link.get_attribute("href")
                        tweet_id = url.split("/status/")[-1]
                        absolute_timestamp = time_el.get_attribute("datetime")

                # --- DUPLICATE CHECK ---
                if db.is_duplicate(tweet_id):
                    continue

                # --- Extract Rest ---
                text_el = tweet.query_selector("div[data-testid='tweetText']")
                if not text_el: continue
                text = text_el.inner_text()

                user_el = tweet.query_selector("div[data-testid='User-Name']")
                user_text = user_el.inner_text().split('\n')
                handle = user_text[1] if len(user_text) > 1 else "Unknown"

                relative_timestamp = time_el.inner_text() if time_el else "Unknown"

                # --- COLLECT FOR BATCH SAVE ---
                spark = {
                    "tweet_id": tweet_id,
                    "handle": handle,
                    "text_raw": text,
                    "timestamp_relative": relative_timestamp,
                    "timestamp_absolute": absolute_timestamp or datetime.now(timezone.utc).isoformat()
                }

                # db.push_to_stream(spark) # DEPRECATED: Direct Push
                extracted_sparks.append(spark)
                print(f"   -> [EXTRACTED]: {handle} ({tweet_id})")
                count_new += 1

            except Exception as e:
                # print(f"Error parsing tweet: {e}")
                continue
        
        # --- BATCH SAVE TO JSON ---
        if extracted_sparks:
            timestamp_str = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"micro_{timestamp_str}.json"
            save_dir = os.path.join("data", "raw_json")
            if not os.path.exists(save_dir):
                os.makedirs(save_dir)
            
            filepath = os.path.join(save_dir, filename)
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(extracted_sparks, f, indent=2)
            
            print(f"[OK] Saved {len(extracted_sparks)} tweets to {filepath}")
        else:
            print("[OK] Pass Complete. No new tweets to save.")

        context.close()


def run_continuous_scraper():
    print("--------------------------------------------------")
    print("   SENTINEL GRAPH - AUTOMATED SCOUT ONLINE")
    print("--------------------------------------------------")
    print(f"[*] Target: {SEARCH_QUERY}")
    print(f"[*] Interval: {LOOP_INTERVAL_SECONDS}s")
    print("--------------------------------------------------")

    while True:
        try:
            run_simple_scraper_once()
        except Exception as e:
            print(f"[CRITICAL ERROR] Scraper crashed: {e}")
        
        print(f"[*] Sleeping for {LOOP_INTERVAL_SECONDS} seconds...")
        time.sleep(LOOP_INTERVAL_SECONDS)

if __name__ == "__main__":
    run_continuous_scraper()