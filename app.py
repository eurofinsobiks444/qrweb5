\
import os
import sqlite3
from datetime import datetime, timedelta, date
from io import BytesIO, StringIO
from flask import Flask, render_template, request, redirect, url_for, session, send_file, flash, Response
from werkzeug.security import generate_password_hash, check_password_hash
import qrcode
import csv

APP_SECRET = os.environ.get("APP_SECRET", "dev-secret-change-me")
DB_PATH = os.path.join(os.path.dirname(__file__), "database.db")

app = Flask(__name__)
app.secret_key = APP_SECRET

# -------------------- Helpers --------------------
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    first_time = not os.path.exists(DB_PATH)
    conn = get_db()
    cur = conn.cursor()

    cur.execute("""CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('admin','user')),
        location TEXT NOT NULL
    )""")

    cur.execute("""CREATE TABLE IF NOT EXISTS locations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL
    )""")

    cur.execute("""CREATE TABLE IF NOT EXISTS equipment (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        received_date TEXT,
        internal_number TEXT UNIQUE NOT NULL,
        serial_number TEXT,
        location TEXT,
        calibration_cert_no TEXT,
        last_calibration_date TEXT,
        next_calibration_date TEXT
    )""")

    cur.execute("""CREATE TABLE IF NOT EXISTS location_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        equipment_id INTEGER NOT NULL,
        from_location TEXT,
        to_location TEXT,
        changed_by INTEGER,
        changed_at TEXT NOT NULL,
        FOREIGN KEY (equipment_id) REFERENCES equipment(id),
        FOREIGN KEY (changed_by) REFERENCES users(id)
    )""")

    conn.commit()

    if first_time:
        # seed admin and user and a default location
        cur.execute("INSERT OR IGNORE INTO locations(name) VALUES(?)", ("Magazyn",))
        cur.execute("INSERT OR IGNORE INTO users(username, password_hash, role, location) VALUES(?,?,?,?)",
                    ("admin", generate_password_hash("admin123"), "admin", "Magazyn"))
        cur.execute("INSERT OR IGNORE INTO users(username, password_hash, role, location) VALUES(?,?,?,?)",
                    ("user", generate_password_hash("user123"), "user", "Magazyn"))
        conn.commit()

@app.before_request
def ensure_db():
    init_db()

def current_user():
    uid = session.get("user_id")
    if not uid:
        return None
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    return user

def login_required(role=None):
    def decorator(fn):
        from functools import wraps
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = current_user()
            if not user:
                return redirect(url_for("login", next=request.path))
            if role and user["role"] != role:
                flash("Brak uprawnień.", "warning")
                return redirect(url_for("index"))
            return fn(*args, **kwargs)
        return wrapper
    return decorator

# Utility: upcoming calibrations within N days
def upcoming_calibrations(days=30):
    conn = get_db()
    today = date.today().isoformat()
    limit = (date.today() + timedelta(days=days)).isoformat()
    rows = conn.execute("""SELECT * FROM equipment WHERE next_calibration_date IS NOT NULL
                           AND date(next_calibration_date) BETWEEN date(?) AND date(?) ORDER BY next_calibration_date""",
                        (today, limit)).fetchall()
    return rows

# -------------------- Routes --------------------
@app.route("/")
def index():
    user = current_user()
    if user:
        if user["role"] == "admin":
            return redirect(url_for("admin_dashboard"))
        else:
            return redirect(url_for("user_dashboard"))
    return render_template("index.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username","").strip()
        password = request.form.get("password","")
        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            next_url = request.args.get("next")
            return redirect(next_url or url_for("index"))
        flash("Nieprawidłowy login lub hasło.", "danger")
    return render_template("login.html")

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))

# -------------------- Admin --------------------
@app.route("/admin")
@login_required(role="admin")
def admin_dashboard():
    conn = get_db()
    eq = conn.execute("SELECT * FROM equipment ORDER BY id DESC").fetchall()
    # notifications for items with upcoming calibrations within 30 days
    notifications = upcoming_calibrations(days=30)
    return render_template("admin_dashboard.html", equipment=eq, notifications=notifications)

