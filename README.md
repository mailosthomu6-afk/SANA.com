# SANA – South African National Awards

A mobile-friendly Flask website for SANA's online, certificate-only awards edition.

## Features
- Applicant account registration and login
- Nomination form with full name, email, WhatsApp/phone, province/town, biography, achievements, category selection, photo upload, typed electronic signature and consent
- Admin dashboard with individual category approval/rejection and notes
- Each accepted category is automatically published as a nominee
- Automatically composed SANA nominee poster available for download from the applicant account
- Public nominee voting page (login required to vote; one vote per account per nominee)
- Admin winner selection and PDF certificate generation
- Optional automatic certificate email using SMTP settings
- Admin-managed gallery, About page, category listing and scrolling awards announcements
- Supplied SANA logo and the original SANA categories poster
- Responsive dark awards theme using the artwork's South African flag colours

## Official dates shown on the website
- Registration: 02 December 2026 – 10 January 2027
- Voting: 18 January 2027 – 03 March 2027
- This is an online awards event and a certificate-only edition.
- Winners receive PDF certificates by email when SMTP is configured.
- Physical trophies will be issued at the next event.

## Run locally or on Pydroid 3
1. Extract the ZIP.
2. Install packages: `pip install -r requirements.txt`
3. Run: `python app.py`
4. Open `http://127.0.0.1:5000`.

## Deploy to Render
1. Upload the contents of the `SANA_Awards_Website` folder to a GitHub repository (the `app.py`, `requirements.txt`, `runtime.txt` and `render.yaml` files must be at the repository root).
2. In Render, create a Blueprint from the repository, or create a Python web service.
3. Build command: `pip install -r requirements.txt`
4. Start command: `gunicorn app:app`
5. Set environment variables:
   - `SECRET_KEY`: a long, random secret value
   - `ADMIN_EMAIL`: your own admin email address
   - `ADMIN_PASSWORD`: a strong unique password
6. Deploy and test the admin login, application form, image upload, approval, poster download and voting flow.

The project pins Python 3.13.4 in `runtime.txt` to avoid the Python 3.14/Pillow build issue seen in the previous Render log.

## Default local administrator (local testing only)
- Email: `admin@sana.local`
- Password: `ChangeMe123!`

Set your own `ADMIN_EMAIL` and `ADMIN_PASSWORD` in Render before public launch. The initial admin account is created when the database is first initialized. If the database already exists, changing those environment variables does not automatically change the existing admin user's login.

## Automatic certificate email
Configure these Render environment variables to email the winner's PDF certificate:
- `SMTP_HOST`
- `SMTP_PORT` (usually `587`)
- `SMTP_USER`
- `SMTP_PASSWORD`
- `SMTP_FROM` (optional; defaults to SMTP_USER)

If SMTP is not configured, the website still creates the PDF certificate and the winner can download it after logging in.

## Important production notes
- The website is functional as a deployable starter, but Render's standard ephemeral filesystem can lose SQLite data and uploaded photos when an instance is replaced or restarted. Before accepting real applications or votes, configure persistent storage for both the database and uploads, or move to managed PostgreSQL plus durable object storage.
- Add a privacy notice and retention policy, confirm photo permissions, and test email delivery before public launch.
- Voting currently allows one vote per user account for each nominee. It is not a one-vote-per-person identity-verification system; use additional anti-fraud measures if required.
