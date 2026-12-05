import os, io, sqlite3, secrets, smtplib
from pathlib import Path
from datetime import datetime, date
from email.message import EmailMessage
from functools import wraps

from flask import Flask, render_template_string, request, redirect, url_for, session, flash, send_file, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parent
DB_FILE = ROOT / "sana.db"
UPLOADS = ROOT / "static" / "uploads"
ASSETS = ROOT / "static" / "assets"
UPLOADS.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "CHANGE-ME-BEFORE-PUBLIC-LAUNCH")
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

REG_START, REG_END = date(2026, 12, 2), date(2027, 1, 10)
VOTE_START, VOTE_END = date(2027, 1, 18), date(2027, 3, 3)

CATEGORIES = [
    "Best Artist (Music)", "Best DJ", "Best Dancer", "Best Comedian",
    "Best Entertainer (TV & Film)", "Best Newcomer", "Best Radio Personality",
    "Best TV Personality", "Best Visual Artist", "Best Fashion Designer",
    "Best Chef", "Best Community Leader", "Best Business of the Year",
    "Lifetime Achievement Award", "People's Choice Award"
]

def connect():
    c = sqlite3.connect(DB_FILE)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c

def init_db():
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
          phone TEXT NOT NULL, password TEXT NOT NULL, admin INTEGER DEFAULT 0,
          created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS applications(
          id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
          stage TEXT, province TEXT, bio TEXT, achievements TEXT,
          photo TEXT NOT NULL, status TEXT DEFAULT 'Pending', note TEXT, signature TEXT,
          created TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS app_categories(
          id INTEGER PRIMARY KEY, app_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
          category TEXT NOT NULL, status TEXT DEFAULT 'Pending', note TEXT);
        CREATE TABLE IF NOT EXISTS nominees(
          id INTEGER PRIMARY KEY, app_id INTEGER REFERENCES applications(id),
          name TEXT NOT NULL, display_name TEXT NOT NULL, category TEXT NOT NULL,
          photo TEXT NOT NULL, bio TEXT, winner INTEGER DEFAULT 0, created TEXT NOT NULL,
          UNIQUE(app_id, category));
        CREATE TABLE IF NOT EXISTS votes(
          id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id),
          nominee_id INTEGER NOT NULL REFERENCES nominees(id), created TEXT NOT NULL,
          UNIQUE(user_id, nominee_id));
        CREATE TABLE IF NOT EXISTS gallery(
          id INTEGER PRIMARY KEY, title TEXT NOT NULL, caption TEXT, photo TEXT NOT NULL,
          created TEXT NOT NULL);
        """)
        # Safe, repeatable migration for databases created by earlier SANA builds.
        cols = {r[1] for r in c.execute("PRAGMA table_info(app_categories)").fetchall()}
        if "status" not in cols: c.execute("ALTER TABLE app_categories ADD COLUMN status TEXT DEFAULT 'Pending'")
        if "note" not in cols: c.execute("ALTER TABLE app_categories ADD COLUMN note TEXT")
        app_cols = {r[1] for r in c.execute("PRAGMA table_info(applications)").fetchall()}
        if "signature" not in app_cols: c.execute("ALTER TABLE applications ADD COLUMN signature TEXT")
        admin_email = os.getenv("ADMIN_EMAIL", "admin@sana.local").lower()
        admin_pass = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")
        if not c.execute("SELECT id FROM users WHERE email=?", (admin_email,)).fetchone():
            c.execute("INSERT INTO users(name,email,phone,password,admin,created) VALUES(?,?,?,?,1,?)",
                      ("SANA Administrator", admin_email, "079 8462 966",
                       generate_password_hash(admin_pass), datetime.utcnow().isoformat()))

init_db()

def user():
    if not session.get("uid"):
        return None
    with connect() as c:
        return c.execute("SELECT * FROM users WHERE id=?", (session["uid"],)).fetchone()

def login_required(fn):
    @wraps(fn)
    def inner(*a, **kw):
        if not user():
            flash("Please log in first.")
            return redirect(url_for("login"))
        return fn(*a, **kw)
    return inner

def admin_required(fn):
    @wraps(fn)
    def inner(*a, **kw):
        u = user()
        if not u or not u["admin"]:
            abort(403)
        return fn(*a, **kw)
    return inner

def save_image(file, prefix):
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower()
    if ext not in {"jpg", "jpeg", "png", "webp"}:
        raise ValueError("Upload a JPG, PNG or WEBP image.")
    filename = secure_filename(prefix) + "_" + secrets.token_hex(8) + "." + ext
    path = UPLOADS / filename
    file.save(path)
    try:
        with Image.open(path) as im:
            im.verify()
    except Exception:
        path.unlink(missing_ok=True)
        raise ValueError("That image file could not be read.")
    return filename

BASE = r"""
<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} | SANA</title>
<style>
:root{--bg:#080b10;--panel:#111922;--line:#34414d;--white:#f4f6f8;--muted:#afbbc6;--red:#e52d35;--green:#079b62;--blue:#1457b8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--white);font:16px/1.55 Arial,sans-serif}
a{color:inherit;text-decoration:none}.wrap{width:min(1160px,92%);margin:auto}
.ticker{overflow:hidden;white-space:nowrap;background:#05070a;border-bottom:1px solid #26313a;padding:9px 0;font-size:13px;color:#edf1f5}
.ticker span{display:inline-block;padding-left:100%;animation:move 35s linear infinite}@keyframes move{to{transform:translateX(-100%)}}
header{background:#090d12;border-bottom:1px solid var(--line);position:sticky;top:0;z-index:9}
nav{display:flex;justify-content:space-between;align-items:center;gap:18px;padding:10px 0;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;font-weight:bold;letter-spacing:1px}.brand img{width:78px;height:52px;object-fit:contain}
.navlinks{display:flex;gap:15px;align-items:center;flex-wrap:wrap;font-size:14px}
.btn{display:inline-block;padding:11px 16px;border:0;border-radius:4px;background:#f2f4f6;color:#080b10;font-weight:bold;cursor:pointer}
.red{background:var(--red);color:white}.outline{background:transparent;color:white;border:1px solid #788590}
.hero{padding:45px 0;background:linear-gradient(100deg,#06090df2,#06090d9c),url('/static/assets/sana-categories-poster.png') center/cover;border-bottom:4px solid var(--green)}
.herogrid{display:grid;grid-template-columns:1fr 1fr;gap:25px;align-items:center}.logo{width:100%;max-height:230px;object-fit:contain}
h1{font-size:clamp(34px,5vw,58px);line-height:1.05;margin:10px 0}h2{font-size:27px;margin:0 0 14px}h3{margin:0 0 8px}
.muted{color:var(--muted)}.small{font-size:13px}.eyebrow{text-transform:uppercase;letter-spacing:3px;color:#c0ccd6;font-size:12px;font-weight:bold}
.section{padding:35px 0}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:15px}.four{grid-template-columns:repeat(4,1fr)}
.card{background:linear-gradient(145deg,#151e28,#0d141b);border:1px solid var(--line);border-radius:7px;padding:19px}
.category{min-height:80px;display:flex;align-items:center;border-bottom:3px solid var(--green);font-weight:bold}
.category:nth-child(4n+1){border-color:var(--red)}.category:nth-child(4n+3){border-color:var(--blue)}
.formcard{max-width:780px;margin:25px auto}.field{margin:13px 0}.field label{display:block;font-weight:bold;margin-bottom:5px}
input,textarea,select{width:100%;padding:12px;background:#080d13;border:1px solid #465462;color:white;border-radius:4px}
textarea{min-height:90px}.checks{display:grid;grid-template-columns:1fr 1fr;gap:8px}.checks label{font-weight:normal;background:#080e14;padding:9px;border:1px solid var(--line);border-radius:4px}
.notice{padding:12px 15px;background:#10201b;border-left:4px solid var(--green);margin:14px 0}.warning{background:#241d0c;border-color:#e2b92b}
table{width:100%;border-collapse:collapse;min-width:650px}th,td{text-align:left;padding:11px;border-bottom:1px solid var(--line);vertical-align:top}.tablewrap{overflow:auto}
.status{padding:3px 8px;border-radius:20px;background:#3d3520;font-size:12px}.Approved{background:#075b3c}.Rejected{background:#61252b}
.nominee img{width:100%;height:220px;object-fit:cover;background:#05070a;border-radius:4px}.flash{padding:10px;background:#17231e;border-left:3px solid var(--green);margin:12px 0}
footer{margin-top:35px;padding:25px 0;background:#05080c;border-top:1px solid var(--line);color:#b8c3cc}
.foot{display:flex;justify-content:space-between;gap:15px;flex-wrap:wrap}.adminbar{display:flex;gap:10px;flex-wrap:wrap;margin:15px 0}
@media(max-width:780px){.herogrid{grid-template-columns:1fr}.grid,.four{grid-template-columns:repeat(2,1fr)}.brand img{width:56px}.navlinks{gap:9px;font-size:12px}}
@media(max-width:520px){.grid,.four,.checks{grid-template-columns:1fr}.section{padding:25px 0}.logo{max-height:170px}}
</style></head><body>
<div class="ticker"><span>REGISTRATION: 02 DECEMBER 2026 – 10 JANUARY 2027　 •　 VOTING OPENS 18 JANUARY 2027 – CLOSES 03 MARCH 2027　 •　 SANA IS AN ONLINE AWARDS EVENT　 •　 WINNERS RECEIVE PDF CERTIFICATES BY EMAIL　 •　 PHYSICAL TROPHIES WILL BE ISSUED AT OUR NEXT EVENT　 •　 THIS IS A CERTIFICATE-ONLY AWARDS EDITION</span></div>
<header><div class="wrap"><nav>
<a class="brand" href="/"><img src="/static/assets/sana-logo.png"><span>SANA<br><small>SOUTH AFRICAN NATIONAL AWARDS</small></span></a>
<div class="navlinks"><a href="/">Home</a><a href="/categories">Categories</a><a href="/voting">Voting</a><a href="/gallery">Gallery</a><a href="/about">About</a>
{% if u %}<a href="/account">My account</a>{% if u['admin'] %}<a href="/admin">Admin</a>{% endif %}<a href="/logout">Logout</a>{% else %}<a href="/login">Login</a><a class="btn red" href="/register">Join SANA</a>{% endif %}</div>
</nav></div></header>
<main class="wrap">{% for m in messages %}<div class="flash">{{m}}</div>{% endfor %}{{ content|safe }}</main>
<footer><div class="wrap foot"><div><b>SANA – SOUTH AFRICAN NATIONAL AWARDS</b><br><span class="small">EST. 2021 · Recognising Excellence in Our Nation</span><br><span class="small">Online awards · Certificate-only edition</span></div><div class="small">© 2021 SANA. All rights reserved.<br>Designed by Otsile graphics</div></div></footer>
</body></html>
"""

def render(title, template, **data):
    content = render_template_string(template, **data)
    return render_template_string(BASE, title=title, content=content, u=user(), messages=__import__("flask").get_flashed_messages())

@app.route("/")
def home():
    return render("Home", """
    <section class="hero"><div class="herogrid"><div><div class="eyebrow">Established 2021 · Online awards</div>
    <h1>Recognising excellence in our nation.</h1><p class="muted">Celebrating talent, creativity, leadership and achievement across South Africa.</p>
    <p><a class="btn red" href="/register">Register for the awards</a> <a class="btn outline" href="/categories">View categories</a></p>
    <p class="small">Registration: 02 December 2026 – 10 January 2027<br>Voting: 18 January 2027 – 03 March 2027</p></div>
    <div><img class="logo" src="/static/assets/sana-logo.png" alt="SANA logo"></div></div></section>
    <section class="section"><div class="eyebrow">The process</div><h2>How SANA works</h2><div class="grid four">
    <div class="card"><h3>01 · Apply</h3><p class="muted">Create an account, select categories and upload your photo.</p></div>
    <div class="card"><h3>02 · Review</h3><p class="muted">The SANA team reviews and accepts eligible applications.</p></div>
    <div class="card"><h3>03 · Nomination</h3><p class="muted">Approved nominees receive a downloadable poster to share.</p></div>
    <div class="card"><h3>04 · Voting</h3><p class="muted">Support nominees during the official online voting period.</p></div></div></section>
    <section class="section"><div class="card"><h2>Important awards information</h2><p><b>This is an online awards event.</b> This edition is certificate-only. Winners receive a PDF certificate by email. Physical trophies will be issued at our next event.</p></div></section>
    """)

@app.route("/categories")
def categories():
    return render("Categories", """<section class="section"><div class="eyebrow">Official categories</div><h1>Awards categories</h1><p class="muted">Select one or more categories when you apply. All applications are subject to approval.</p>
    <div class="grid">{% for c in cats %}<div class="card category">{{c}}</div>{% endfor %}</div>
    <p class="notice">For category enquiries, contact SANA on <b>079 8462 966</b>.</p></section>""", cats=CATEGORIES)

@app.route("/about")
def about():
    return render("About SANA", """<section class="section"><div class="eyebrow">Our story</div><h1>About SANA</h1><div class="card">
    <p>SANA – South African National Awards was established in 2021 to recognise excellence and celebrate people making a contribution in their fields and communities.</p>
    <p>Our online platform supports applications, nominee announcements and public voting.</p><h2>This awards edition</h2>
    <p>This is an online, certificate-only awards edition. Winners will receive a PDF certificate by email. Physical trophies will be issued at our next event.</p>
    <p><b>Registration:</b> 02 December 2026 to 10 January 2027.<br><b>Voting:</b> 18 January 2027 to 03 March 2027.<br><b>Contact:</b> 079 8462 966</p></div></section>""")

@app.route("/register", methods=["GET","POST"])
def register():
    if request.method == "POST":
        name=request.form.get("name","").strip(); email=request.form.get("email","").strip().lower()
        phone=request.form.get("phone","").strip(); pw=request.form.get("password","")
        if not name or not email or not phone or len(pw)<8:
            flash("Complete every field. Password must be at least 8 characters.")
        else:
            try:
                with connect() as c:
                    c.execute("INSERT INTO users(name,email,phone,password,created) VALUES(?,?,?,?,?)",
                              (name,email,phone,generate_password_hash(pw),datetime.utcnow().isoformat()))
                flash("Account created. Log in to submit your nomination application.")
                return redirect("/login")
            except sqlite3.IntegrityError: flash("That email address already has an account.")
    return render("Create account", """<section class="section"><div class="card formcard"><div class="eyebrow">Member registration</div><h1>Create account</h1>
    <form method="post"><div class="field"><label>Full name and surname</label><input name="name" required></div>
    <div class="field"><label>Email address</label><input type="email" name="email" required></div>
    <div class="field"><label>WhatsApp / phone number</label><input name="phone" required></div>
    <div class="field"><label>Password (minimum 8 characters)</label><input type="password" name="password" minlength="8" required></div>
    <button class="btn red">Create account</button></form></div></section>""")

@app.route("/login", methods=["GET","POST"])
def login():
    if request.method=="POST":
        email=request.form.get("email","").strip().lower()
        with connect() as c: u=c.execute("SELECT * FROM users WHERE email=?",(email,)).fetchone()
        if u and check_password_hash(u["password"],request.form.get("password","")):
            session["uid"]=u["id"]; return redirect("/admin" if u["admin"] else "/account")
        flash("Email or password is incorrect.")
    return render("Login", """<section class="section"><div class="card formcard"><h1>Login</h1><form method="post">
    <div class="field"><label>Email</label><input type="email" name="email" required></div>
    <div class="field"><label>Password</label><input type="password" name="password" required></div>
    <button class="btn red">Login</button></form><p class="small muted">New applicant? <a href="/register"><u>Create an account</u></a>.</p></div></section>""")

@app.route("/logout")
def logout():
    session.clear(); return redirect("/")

@app.route("/apply", methods=["GET","POST"])
@login_required
def apply():
    if not (REG_START <= date.today() <= REG_END):
        return render("Registration closed", """<section class="section card"><h1>Registration is closed</h1><p>Registration runs from 02 December 2026 to 10 January 2027.</p></section>""")
    u=user()
    if request.method=="POST":
        selected=request.form.getlist("categories")
        try:
            if not selected or any(x not in CATEGORIES for x in selected): raise ValueError("Select at least one category.")
            signature=request.form.get("signature","").strip()
            if signature.casefold() != u["name"].strip().casefold(): raise ValueError("Type your full registered name as your electronic signature.")
            if request.form.get("consent") != "yes": raise ValueError("Please confirm that your details and photo may be submitted for this awards application.")
            photo=save_image(request.files.get("photo"),"applicant")
            if not photo: raise ValueError("A clear profile photo is required.")
            with connect() as c:
                cur=c.execute("""INSERT INTO applications(user_id,stage,province,bio,achievements,photo,signature,created)
                VALUES(?,?,?,?,?,?,?,?)""",(u["id"],request.form.get("stage",""),request.form.get("province",""),
                request.form.get("bio",""),request.form.get("achievements",""),photo,signature,datetime.utcnow().isoformat()))
                for cat in selected: c.execute("INSERT INTO app_categories(app_id,category) VALUES(?,?)",(cur.lastrowid,cat))
            flash("Application submitted. The SANA team will review your entry.")
            return redirect("/account")
        except ValueError as e: flash(str(e))
    return render("Nomination application", """<section class="section"><div class="card formcard"><div class="eyebrow">Official online application</div><h1>Nomination form</h1>
    <div class="notice">Registration closes 10 January 2027. Your entry is not a confirmed nomination until an administrator approves it.</div>
    <form method="post" enctype="multipart/form-data">
    <div class="field"><label>Full name and surname</label><input value="{{u['name']}}" disabled></div>
    <div class="field"><label>Email address</label><input value="{{u['email']}}" disabled></div>
    <div class="field"><label>WhatsApp / phone number</label><input value="{{u['phone']}}" disabled></div>
    <div class="field"><label>Stage name or business name (optional)</label><input name="stage"></div>
    <div class="field"><label>Province and town</label><input name="province" required></div>
    <div class="field"><label>Short biography / business description</label><textarea name="bio" required></textarea></div>
    <div class="field"><label>Achievements and why you should be nominated</label><textarea name="achievements" required></textarea></div>
    <div class="field"><label>Select your categories</label><div class="checks">{% for cat in cats %}<label><input type="checkbox" name="categories" value="{{cat}}"> {{cat}}</label>{% endfor %}</div></div>
    <div class="field"><label>Upload a clear profile picture (required)</label><input type="file" name="photo" accept=".jpg,.jpeg,.png,.webp" required></div>
    <div class="field"><label>Electronic signature — type your full registered name</label><input name="signature" required placeholder="Your full name"></div>
    <div class="field"><label><input type="checkbox" name="consent" value="yes" required> I confirm that the information is correct, I have permission to submit this photograph, and SANA may contact me about this application.</label></div>
    <p class="small muted">Your application is subject to review. An application does not guarantee acceptance into a category.</p>
    <button class="btn red">Submit application</button></form></div></section>""", u=u, cats=CATEGORIES)

@app.route("/account")
@login_required
def account():
    u=user()
    with connect() as c:
        apps=c.execute("SELECT * FROM applications WHERE user_id=? ORDER BY id DESC",(u["id"],)).fetchall()
        nominees=c.execute("SELECT * FROM nominees WHERE app_id IN (SELECT id FROM applications WHERE user_id=?)",(u["id"],)).fetchall()
    return render("My account", """<section class="section"><div class="eyebrow">Member dashboard</div><h1>Hello, {{u['name']}}</h1>
    <p class="muted">{{u['email']}} · {{u['phone']}}</p><p><a class="btn red" href="/apply">Submit category application</a></p>
    <div class="card"><h2>Your applications</h2><div style="overflow:auto"><table><tr><th>Ref</th><th>Categories</th><th>Status</th><th>Admin note</th></tr>
    {% for a in apps %}<tr><td>#{{a['id']}}</td><td>{{a['cats']|join(', ')}}</td><td><span class="status {{a['status']}}">{{a['status']}}</span></td><td>{{a['note'] or '—'}}</td></tr>{% else %}<tr><td colspan="4">No applications yet.</td></tr>{% endfor %}</table></div></div>
    <div class="card" style="margin-top:16px"><h2>Your approved nominee posters</h2>{% for n in nominees %}<p>{{n['display_name']}} · {{n['category']}} — <a href="/nominee/{{n['id']}}/poster"><u>Download poster</u></a>{% if n['winner'] %} · <a href="/certificate/{{n['id']}}"><u>Download certificate</u></a>{% endif %}</p>{% else %}<p class="muted">Your poster will appear here after approval.</p>{% endfor %}</div></section>""",
    u=u, apps=[dict(a, cats=[r["category"] + " (" + r["status"] + ")" for r in _cats(a["id"])]) for a in apps], nominees=nominees)

def _cats(aid):
    with connect() as c: return c.execute("SELECT category,status,note FROM app_categories WHERE app_id=?",(aid,)).fetchall()

def create_poster(n):
    W,H=1080,1350
    im=Image.new("RGB",(W,H),(7,10,15)); d=ImageDraw.Draw(im)
    d.rectangle((0,0,W,18),fill=(225,40,48)); d.rectangle((0,18,W,34),fill=(0,137,79)); d.rectangle((0,34,W,50),fill=(22,78,170))
    def ft(size,bold=True):
        p="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        try:return ImageFont.truetype(p,size)
        except:return ImageFont.load_default()
    logo_path=ASSETS/"sana-logo.png"
    if logo_path.exists():
        logo=Image.open(logo_path).convert("RGBA"); logo.thumbnail((850,260))
        im.paste(logo,((W-logo.width)//2,65),logo)
    d=ImageDraw.Draw(im); d.text((W//2,370),"OFFICIAL NOMINEE",font=ft(42),fill="white",anchor="mm")
    photo_path=UPLOADS/n["photo"]
    if photo_path.exists():
        p=Image.open(photo_path).convert("RGB")
        side=min(p.size); x=(p.width-side)//2; y=(p.height-side)//2
        p=p.crop((x,y,x+side,y+side)).resize((520,520))
        im.paste(p,((W-520)//2,430))
    d=ImageDraw.Draw(im)
    d.text((W//2,1010),n["display_name"][:34],font=ft(48),fill="white",anchor="mm")
    d.text((W//2,1090),n["category"].upper()[:48],font=ft(29),fill=(220,230,238),anchor="mm")
    d.text((W//2,1170),"SOUTH AFRICAN NATIONAL AWARDS",font=ft(23),fill=(190,204,216),anchor="mm")
    d.text((W//2,1220),"EST. 2021  |  RECOGNISING EXCELLENCE IN OUR NATION",font=ft(16,False),fill=(190,204,216),anchor="mm")
    d.rectangle((0,H-16,W,H),fill=(0,137,79))
    out=io.BytesIO(); im.save(out,"PNG"); out.seek(0); return out

@app.route("/nominee/<int:nid>/poster")
@login_required
def poster(nid):
    with connect() as c:
        n=c.execute("SELECT n.* FROM nominees n JOIN applications a ON a.id=n.app_id WHERE n.id=? AND a.user_id=?",(nid,session["uid"])).fetchone()
    if not n: abort(404)
    return send_file(create_poster(n),mimetype="image/png",as_attachment=True,download_name=f"SANA_Nominee_{nid}.png")

@app.route("/voting")
def voting():
    with connect() as c:
        nominees=c.execute("""SELECT n.*, (SELECT COUNT(*) FROM votes v WHERE v.nominee_id=n.id) AS count
        FROM nominees n ORDER BY category,display_name""").fetchall()
    opened=VOTE_START <= date.today() <= VOTE_END
    return render("Voting", """<section class="section"><div class="eyebrow">Public voting</div><h1>Vote for your nominees</h1>
    <div class="notice {% if not opened %}warning{% endif %}">{% if opened %}Voting is OPEN. One vote per account per nominee.{% else %}Voting is closed until 18 January 2027. Voting closes 03 March 2027.{% endif %}</div>
    <div class="grid">{% for n in nominees %}<div class="card nominee"><img src="/static/uploads/{{n['photo']}}"><h3>{{n['display_name']}}</h3><p class="muted">{{n['category']}}</p><p><b>{{n['count']}}</b> votes</p>{% if opened %}<a class="btn red" href="/vote/{{n['id']}}">Vote for nominee</a>{% endif %}</div>{% else %}<p>Approved nominees will appear here after SANA publishes them.</p>{% endfor %}</div></section>""", nominees=nominees, opened=opened)

@app.route("/vote/<int:nid>")
@login_required
def vote(nid):
    if not (VOTE_START <= date.today() <= VOTE_END):
        flash("Voting is not open. It opens on 18 January 2027.")
        return redirect("/voting")
    try:
        with connect() as c:
            c.execute("INSERT INTO votes(user_id,nominee_id,created) VALUES(?,?,?)",(session["uid"],nid,datetime.utcnow().isoformat()))
        flash("Your vote has been recorded. Thank you.")
    except sqlite3.IntegrityError:
        flash("You have already voted for this nominee.")
    return redirect("/voting")

@app.route("/gallery")
def gallery():
    with connect() as c: items=c.execute("SELECT * FROM gallery ORDER BY id DESC").fetchall()
    return render("Gallery", """<section class="section"><div class="eyebrow">Our journey since 2021</div><h1>SANA gallery</h1><p class="muted">A growing record of recognition, milestones and the people who make SANA meaningful.</p>
    <div class="grid four"><div class="card"><h3>2021 · The beginning</h3><p class="muted">SANA was established with a purpose: to recognise excellence and celebrate achievement.</p></div><div class="card"><h3>Celebrating winners</h3><p class="muted">A space dedicated to past winners and the achievements that inspire others.</p></div><div class="card"><h3>Certificates</h3><p class="muted">Recognising dedication and outstanding work through official awards certificates.</p></div><div class="card"><h3>The next event</h3><p class="muted">Physical trophies will be presented at our next event.</p></div></div><div class="grid">{% for x in items %}<div class="card nominee"><img src="/static/uploads/{{x['photo']}}"><h3>{{x['title']}}</h3><p class="muted">{{x['caption']}}</p></div>{% else %}<div class="card"><h3>Gallery coming to life</h3><p class="muted">The SANA team will add winner photographs, trophies and messages here.</p></div>{% endfor %}</div></section>""", items=items)

@app.route("/admin")
@admin_required
def admin():
    with connect() as c:
        apps=c.execute("SELECT a.*,u.name,u.email,u.phone FROM applications a JOIN users u ON u.id=a.user_id ORDER BY a.id DESC").fetchall()
        requests=c.execute("SELECT ac.id AS category_request_id,ac.category,ac.status AS category_status,ac.note AS category_note,a.id AS app_id,a.photo,a.bio,a.achievements,u.name,u.email,u.phone FROM app_categories ac JOIN applications a ON a.id=ac.app_id JOIN users u ON u.id=a.user_id ORDER BY ac.id DESC").fetchall()
        nominees=c.execute("SELECT * FROM nominees ORDER BY id DESC").fetchall()
        votes=c.execute("SELECT COUNT(*) n FROM votes").fetchone()["n"]
        gallery=c.execute("SELECT * FROM gallery ORDER BY id DESC").fetchall()
    return render("Admin dashboard", """<section class="section"><div class="eyebrow">Administration</div><h1>SANA admin dashboard</h1>
    <div class="grid four"><div class="card"><h2>{{apps|length}}</h2><p class="muted">Applications</p></div><div class="card"><h2>{{requests|selectattr('category_status','equalto','Pending')|list|length}}</h2><p class="muted">Pending category requests</p></div><div class="card"><h2>{{nominees|length}}</h2><p class="muted">Published nominees</p></div><div class="card"><h2>{{votes}}</h2><p class="muted">Votes</p></div></div>
    <div class="adminbar"><a class="btn red" href="#requests">Review category requests</a><a class="btn outline" href="#gallery">Manage gallery</a></div>
    <div class="card" id="requests"><h2>Category requests</h2><p class="muted">Approve or reject each category separately. Approval automatically publishes the nominee and enables their poster download.</p>
    <div class="tablewrap"><table><tr><th>Applicant</th><th>Contact</th><th>Category</th><th>Details</th><th>Status / action</th></tr>
    {% for a in requests %}<tr><td><img width="65" src="/static/uploads/{{a['photo']}}"><br><b>{{a['name']}}</b><br>#{{a['app_id']}}</td><td>{{a['email']}}<br>{{a['phone']}}</td><td>{{a['category']}}</td><td>{{a['bio'] or ''}}<br><small>{{a['achievements'] or ''}}</small></td><td><span class="status {{a['category_status']}}">{{a['category_status']}}</span>{% if a['category_note'] %}<br><small>{{a['category_note']}}</small>{% endif %}{% if a['category_status']=='Pending' %}<form method="post" action="/admin/category/{{a['category_request_id']}}/approve"><button class="btn red">Accept category</button></form><form method="post" action="/admin/category/{{a['category_request_id']}}/reject"><input name="note" placeholder="Reason (optional)"><button class="btn outline">Reject category</button></form>{% endif %}</td></tr>{% else %}<tr><td colspan="5">No applications yet.</td></tr>{% endfor %}</table></div></div>
    <div class="card" style="margin-top:16px"><h2>Published nominees</h2><div class="tablewrap"><table><tr><th>Nominee</th><th>Category</th><th>Votes</th><th>Winner / certificate</th></tr>
    {% for n in nominees %}<tr><td><img width="55" src="/static/uploads/{{n['photo']}}"><br>{{n['display_name']}}</td><td>{{n['category']}}</td><td>{{n['votes']}}</td><td>{% if n['winner'] %}Winner · <a href="/certificate/{{n['id']}}"><u>PDF</u></a>{% else %}<form method="post" action="/admin/winner/{{n['id']}}"><button class="btn">Mark winner & issue certificate</button></form>{% endif %}</td></tr>{% else %}<tr><td colspan="4">No nominees published yet.</td></tr>{% endfor %}</table></div></div>
    <div class="card" id="gallery" style="margin-top:16px"><h2>Add gallery photo</h2><form method="post" action="/admin/gallery/add" enctype="multipart/form-data">
    <div class="field"><label>Title</label><input name="title" required></div><div class="field"><label>Message / caption</label><textarea name="caption"></textarea></div>
    <div class="field"><label>Photo</label><input type="file" name="photo" accept=".jpg,.jpeg,.png,.webp" required></div><button class="btn red">Add gallery item</button></form>
    <h3>Existing gallery items</h3>{% for x in gallery %}<p>{{x['title']}} — <a href="/admin/gallery/{{x['id']}}/delete"><u>Delete</u></a></p>{% endfor %}</div></section>""",
    apps=apps, requests=requests,
    nominees=[dict(n,votes=_vote_count(n["id"])) for n in nominees], votes=votes, gallery=gallery)

@app.route("/admin/category/<int:cid>/approve", methods=["POST"])
@admin_required
def approve_category(cid):
    with connect() as c:
        req=c.execute("SELECT ac.*,a.id app_id,a.photo,a.bio,COALESCE(NULLIF(a.stage,''),u.name) AS display_name,u.name FROM app_categories ac JOIN applications a ON a.id=ac.app_id JOIN users u ON u.id=a.user_id WHERE ac.id=?",(cid,)).fetchone()
        if not req: abort(404)
        c.execute("UPDATE app_categories SET status='Approved',note='Category approved' WHERE id=?",(cid,))
        c.execute("UPDATE applications SET status='Approved',note='One or more categories approved' WHERE id=?",(req['app_id'],))
        c.execute("INSERT OR IGNORE INTO nominees(app_id,name,display_name,category,photo,bio,created) VALUES(?,?,?,?,?,?,?)",
                  (req['app_id'],req['name'],req['display_name'],req['category'],req['photo'],req['bio'],datetime.utcnow().isoformat()))
    flash("Category approved. Nominee is now published and their poster is available in their account.")
    return redirect("/admin")

@app.route("/admin/category/<int:cid>/reject", methods=["POST"])
@admin_required
def reject_category(cid):
    note=request.form.get("note", "Category request not approved").strip() or "Category request not approved"
    with connect() as c:
        cur=c.execute("UPDATE app_categories SET status='Rejected',note=? WHERE id=? AND status='Pending'",(note,cid))
        if cur.rowcount == 0: abort(404)
    flash("Category request rejected.")
    return redirect("/admin")

def _vote_count(nid):
    with connect() as c: return c.execute("SELECT COUNT(*) n FROM votes WHERE nominee_id=?",(nid,)).fetchone()["n"]

def pdf_certificate(n):
    out=io.BytesIO(); c=canvas.Canvas(out,pagesize=A4); w,h=A4
    c.setFillColorRGB(.035,.05,.07); c.rect(0,0,w,h,fill=1,stroke=0)
    c.setStrokeColorRGB(.85,.88,.91); c.setLineWidth(3); c.rect(28,28,w-56,h-56,stroke=1,fill=0)
    c.setFillColorRGB(1,1,1); c.setFont("Helvetica-Bold",30); c.drawCentredString(w/2,h-130,"SANA")
    c.setFont("Helvetica-Bold",14); c.drawCentredString(w/2,h-158,"SOUTH AFRICAN NATIONAL AWARDS")
    c.setFont("Helvetica",13); c.drawCentredString(w/2,h-230,"CERTIFICATE OF RECOGNITION")
    c.drawCentredString(w/2,h-280,"This certificate is proudly presented to")
    c.setFont("Helvetica-Bold",25); c.drawCentredString(w/2,h-330,n["display_name"][:45])
    c.setFont("Helvetica",14); c.drawCentredString(w/2,h-380,"For outstanding achievement in")
    c.setFont("Helvetica-Bold",18); c.drawCentredString(w/2,h-415,n["category"][:55])
    c.setFont("Helvetica",11); c.drawCentredString(w/2,h-490,"Recognising Excellence in Our Nation · EST. 2021")
    c.setFont("Helvetica",10); c.drawCentredString(w/2,75,"© 2021 SANA. All rights reserved.")
    c.save(); out.seek(0); return out

def email_certificate(address,n):
    required=["SMTP_HOST","SMTP_USER","SMTP_PASSWORD"]
    if not address or not all(os.getenv(k) for k in required): return False
    try:
        msg=EmailMessage(); msg["Subject"]="Your SANA award certificate"
        msg["From"]=os.getenv("SMTP_FROM",os.getenv("SMTP_USER")); msg["To"]=address
        msg.set_content("Congratulations! Your SANA PDF certificate is attached.")
        msg.add_attachment(pdf_certificate(n).read(),maintype="application",subtype="pdf",filename="SANA_Certificate.pdf")
        with smtplib.SMTP(os.getenv("SMTP_HOST"),int(os.getenv("SMTP_PORT","587"))) as s:
            s.starttls(); s.login(os.getenv("SMTP_USER"),os.getenv("SMTP_PASSWORD")); s.send_message(msg)
        return True
    except Exception as e:
        print("SMTP delivery failed:",e); return False

@app.route("/admin/winner/<int:nid>", methods=["POST"])
@admin_required
def winner(nid):
    with connect() as c:
        n=c.execute("SELECT n.*,u.email FROM nominees n LEFT JOIN applications a ON a.id=n.app_id LEFT JOIN users u ON u.id=a.user_id WHERE n.id=?",(nid,)).fetchone()
        if not n: abort(404)
        c.execute("UPDATE nominees SET winner=1 WHERE id=?",(nid,))
    sent=email_certificate(n["email"],n)
    flash("Winner marked. "+("PDF certificate emailed." if sent else "Email is not configured; the winner can download the PDF certificate from their account."))
    return redirect("/admin")

@app.route("/certificate/<int:nid>")
@login_required
def certificate(nid):
    u=user()
    with connect() as c:
        n=c.execute("SELECT n.* FROM nominees n LEFT JOIN applications a ON a.id=n.app_id WHERE n.id=? AND n.winner=1 AND (a.user_id=? OR ?=1)",
                    (nid,u["id"],u["admin"])).fetchone()
    if not n: abort(404)
    return send_file(pdf_certificate(n),mimetype="application/pdf",as_attachment=True,download_name="SANA_Certificate.pdf")

@app.route("/admin/gallery/add",methods=["POST"])
@admin_required
def gallery_add():
    try:
        photo=save_image(request.files.get("photo"),"gallery")
        if not photo: raise ValueError("Upload a gallery photo.")
        with connect() as c:
            c.execute("INSERT INTO gallery(title,caption,photo,created) VALUES(?,?,?,?)",
                      (request.form.get("title","SANA memory"),request.form.get("caption",""),photo,datetime.utcnow().isoformat()))
        flash("Gallery photo added.")
    except ValueError as e: flash(str(e))
    return redirect("/admin")

@app.route("/admin/gallery/<int:gid>/delete")
@admin_required
def gallery_delete(gid):
    with connect() as c:
        item=c.execute("SELECT photo FROM gallery WHERE id=?",(gid,)).fetchone()
        if item:
            c.execute("DELETE FROM gallery WHERE id=?",(gid,))
            (UPLOADS/item["photo"]).unlink(missing_ok=True)
    flash("Gallery item deleted.")
    return redirect("/admin")

@app.errorhandler(403)
def forbidden(e): return render("Access denied",'<section class="section card"><h1>Access denied</h1><p>You need administrator access for this page.</p></section>'),403

@app.errorhandler(404)
def not_found(e): return render("Not found",'<section class="section card"><h1>Page not found</h1><a href="/">Return home</a></section>'),404

if __name__ == "__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","5000")),debug=False)