# Equipment add/edit unchanged (kept for brevity) - replaced with full forms
@app.route("/admin/equipment/add", methods=["GET","POST"])
@login_required(role="admin")
def add_equipment():
    conn = get_db()
    locations = conn.execute("SELECT name FROM locations ORDER BY name").fetchall()
    if request.method == "POST":
        data = {
            "name": request.form.get("name","").strip(),
            "received_date": request.form.get("received_date","").strip() or None,
            "internal_number": request.form.get("internal_number","").strip(),
            "serial_number": request.form.get("serial_number","").strip() or None,
            "location": request.form.get("location","").strip() or None,
            "calibration_cert_no": request.form.get("calibration_cert_no","").strip() or None,
            "last_calibration_date": request.form.get("last_calibration_date","").strip() or None,
            "next_calibration_date": request.form.get("next_calibration_date","").strip() or None,
        }
        try:
            conn.execute("""INSERT INTO equipment
            (name, received_date, internal_number, serial_number, location, calibration_cert_no, last_calibration_date, next_calibration_date)
            VALUES (?,?,?,?,?,?,?,?)""",
            (data["name"], data["received_date"], data["internal_number"], data["serial_number"], data["location"],
             data["calibration_cert_no"], data["last_calibration_date"], data["next_calibration_date"]))
            conn.commit()
            flash("Sprzęt dodany.", "success")
            return redirect(url_for("admin_dashboard"))
        except sqlite3.IntegrityError:
            flash("Numer wewnętrzny musi być unikalny.", "danger")
    return render_template("equipment_form.html", action="Dodaj", eq=None, locations=[r['name'] for r in locations])

@app.route("/admin/equipment/<int:eq_id>/edit", methods=["GET","POST"])
@login_required(role="admin")
def edit_equipment(eq_id):
    conn = get_db()
    eq = conn.execute("SELECT * FROM equipment WHERE id=?", (eq_id,)).fetchone()
    locations = conn.execute("SELECT name FROM locations ORDER BY name").fetchall()
    if not eq:
        flash("Nie znaleziono sprzętu.", "warning")
        return redirect(url_for("admin_dashboard"))
    if request.method == "POST":
        data = {
            "name": request.form.get("name","").strip(),
            "received_date": request.form.get("received_date","").strip() or None,
            "internal_number": request.form.get("internal_number","").strip(),
            "serial_number": request.form.get("serial_number","").strip() or None,
            "location": request.form.get("location","").strip() or None,
            "calibration_cert_no": request.form.get("calibration_cert_no","").strip() or None,
            "last_calibration_date": request.form.get("last_calibration_date","").strip() or None,
            "next_calibration_date": request.form.get("next_calibration_date","").strip() or None,
        }
        try:
            conn.execute("""UPDATE equipment SET
                name=?, received_date=?, internal_number=?, serial_number=?, location=?,
                calibration_cert_no=?, last_calibration_date=?, next_calibration_date=?
                WHERE id=?
            """, (data["name"], data["received_date"], data["internal_number"], data["serial_number"], data["location"],
                  data["calibration_cert_no"], data["last_calibration_date"], data["next_calibration_date"], eq_id))
            conn.commit()
            flash("Zapisano zmiany.", "success")
            return redirect(url_for("admin_dashboard"))
        except sqlite3.IntegrityError:
            flash("Numer wewnętrzny musi być unikalny.", "danger")
    return render_template("equipment_form.html", action="Zapisz", eq=eq, locations=[r['name'] for r in locations])

@app.route("/admin/equipment/<int:eq_id>/qr")
@login_required(role="admin")
def equipment_qr(eq_id):
    conn = get_db()
    eq = conn.execute("SELECT * FROM equipment WHERE id=?", (eq_id,)).fetchone()
    if not eq:
        flash("Nie znaleziono sprzętu.", "warning")
        return redirect(url_for("admin_dashboard"))
    qr_content = eq["internal_number"]
    img = qrcode.make(qr_content)
    bio = BytesIO()
    img.save(bio, format="PNG")
    bio.seek(0)
    filename = f"QR_{eq['name']}_{eq['internal_number']}.png".replace(" ", "_")
    return send_file(bio, mimetype="image/png", as_attachment=True, download_name=filename)

@app.route("/admin/history")
@login_required(role="admin")
def admin_history():
    conn = get_db()
    rows = conn.execute("""
        SELECT lh.*, e.name AS equipment_name, u.username AS user_name
        FROM location_history lh
        JOIN equipment e ON e.id = lh.equipment_id
        LEFT JOIN users u ON u.id = lh.changed_by
        ORDER BY datetime(lh.changed_at) DESC
    """).fetchall()
    return render_template("history.html", rows=rows)

