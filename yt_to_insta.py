import os
import time
import subprocess
import xml.etree.ElementTree as ET
import requests
import yt_dlp

# ==========================================
# 1. CONFIGURATION
# ==========================================
YOUTUBE_CHANNEL_URL = os.environ.get("YOUTUBE_CHANNEL_URL", "https://www.youtube.com/@MathonGoCoupons/shorts")
YT_COOKIES = os.environ.get("YT_COOKIES", "").strip()
IG_USER_ID = "".join(os.environ.get("IG_USER_ID", "").replace("IG_USER_ID:", "").split())
IG_ACCESS_TOKEN = "".join(os.environ.get("IG_ACCESS_TOKEN", "").replace("IG_ACCESS_TOKEN:", "").split())

HISTORY_FILE = "posted_videos.txt"
COOKIES_FILE = "cookies.txt"
WARP_PROXY = "socks5h://127.0.0.1:1080"

if YT_COOKIES:
    with open(COOKIES_FILE, "w", encoding="utf-8") as f:
        f.write(YT_COOKIES + "\n")
    print("🍪 Loaded YT_COOKIES for authenticated YouTube fallback!")

# ==========================================
# 2. FETCH EXACT TITLE & DESCRIPTION VIA OFFICIAL YOUTUBE XML FEED
# ==========================================
def get_posted_history():
    if not os.path.exists(HISTORY_FILE):
        return set()
    with open(HISTORY_FILE, "r", encoding="utf-8") as f:
        return set(line.strip() for line in f if line.strip())

def save_to_history(video_id):
    with open(HISTORY_FILE, "a", encoding="utf-8") as f:
        f.write(f"{video_id}\n")

def fetch_metadata_from_xml_feed(channel_id, video_id):
    if not channel_id:
        return "", ""
    try:
        url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
        r = requests.get(url, timeout=15)
        if r.status_code == 200:
            root = ET.fromstring(r.text)
            ns = {
                "atom": "http://www.w3.org/2005/Atom",
                "yt": "http://www.youtube.com/xml/schemas/2015",
                "media": "http://search.yahoo.com/mrss/"
            }
            for entry in root.findall("atom:entry", ns):
                vid_elem = entry.find("yt:videoId", ns)
                if vid_elem is not None and vid_elem.text == video_id:
                    title_elem = entry.find("atom:title", ns)
                    desc_elem = entry.find("media:group/media:description", ns)
                    return (
                        title_elem.text if title_elem is not None else "",
                        desc_elem.text if desc_elem is not None else ""
                    )
    except Exception as e:
        print(f"   ⚠️ XML Feed lookup note: {e}")
    return "", ""

