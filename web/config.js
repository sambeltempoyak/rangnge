// Rangnge web app settings. Nothing here is secret: a Google *client ID* and a browser
// *API key* are meant to be public; they only work from the web addresses you allow in
// Google Cloud (see docs/GOOGLE-SETUP.md). Never put an OpenAI key or a password here.
window.RANGNGE_CONFIG = {
  googleClientId: "",          // e.g. "1234567890-abc...apps.googleusercontent.com"
  googleApiKey: "",            // browser key restricted to the Google Picker API + this site
  googleAppId: "",             // the Cloud project NUMBER (needed by the Picker)
  // Laptops that transcribe for others ("engine mode" in Rangnge desktop).
  // The email is the Google account whose Google Drive for desktop runs on that laptop.
  engines: [
    { name: "laptop Ejak", email: "rezaarlianda@sokola.org" },
  ],
};