# Export history to CSV
@app.route("/admin/history/export")
@login_required(role="admin")
def export_history_csv():
    conn = get_db()
    rows = conn.execute("""
        SELECT lh.*, e.name AS equipment_name, u.username AS user_name
        FROM location_history lh
        JOIN equipment e ON e.id = lh.equipment_id
        LEFT JOIN users u ON u.id = lh.changed_by
        ORDER BY datetime(lh.changed_at) DESC
    """).fetchall()
    si = StringIO()
    cw = csv.writer(si)
    cw.writerow(["changed_at","equipment_name","from_location","to_location","user_name"])
    for r in rows:
        cw.writerow([r["changed_at"], r["equipment_name"], r["from_location"], r["to_location"], r["user_name"]])
    output = si.getvalue()
    return Response(output, mimetype="text/csv", headers={ "Content-Disposition": "attachment;filename=location_history.csv" })

# -------------------- User --------------------
@app.route("/user")
@login_required(role="user")
def user_dashboard():
    return render_template("user_dashboard.html")

@app.route("/scan", methods=["GET","POST"])
@login_required()  # both admin and user can scan
def scan():
    user = current_user()
    if request.method == "POST":
        code = request.form.get("code","").strip()
        if not code:
            flash("Podaj kod (numer wewnętrzny).", "warning")
            return redirect(url_for("scan"))
        conn = get_db()
        eq = conn.execute("SELECT * FROM equipment WHERE internal_number=?", (code,)).fetchone()
        if not eq:
            flash("Nie znaleziono sprzętu o podanym numerze wewnętrznym.", "danger")
            return redirect(url_for("scan"))
        from_loc = eq["location"]
        to_loc = user["location"]
        # Update location
        conn.execute("UPDATE equipment SET location=? WHERE id=?", (to_loc, eq["id"]))
        # Write history
        conn.execute("""INSERT INTO location_history(equipment_id, from_location, to_location, changed_by, changed_at)
                        VALUES (?,?,?,?,?)""",
                        (eq["id"], from_loc, to_loc, user["id"], datetime.utcnow().isoformat()))
        conn.commit()
        flash(f"Zmieniono lokalizację urządzenia '{eq['name']}' na '{to_loc}'.", "success")
        return redirect(url_for("scan"))
    return render_template("scan.html")

@app.route("/equipment/<int:eq_id>")
@login_required()
def equipment_detail(eq_id):
    conn = get_db()
    eq = conn.execute("SELECT * FROM equipment WHERE id=?", (eq_id,)).fetchone()
    if not eq:
        flash("Nie znaleziono sprzętu.", "warning")
        return redirect(url_for("index"))
    # load history for that equipment
    hist = conn.execute("SELECT lh.*, u.username as user_name FROM location_history lh LEFT JOIN users u ON u.id=lh.changed_by WHERE equipment_id=? ORDER BY datetime(changed_at) DESC", (eq_id,)).fetchall()
    return render_template("equipment_detail.html", eq=eq, history=hist)

@app.route("/equipment")
@login_required()
def equipment_list():
    conn = get_db()
    q = request.args.get("q","").strip()
    if q:
        eq = conn.execute("""SELECT * FROM equipment
                             WHERE name LIKE ? OR internal_number LIKE ? OR serial_number LIKE ?""",
                          (f"%{q}%", f"%{q}%", f"%{q}%")).fetchall()
    else:
        eq = conn.execute("SELECT * FROM equipment ORDER BY id DESC").fetchall()
    return render_template("equipment_list.html", equipment=eq, q=q)

# -------------------- Admin: users and locations management --------------------
@app.route("/admin/users")
@login_required(role="admin")
def admin_users():
    conn = get_db()
    users = conn.execute("SELECT * FROM users ORDER BY username").fetchall()
    locations = conn.execute("SELECT name FROM locations ORDER BY name").fetchall()
    return render_template("admin_users.html", users=users, locations=[r['name'] for r in locations])

@app.route("/admin/users/add", methods=["GET","POST"])
@login_required(role="admin")
def add_user():
    conn = get_db()
    locations = conn.execute("SELECT name FROM locations ORDER BY name").fetchall()
    if request.method == "POST":
        username = request.form.get("username","").strip()
        password = request.form.get("password","").strip()
        role = request.form.get("role","user")
        location = request.form.get("location","").strip() or "Magazyn"
        try:
            conn.execute("INSERT INTO users(username, password_hash, role, location) VALUES(?,?,?,?)",
                         (username, generate_password_hash(password), role, location))
            conn.commit()
            flash("Użytkownik dodany.", "success")
            return redirect(url_for("admin_users"))
        except sqlite3.IntegrityError:
            flash("Nazwa użytkownika już istnieje.", "danger")
    return render_template("user_form.html", action="Dodaj", user=None, locations=[r['name'] for r in locations])

