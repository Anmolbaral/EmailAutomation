# Deploying to Render

## Prerequisites

1. **Render Account**: Sign up at [render.com](https://render.com)
2. **GitHub Repository**: Push your code to GitHub (or GitLab/Bitbucket)
3. **Supabase Database**: Already set up with tables (run `scripts/schema.sql`)

## Step-by-Step Deployment

### 1. Push Code to GitHub

```bash
git init
git add .
git commit -m "Initial commit"
git remote add origin <your-github-repo-url>
git push -u origin main
```

**Important**: Make sure `.env` is in `.gitignore` (already included) — never commit secrets!

### 2. Create Render Web Service

1. Go to [Render Dashboard](https://dashboard.render.com)
2. Click **"New +"** → **"Web Service"**
3. Connect your GitHub repository
4. Select your repository

### 3. Configure Service Settings

- **Name**: `email-triage` (or your choice)
- **Environment**: `Python 3`
- **Region**: Choose closest to you
- **Branch**: `main` (or your default branch)
- **Root Directory**: Leave empty (root)
- **Build Command**: `pip install -r requirements.txt`
- **Start Command**: `python -m src.main`

### 4. Set Environment Variables

In Render Dashboard → Your Service → **Environment** tab, add:

**Required:**
- `PYTHON_VERSION` = `3.11.0`
- `SUPABASE_URL` = `https://rwmegjfrzfmtzrfirrzc.supabase.co`
- `SUPABASE_ANON_KEY` = (your Supabase anon key)
- `OPENAI_API_KEY` = (your OpenAI API key)

**Gmail Accounts** (add all you have):
- `GMAIL_ADDRESS1` = `anmolb2021@gmail.com`
- `GMAIL_APP_PASSWORD1` = `rsbp myij sbqo verf`
- `GMAIL_ADDRESS2` = `anamolbaral29@gmail.com`
- `GMAIL_APP_PASSWORD2` = `jdko nzzm ewfb votx`
- `GMAIL_ADDRESS3` = `anamolbaruwal01@gmail.com`
- `GMAIL_APP_PASSWORD3` = `puqz rywz cmpj bmvc`

**Note**: Render will auto-generate a `PORT` variable — don't set it manually.

### 5. Deploy

Click **"Create Web Service"**. Render will:
1. Clone your repo
2. Install dependencies from `requirements.txt`
3. Start the service with `python -m src.main`

### 6. Verify Deployment

Once deployed:
- **API**: Visit `https://your-service-name.onrender.com/api/emails` (should return JSON)
- **PWA**: Visit `https://your-service-name.onrender.com/` (should show the inbox UI)
- **Logs**: Check Render Dashboard → Logs tab for startup messages

You should see logs like:
```
Email Agent starting …
IMAP connected and INBOX selected
INFO:     Started server process
INFO:     Uvicorn running on http://0.0.0.0:PORT
```

## Adding More Gmail Accounts

Just add more environment variables in Render:
- `GMAIL_ADDRESS4` + `GMAIL_APP_PASSWORD4`
- `GMAIL_ADDRESS5` + `GMAIL_APP_PASSWORD5`
- etc.

Then **restart the service** (Render → Manual Deploy → Clear build cache & deploy).

## Troubleshooting

### Service Crashes on Startup
- Check logs for missing environment variables
- Verify all `GMAIL_ADDRESS{N}` have matching `GMAIL_APP_PASSWORD{N}`
- Ensure Supabase tables exist (run `scripts/schema.sql`)

### IMAP Connection Fails
- Verify Gmail App Passwords are correct (no spaces in Render env vars)
- Check Render logs for IMAP errors
- Ensure Gmail accounts have "Less secure app access" enabled (or use App Passwords)

### Port Already in Use
- Render sets `PORT` automatically — don't override it
- The code reads `PORT` from environment (fixed in latest version)

### Database Errors
- Run `scripts/schema.sql` in Supabase SQL Editor
- Verify `SUPABASE_URL` and `SUPABASE_ANON_KEY` are correct
- Check Supabase RLS policies allow anon access

## Cost Estimate

Render Free Tier:
- **512 MB RAM** — sufficient for 3-5 IMAP connections
- **0.1 CPU** — enough for async email processing
- **Sleeps after 15 min inactivity** — not ideal for 24/7 email monitoring

Render Starter ($7/month):
- **512 MB RAM**
- **0.5 CPU**
- **Always on** — perfect for 24/7 email agent

Recommendation: Start with Free Tier to test, upgrade to Starter for production.

## Security Notes

- ✅ `.env` is gitignored — secrets never committed
- ✅ Environment variables in Render are encrypted at rest
- ✅ Supabase RLS policies restrict database access
- ⚠️ Gmail App Passwords are stored in Render env vars — use strong passwords
- ⚠️ Consider rotating App Passwords periodically