# ==========================================
# 3. DOWNLOAD YOUTUBE SHORT & CONVERT TO STRICT IG REELS H.264 SPEC
# ==========================================
def normalize_for_instagram_reels(raw_mp4, ig_ready_mp4="ig_ready_reel.mp4"):
    """Converts video to strict Instagram Reels H.264 (avc1) + AAC + faststart spec to prevent Error 2207082"""
    print("   🎬 Converting video to strict Instagram Reels H.264 (avc1) format...")
    cmd = [
        "ffmpeg", "-y", "-i", raw_mp4,
        "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=30",
        "-c:v", "libx264", "-profile:v", "high", "-level", "4.1",
        "-pix_fmt", "yuv420p", "-b:v", "5000k", "-maxrate", "6000k", "-bufsize", "10000k",
        "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        ig_ready_mp4
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    print(f"   ✅ Instagram-compliant H.264 MP4 ready ({os.path.getsize(ig_ready_mp4) // 1024} KB)")
    return ig_ready_mp4

def is_warp_running():
    try:
        r = requests.get("https://www.cloudflare.com/cdn-cgi/trace", proxies={"http": WARP_PROXY, "https": WARP_PROXY}, timeout=5)
        return "warp=on" in r.text
    except Exception:
        return False

def download_with_multi_bypass(video_url, video_id, output_path):
    print(f"📥 Downloading YouTube Short: {video_id}...")
    
    # 1. Get Title cleanly via YouTube oEmbed API
    title, desc = f"YouTube Short {video_id}", "#shorts"
    try:
        oembed_url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
        oembed = requests.get(oembed_url, timeout=10).json()
        title = oembed.get("title", title)
    except Exception:
        pass

    # Ensure cookies.txt is written cleanly from YT_COOKIES env if not already on disk
    raw_cookies = os.environ.get("YT_COOKIES", "").strip()
    if raw_cookies and not os.path.exists("cookies.txt"):
        with open("cookies.txt", "w", encoding="utf-8") as cf:
            cf.write(raw_cookies + "\n")

    cookie_file = "cookies.txt" if os.path.exists("cookies.txt") and os.path.getsize("cookies.txt") > 100 else None

    strategies = [
        # Fast cookie-free attempt first (no mweb, so no PO-Token hang!)
        {"name": "1. Fast Cookie-Free Bypass (android_vr / tv_embedded)", "use_cookies": False, "clients": ["android_vr", "tv_embedded"]},
        # Authenticated Cookie attempts using your fresh YT_COOKIES!
        {"name": "2. Authenticated YT_COOKIES (tv / web)", "use_cookies": True, "clients": ["tv", "web"]},
        {"name": "3. Authenticated YT_COOKIES (web_creator / web_safari)", "use_cookies": True, "clients": ["web_creator", "web_safari"]},
    ]

    for strat in strategies:
        if strat["use_cookies"] and not cookie_file:
            continue
        print(f"   🔓 Trying {strat['name']}...")
        ydl_opts = {
            "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
            "outtmpl": output_path,
            "merge_output_format": "mp4",
            "quiet": False,
            "nocheckcertificate": True,
            "extractor_args": {"youtube": {"player_client": strat["clients"]}},
        }
        if strat["use_cookies"] and cookie_file:
            ydl_opts["cookiefile"] = cookie_file

        try:
            if os.path.exists(output_path):
                os.remove(output_path)
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(video_url, download=True)
                if info:
                    title = info.get("title") or title
                    desc = info.get("description") or desc
            if os.path.exists(output_path) and os.path.getsize(output_path) > 50000:
                print(f"   ✅ Downloaded successfully via {strat['name']}!")
                return title, desc
        except Exception as e:
            print(f"   ⚠️ {strat['name']} failed: {e}")

    # Final Fallback: External Stream Proxy APIs
    print("   🌐 Trying Strategy 4: External Stream Proxy APIs...")
    proxy_apis = [
        f"https://inv.tux.pizza/api/v1/videos/{video_id}",
        f"https://invidious.nerdvpn.de/api/v1/videos/{video_id}",
        f"https://invidious.privacyredirect.com/api/v1/videos/{video_id}"
    ]
    for api_url in proxy_apis:
        try:
            r = requests.get(api_url, timeout=15).json()
            title = r.get("title") or title
            desc = r.get("description") or desc
            for fmt in r.get("formatStreams", []):
                if "mp4" in fmt.get("container", "") and fmt.get("url"):
                    vid_bytes = requests.get(fmt["url"], timeout=30).content
                    if len(vid_bytes) > 50000:
                        with open(output_path, "wb") as f:
                            f.write(vid_bytes)
                        print("   ✅ Downloaded via External Stream Proxy!")
                        return title, desc
        except Exception:
            continue

    raise RuntimeError("❌ All download strategies failed.")
    
def fetch_latest_youtube_video():
    print(f"🔍 Checking YouTube channel for new uploads: {YOUTUBE_CHANNEL_URL}")
    posted_ids = get_posted_history()

    # Check channel tab WITHOUT cookies first so expired cookies don't trigger warnings
    flat_opts = {"extract_flat": True, "playlistend": 3, "quiet": True}
    if is_warp_running():
        flat_opts["proxy"] = WARP_PROXY

    with yt_dlp.YoutubeDL(flat_opts) as ydl:
        info = ydl.extract_info(YOUTUBE_CHANNEL_URL, download=False)
        entries = info.get("entries", [])
        channel_id = info.get("channel_id", "")

    if not entries:
        print("ℹ️ No videos found on this channel tab.")
        return None

    latest_entry = entries[0]
    video_id = latest_entry.get("id")
    playlist_title = latest_entry.get("title", "")

    if video_id in posted_ids:
        print(f"✅ Latest video ({video_id}) is already posted on Instagram. Nothing new to upload!")
        return None

    video_url = f"https://www.youtube.com/watch?v={video_id}"
    print(f"🆕 NEW YOUTUBE VIDEO DETECTED! ID: {video_id}")

    xml_title, xml_desc = fetch_metadata_from_xml_feed(channel_id, video_id)

    raw_mp4 = "raw_yt_short.mp4"
    dl_title, dl_desc = download_with_multi_bypass(video_url, video_id, raw_mp4)

    # Convert from YouTube AV1/VP9 to strict Instagram H.264 spec
    ig_ready_mp4 = normalize_for_instagram_reels(raw_mp4)

    final_title = xml_title or playlist_title or dl_title or "New Short #shorts"
    final_desc = xml_desc or dl_desc or final_title

    print(f"✅ Downloaded & Normalized: '{final_title}'")
    return {
        "id": video_id,
        "video_path": ig_ready_mp4,
        "title": final_title,
        "description": final_desc
    }

# ==========================================
# 4. STAGE VIDEO & UPLOAD TO INSTAGRAM REELS
# ==========================================
def get_temp_public_video_url(p):
    h = {"User-Agent": "Mozilla/5.0"}
    hosts = [
        ("litterbox", "https://litterbox.catbox.moe/resources/internals/api.php", {"reqtype": "fileupload", "time": "1h"}, "fileToUpload"),
        ("catbox", "https://catbox.moe/user/api.php", {"reqtype": "fileupload"}, "fileToUpload"),
    ]
    for n, u, d, k in hosts:
        try:
            with open(p, "rb") as f:
                r = requests.post(u, data=d, files={k: ("reel.mp4", f, "video/mp4")}, headers=h, timeout=60)
            if r.status_code == 200 and r.text.strip().startswith("http"):
                return r.text.strip()
            print(f"   ⚠️ {n} rejected ({r.status_code}): {r.text[:120]}")
        except Exception as e:
            print(f"   ⚠️ {n} error: {e}")

    with open(p, "rb") as f:
        r = requests.post("https://tmpfiles.org/api/v1/upload", files={"file": ("reel.mp4", f, "video/mp4")}, timeout=60).json()
    return r["data"]["url"].replace("tmpfiles.org/", "tmpfiles.org/dl/")


def create_resumable_container(base, ig_id, tok, cap, p):
    r = requests.post(
        f"{base}/{ig_id}/media",
        data={
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": cap,
            "share_to_feed": "true",
            "access_token": tok,
        },
        timeout=30,
    ).json()
    if "id" not in r or "uri" not in r:
        raise RuntimeError(f"Resumable init failed: {r}")

    sz = os.path.getsize(p)
    with open(p, "rb") as f:
        u = requests.post(
            r["uri"],
            headers={
                "Authorization": f"OAuth {tok}",
                "offset": "0",
                "file_size": str(sz),
                "Content-Type": "application/octet-stream",
            },
            data=f,
            timeout=180,
        )
    if u.status_code != 200:
        raise RuntimeError(f"Resumable upload failed ({u.status_code}): {u.text[:200]}")
    return r["id"]


def resolve_ig_account():
    if IG_ACCESS_TOKEN.startswith("IG"):
        return "https://graph.instagram.com/v21.0", IG_USER_ID, IG_ACCESS_TOKEN

    u = "https://graph.facebook.com/v21.0"
    try:
        r = requests.get(
            f"{u}/me/accounts",
            params={"fields": "id,name,access_token,instagram_business_account{id,username}", "access_token": IG_ACCESS_TOKEN},
            timeout=20,
        ).json()
        for p in r.get("data", []):
            a = p.get("instagram_business_account")
            if a and a.get("id"):
                print(f"   ✅ Connected to Instagram @{a.get('username')} (ID: {a['id']})")
                return u, a["id"], p.get("access_token", IG_ACCESS_TOKEN)
    except Exception:
        pass
    return u, IG_USER_ID, IG_ACCESS_TOKEN


def post_to_instagram_reels(v):
    print("📸 Uploading to Instagram Reels with same Title & Description...")
    if not IG_USER_ID or not IG_ACCESS_TOKEN:
        raise ValueError("❌ IG_USER_ID or IG_ACCESS_TOKEN is missing!")

    base, ig_id, tok = resolve_ig_account()
    cap = f"{v['title']}\n\n{v['description']}"[:2180]
    p = v["video_path"]

    for retry in range(1, 3):
        cid = None
        if "graph.facebook.com" in base and retry == 1:
            try:
                print("   🚀 Uploading directly to Meta via Resumable Upload...")
                cid = create_resumable_container(base, ig_id, tok, cap, p)
            except Exception as e:
                print(f"   ⚠️ Direct upload failed ({e}), falling back to public URL...")

        if not cid:
            print("   🌐 Generating public CDN link for Meta Graph API...")
            url = get_temp_public_video_url(p)
            print(f"   ✅ Public MP4 URL ready: {url}")
            r = requests.post(
                f"{base}/{ig_id}/media",
                data={
                    "media_type": "REELS",
                    "video_url": url,
                    "caption": cap,
                    "share_to_feed": "true",
                    "access_token": tok,
                },
                timeout=30,
            ).json()
            if "id" not in r:
                raise RuntimeError(f"❌ Instagram Container Error: {r}")
            cid = r["id"]

        print(f"   ⏳ Container created (ID: {cid}, Attempt {retry}). Waiting for Instagram processing...")
        ready = False
        for i in range(1, 31):
            time.sleep(10)
            s = requests.get(
                f"{base}/{cid}",
                params={"fields": "status_code,status", "access_token": tok},
                timeout=20,
            ).json()
            c = s.get("status_code", "")
            print(f"   🔄 Processing status ({i}/30): {c}")
            if c == "FINISHED":
                ready = True
                break
            if c in ("ERROR", "EXPIRED"):
                print(f"   ⚠️ Container processing error: {s}")
                break

        if ready:
            pub = requests.post(
                f"{base}/{ig_id}/media_publish",
                data={"creation_id": cid, "access_token": tok},
                timeout=30,
            ).json()
            if "id" in pub:
                print(f"🎉 SUCCESS! IG Media ID: {pub['id']}")
                return True
            raise RuntimeError(f"❌ Instagram Publish Failed: {pub}")

        print("   🔄 Container did not finish. Retrying...")
        time.sleep(5)

    raise RuntimeError("❌ Instagram failed to process the video after 2 attempts.")

if __name__ == "__main__":
    video_data = fetch_latest_youtube_video()
    if video_data:
        success = post_to_instagram_reels(video_data)
        if success:
            save_to_history(video_data["id"])
            print(f"📝 Saved {video_data['id']} to {HISTORY_FILE} so it won't be reposted again.")