@app.route("/admin/users/<int:uid>/edit", methods=["GET","POST"])
@login_required(role="admin")
def edit_user(uid):
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    locations = conn.execute("SELECT name FROM locations ORDER BY name").fetchall()
    if not user:
        flash("Nie znaleziono użytkownika.", "warning")
        return redirect(url_for("admin_users"))
    if request.method == "POST":
        username = request.form.get("username","").strip()
        password = request.form.get("password","").strip()
        role = request.form.get("role","user")
        location = request.form.get("location","").strip() or "Magazyn"
        try:
            if password:
                conn.execute("UPDATE users SET username=?, password_hash=?, role=?, location=? WHERE id=?",
                             (username, generate_password_hash(password), role, location, uid))
            else:
                conn.execute("UPDATE users SET username=?, role=?, location=? WHERE id=?",
                             (username, role, location, uid))
            conn.commit()
            flash("Zapisano zmiany.", "success")
            return redirect(url_for("admin_users"))
        except sqlite3.IntegrityError:
            flash("Nazwa użytkownika już istnieje.", "danger")
    return render_template("user_form.html", action="Zapisz", user=user, locations=[r['name'] for r in locations])

@app.route("/admin/users/<int:uid>/delete", methods=["POST"])
@login_required(role="admin")
def delete_user(uid):
    conn = get_db()
    conn.execute("DELETE FROM users WHERE id=?", (uid,))
    conn.commit()
    flash("Użytkownik usunięty.", "info")
    return redirect(url_for("admin_users"))

# Locations
@app.route("/admin/locations")
@login_required(role="admin")
def admin_locations():
    conn = get_db()
    locations = conn.execute("SELECT * FROM locations ORDER BY name").fetchall()
    return render_template("admin_locations.html", locations=locations)

@app.route("/admin/locations/add", methods=["GET","POST"])
@login_required(role="admin")
def add_location():
    conn = get_db()
    if request.method == "POST":
        name = request.form.get("name","").strip()
        try:
            conn.execute("INSERT INTO locations(name) VALUES(?)", (name,))
            conn.commit()
            flash("Lokalizacja dodana.", "success")
            return redirect(url_for("admin_locations"))
        except sqlite3.IntegrityError:
            flash("Lokalizacja już istnieje.", "danger")
    return render_template("location_form.html", action="Dodaj", loc=None)

@app.route("/admin/locations/<int:lid>/edit", methods=["GET","POST"])
@login_required(role="admin")
def edit_location(lid):
    conn = get_db()
    loc = conn.execute("SELECT * FROM locations WHERE id=?", (lid,)).fetchone()
    if not loc:
        flash("Nie znaleziono lokalizacji.", "warning")
        return redirect(url_for("admin_locations"))
    if request.method == "POST":
        name = request.form.get("name","").strip()
        try:
            conn.execute("UPDATE locations SET name=? WHERE id=?", (name, lid))
            conn.commit()
            flash("Zapisano zmiany.", "success")
            return redirect(url_for("admin_locations"))
        except sqlite3.IntegrityError:
            flash("Lokalizacja już istnieje.", "danger")
    return render_template("location_form.html", action="Zapisz", loc=loc)

@app.route("/admin/locations/<int:lid>/delete", methods=["POST"])
@login_required(role="admin")
def delete_location(lid):
    conn = get_db()
    # Before deleting, ensure no users are assigned to this location
    loc = conn.execute("SELECT name FROM locations WHERE id=?", (lid,)).fetchone()
    if not loc:
        flash("Nie znaleziono lokalizacji.", "warning")
        return redirect(url_for("admin_locations"))
    name = loc["name"]
    used = conn.execute("SELECT COUNT(*) as c FROM users WHERE location=?", (name,)).fetchone()["c"]
    if used > 0:
        flash("Nie można usunąć lokalizacji przypisanej do użytkowników.", "danger")
        return redirect(url_for("admin_locations"))
    conn.execute("DELETE FROM locations WHERE id=?", (lid,))
    conn.commit()
    flash("Lokalizacja usunięta.", "info")
    return redirect(url_for("admin_locations"))

# --------------- Templates helpers ---------------
@app.context_processor
def inject_user():
    return {"current_user": current_user()}

# -------------------- Run --------------------
if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
