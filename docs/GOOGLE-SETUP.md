# Connecting the web app to Google (one time, about 20 minutes)

You do **not** need an "API key" in the paid sense, and nothing here costs money. You make a
free Google Cloud project that tells Google: *"the website sambeltempoyak.github.io/rangnge
may ask people for permission to use files in their Drive."* Each person then signs in with
their own account and only grants access to the folder they pick.

You will end with three values to paste into `web/config.js` (or send to Claude):

| Value | Looks like | Secret? |
|---|---|---|
| Client ID | `1234567890-abc123.apps.googleusercontent.com` | No — it is meant to be public |
| API key | `AIzaSy…` | No — it only works from your website, once restricted (step 5) |
| Project number | `1234567890` | No |

Use your **sokola.org** account for all of this, so the app belongs to Sokola.

## 1. Make the project
1. Open <https://console.cloud.google.com/> and sign in with rezaarlianda@sokola.org.
2. Top bar → project picker → **New project**. Name: `Rangnge`. Create, then select it.
3. Home → **Dashboard**: note the **Project number** (value 3).

## 2. Switch on the two services the app uses
1. Menu → **APIs & Services → Library**.
2. Search **Google Drive API** → **Enable**.
3. Search **Google Picker API** → **Enable**.

## 3. The consent screen (what people see when they sign in)
1. Menu → **APIs & Services → OAuth consent screen** (it may be called **Google Auth Platform → Branding**).
2. App name `Rangnge`, support email your sokola address, logo optional (`web/icons/icon-512.png`).
3. **Audience: External.** This lets people outside Sokola sign in too, as you wanted.
   (Choosing *Internal* would allow only sokola.org accounts.)
4. Authorised domain: `github.io` (and later `sokola.org` if you use your own address).
5. **Data access / Scopes** → add: `.../auth/drive.file`, `openid`, `.../auth/userinfo.email`, `.../auth/userinfo.profile`.
   All four are "non-sensitive": `drive.file` only reaches files the app made or the person picked,
   so Google does **not** require a security audit.
6. **Test users**: add Berta's address and your own. While the app is in *Testing*, only test users
   can sign in (up to 100 people) — perfect for now.
7. Later, to let anyone sign in: **Publish app**. Google may ask for a short brand check
   (name, logo, privacy page). The privacy page is ready:
   `https://sambeltempoyak.github.io/rangnge/privacy.html` (paste it under **Branding → Privacy policy**).

## 4. The client ID (value 1)
1. **APIs & Services → Credentials → Create credentials → OAuth client ID**.
2. Application type: **Web application**. Name: `Rangnge web`.
3. **Authorised JavaScript origins** — add:
   - `https://sambeltempoyak.github.io`
   - `http://localhost:8000` (for testing on your laptop)
   - later: `https://rangnge.sokola.org` if you give it its own address
4. No redirect URIs are needed. Create → copy the **Client ID**.

## 5. The API key for the Picker (value 2)
1. **Credentials → Create credentials → API key** → copy it.
2. Click the key → **Edit**:
   - Application restrictions: **Websites** → add `https://sambeltempoyak.github.io/*` (and `http://localhost:8000/*`).
   - API restrictions: **Restrict key** → tick only **Google Picker API**.
3. Save. Now the key is useless anywhere except on your site.

## 6. Turn on the website (GitHub Pages)
1. <https://github.com/sambeltempoyak/rangnge/settings/pages>
2. **Source: GitHub Actions**. That's all; the workflow `Web app` publishes `web/` on every change.
3. The address will be `https://sambeltempoyak.github.io/rangnge/`.

## 7. Put the three values in
Either edit `web/config.js` on GitHub (pencil icon) or send the three values to Claude:

```js
googleClientId: "…apps.googleusercontent.com",
googleApiKey: "AIzaSy…",
googleAppId: "1234567890",          // the project NUMBER
```

## Optional: your own address, rangnge.sokola.org
1. In Squarespace (sokola.org DNS): add a **CNAME** record `rangnge` → `sambeltempoyak.github.io`.
2. GitHub → Settings → Pages → Custom domain: `rangnge.sokola.org`, tick **Enforce HTTPS**.
3. Add `https://rangnge.sokola.org` to the client ID's JavaScript origins and the API key's websites.

## 8. The engine's own sign-in (for Rangnge desktop on your laptop)
The engine fetches orders itself (no Google Drive for desktop needed). It signs in with
**rezaarlianda@sokola.org** (Ejak's choice, 28 Nov 2026; set in `web/config.js` → `engines`).

Keep in mind: the engine needs full Drive permission, so the key stored on the laptop (in Windows
Credential Manager) can open everything this account reaches, including Sokola's shared drives.
Keep the laptop locked; if it is ever lost, remove the key at <https://myaccount.google.com/permissions>
(Rangnge → Remove access). A separate free Gmail for the engine remains possible later: change
`engines` in `web/config.js` and connect again.

1. Consent screen → **Test users**: rezaarlianda@sokola.org must be on the list.
2. **Data access / Scopes**: add `.../auth/drive` (full Drive). Google marks it "restricted"; that is only
   a warning for the engine's own sign-in. Berta and other users never see it — the web app asks only
   for `drive.file`.
3. **Credentials → Create credentials → OAuth client ID → Desktop app**, name `Rangnge engine`.
   Copy the client ID and client secret (for desktop apps Google says the secret is not truly secret).
4. In Rangnge desktop → **Engine** → **Connect Google account** → paste both → a browser opens →
   sign in with **rezaarlianda@sokola.org** → allow. Google shows "Google hasn't verified this app" →
   *Advanced* → *Go to Rangnge (unsafe)*: expected, because it is your own app.
5. While the app is in *Testing*, Google ends this sign-in after 7 days: press Connect again then.
   Publishing the app later removes that limit.

Costs: none. The engine never creates files, so it uses none of the account's storage.

## What each person sees
"Rangnge wants to: see, edit, create and delete only the specific Google Drive files you use with
this app." That is the `drive.file` permission — narrow by design.
