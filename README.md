# Bony Polymers — Cloud AI Enquiry Prototype v1

## Files to upload to GitHub
- `app.py`
- `requirements.txt`
- `.gitignore`
- `README.md`

Do not upload a real API key. `.streamlit/secrets.toml.example` is only a template.

## Gemini secret
In Streamlit Community Cloud > app settings > Secrets, add:

```toml
GEMINI_API_KEY = "YOUR_REAL_GEMINI_API_KEY"
```

Never commit the key to GitHub or share it in chat.

## Deploy
1. Sign in at https://share.streamlit.io/ using GitHub.
2. Authorize Streamlit to access your repository. For a private repository, grant private-repository access in Streamlit Linked accounts.
3. Click Create app and select your repository, branch `main`, and entrypoint `app.py`.
4. In Advanced settings > Secrets, paste the TOML secret above.
5. Deploy.

## Model
The app defaults to `gemini-3.8-flash`. If it is unavailable to your API key, select a currently available model in Google AI Studio and change the model name in the app sidebar.

## Scope and limitations
This first cloud version demonstrates enquiry extraction, potential missing-information,
ambiguity and conflict flags, clarification questions, and employee review.

Reviewed records are held in Streamlit session state only and are not persistent.
Supabase storage and Make automation are planned for subsequent phases.

Use fictional or anonymised enquiries only. Review Google's current Gemini API terms
and free-tier data-use conditions before using any real business information.
No technical feasibility, material selection, quality approval, or quotation decision
is automated.
