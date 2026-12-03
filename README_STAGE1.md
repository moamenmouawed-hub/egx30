# EGX 30 Analyzer - Stage 1 (Data Center)

Upload to GitHub (keep these folder names):
- egx30_app.py            (replaces your file)
- requirements.txt        (replaces your file)
- supabase_schema.sql     (run once in the Supabase SQL editor)
- .gitignore
- .streamlit/secrets.toml.example   (copy values into Streamlit Cloud > Settings > Secrets; never commit real keys)
- datacenter/__init__.py, schema.py, validate.py, stores.py, service.py, adapter_to_model.py, ui.py
- tests/test_datacenter.py, tests/smoke_ui.py   (optional)

Setup: create a free Supabase project, run supabase_schema.sql, then add the secrets (service_role key + editor password).
Without Supabase the app uses temporary local storage and shows a warning.
