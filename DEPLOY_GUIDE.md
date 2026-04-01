# VoiceCraft — Deploy on Render.com (FREE)

## Why Render instead of PythonAnywhere?
- No outbound network restrictions (edge-tts works perfectly)
- Free Docker support (ffmpeg included)
- Auto-deploy from GitHub
- HTTPS included
- Zero cost

---

## STEP 1: Push to GitHub

### If you don't have a GitHub repo yet:

1. Go to https://github.com → Sign in → Click **"New repository"**
2. Name it `voicecraft`, set to **Public**, click **Create**
3. On your Mac, open Terminal and run:

```bash
cd ~/Documents
mkdir voicecraft-render
```

4. Unzip the downloaded voicecraft-render.zip into that folder
5. Then run:

```bash
cd ~/Documents/voicecraft-render
git init
git add .
git commit -m "VoiceCraft initial commit"
git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/voicecraft.git
git push -u origin main
```

(Replace YOUR_USERNAME with your GitHub username)

---

## STEP 2: Deploy on Render

1. Go to **https://render.com** → Sign up (free) with GitHub
2. Click **"New +"** → **"Web Service"**
3. Connect your **voicecraft** GitHub repo
4. Render will auto-detect the Dockerfile. Set these:

   - **Name**: `voicecraft` (or anything you want)
   - **Region**: Pick closest to you (e.g., Singapore for India)
   - **Instance Type**: **Free**

5. Click **"Deploy Web Service"**
6. Wait 3-5 minutes for the build to finish
7. Your app is live at: `https://voicecraft-XXXX.onrender.com`

That's it! Done! 🎉

---

## IMPORTANT NOTES

### Free Tier Limits:
- App sleeps after 15 min of inactivity (wakes up in ~30 seconds on first visit)
- 750 hours/month free (more than enough for one app)
- Outbound network: UNRESTRICTED (edge-tts works!)
- Disk: ephemeral (files cleared on restart — that's fine, audio is temporary anyway)

### Auto-Deploy:
Every time you push to GitHub, Render automatically rebuilds and deploys.
Just do:
```bash
git add .
git commit -m "update"
git push
```

### Custom Domain (optional):
Free tier supports custom domains. In Render dashboard:
Settings → Custom Domains → Add your domain

### Monitoring:
- Render dashboard shows logs, CPU, memory in real time
- Click "Logs" in your service to debug any issues

---

## UPDATING THE APP

```bash
cd ~/Documents/voicecraft-render
# Make your changes...
git add .
git commit -m "describe your changes"
git push
```
Render auto-deploys in ~2 minutes.

---

## TROUBLESHOOTING

**Build fails:**
→ Check Render logs. Usually a typo in requirements.txt or Dockerfile.

**App shows "Service Unavailable":**
→ It's waking up from sleep. Wait 30 seconds and refresh.

**Audio generation fails:**
→ Check Render logs for the specific error. Most common: timeout on very long scripts.

**Want more performance?**
→ Render Starter plan ($7/month) gives always-on + more CPU. But free works fine for moderate use.
