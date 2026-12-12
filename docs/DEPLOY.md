# Put the dashboard online (free), and keep it current

The app is built to run itself: on first load it pulls live Boston 311 and weather and runs `dbt build`, and
it rebuilds when the data is more than 12 hours old (or when you click **Refresh data now** in the sidebar).
So once it is hosted, it stays current on its own.

## Host it on Streamlit Community Cloud (free)

This is the one part that has to be you: it needs your GitHub sign-in and an authorization, which I can't do
for you. Steps:

1. Go to https://share.streamlit.io and **sign in with GitHub**. Authorize Streamlit when prompted. To deploy
   a private repo, grant it access to your repositories.
2. Click **Create app** → **Deploy a public/private app from a repo**.
3. Fill in:
   - Repository: `amanda-nathan/boston-311-pulse`
   - Branch: `main`
   - Main file path: `dashboard/app.py`
4. Click **Deploy**. It installs `requirements.txt`, then the first load builds the warehouse from live data
   (about a minute). After that it is fast and cached.

That is it. The public URL it gives you is shareable.

## Good to know

- **Self-refresh:** the app rebuilds when data is older than 12 hours. Change the window in
  `pulse_pipeline/refresh.py` (`ttl_hours`), or force it with the sidebar button.
- **Idle sleep:** free Community Cloud apps sleep after a period of no visitors and wake on the next visit
  (the wake can take a few seconds, plus a rebuild if the data went stale).
- **No secrets needed:** everything runs on public data with no API key.
- **How the assistant understands questions on Community Cloud:** the free local model (Ollama) only runs on your
  own machine, so in the cloud the assistant uses **keyword matching by default** (free, handles the common
  phrasings and declines the rest). To get full free-form understanding in the cloud, add `ANTHROPIC_API_KEY`
  in the app's **Settings → Secrets**, and it will route questions through Claude (a fraction of a cent each).
  Either way, every number still comes from the tested dbt marts, so the model can't invent one.
- **Resources:** building ~190k rows with DuckDB + dbt fits comfortably in the free tier.
