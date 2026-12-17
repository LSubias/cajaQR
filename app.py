import base64
import hashlib
import io
import json
import os
import re
import secrets
import sqlite3
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import NamedTemporaryFile
from zoneinfo import ZoneInfo

import click

import qrcode
from flask import Flask, Response, abort, g, jsonify, redirect, render_template, request, session, url_for
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.security import check_password_hash, generate_password_hash

from tenancy import migrate_stores

def local_session_key(instance_path):
    folder = Path(instance_path)
    folder.mkdir(exist_ok=True)
    key_file = folder / "session.key"
    try:
        return key_file.read_bytes()
    except FileNotFoundError:
        with NamedTemporaryFile(dir=folder) as temporary:
            temporary.write(secrets.token_bytes(32))
            temporary.flush()
            try:
                os.link(temporary.name, key_file)
            except FileExistsError:
                pass
        return key_file.read_bytes()


app = Flask(__name__, static_folder="public/static", static_url_path="/static")
deployed = os.environ.get("VERCEL") == "1"
database_url = os.environ.get("CAJA_DATABASE_URL")
app.config.update(MAX_CONTENT_LENGTH=(4 if deployed else 6) * 1024 * 1024, MAX_FORM_MEMORY_SIZE=128 * 1024)
app.secret_key = os.environ.get("CAJA_SESSION_KEY") or (None if deployed else local_session_key(app.instance_path))
app.config["SESSION_COOKIE_SECURE"] = deployed
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
hostname = os.environ.get("VERCEL_PROJECT_PRODUCTION_URL") or os.environ.get("VERCEL_URL")
default_url = f"https://{hostname}" if deployed and hostname else "http://127.0.0.1:5000"
public_url = os.environ.get("CAJA_PUBLIC_URL", default_url).rstrip("/")
Image.MAX_IMAGE_PIXELS = 16_000_000


DEMO_CATEGORIES = {
    "remera.webp": "Remeras",
    "jean.webp": "Pantalones",
    "zapatilla-roja.webp": "Zapatillas",
    "zapatilla-blanca.webp": "Zapatillas",
}


def db():
    if "db" not in g:
        if database_url:
            from postgres import Postgres

            g.db = Postgres(database_url)
            g.db.execute("SET search_path TO cajaqr, pg_catalog")
            return g.db
        if deployed:
            abort(503, "Caja QR todavía no tiene una base configurada.")
        Path(app.instance_path).mkdir(exist_ok=True)
        g.db = sqlite3.connect(Path(app.instance_path) / "caja.sqlite3")
        g.db.row_factory = sqlite3.Row
        g.db.executescript("""
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL,
                unit INTEGER NOT NULL, stock INTEGER NOT NULL CHECK(stock >= 0)
            );
            CREATE TABLE IF NOT EXISTS categories (
                name TEXT NOT NULL UNIQUE, normalized_name TEXT PRIMARY KEY, icon TEXT NOT NULL DEFAULT 'box'
            );
            CREATE TABLE IF NOT EXISTS store_settings (
                id INTEGER PRIMARY KEY CHECK(id = 1), industry TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY, password_hash TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('admin', 'seller'))
            );
            CREATE TABLE IF NOT EXISTS sales (
                id INTEGER PRIMARY KEY, token TEXT UNIQUE NOT NULL,
                items TEXT NOT NULL, total INTEGER NOT NULL,
                receipt BLOB, delivered INTEGER NOT NULL DEFAULT 0,
                verified INTEGER NOT NULL DEFAULT 0,
                canceled INTEGER NOT NULL DEFAULT 0, seller TEXT, sold_on TEXT
            );
            CREATE TABLE IF NOT EXISTS sale_payments (
                id INTEGER PRIMARY KEY, sale_id INTEGER NOT NULL REFERENCES sales(id),
                amount INTEGER NOT NULL CHECK(amount > 0), receipt BLOB NOT NULL,
                fingerprint TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'verified', 'rejected')),
                UNIQUE(sale_id, fingerprint)
            );
        """)
        if "icon" not in {row["name"] for row in g.db.execute("PRAGMA table_info(categories)")}:
            with g.db as connection:
                lock_writes(connection, "categories")
                if "icon" not in {row["name"] for row in connection.execute("PRAGMA table_info(categories)")}:
                    connection.execute("ALTER TABLE categories ADD COLUMN icon TEXT NOT NULL DEFAULT 'box'")
        columns = {row["name"] for row in g.db.execute("PRAGMA table_info(products)")}
        if not {"size", "image", "category"} <= columns:
            migrate_products(g.db)
        sales_columns = {row["name"] for row in g.db.execute("PRAGMA table_info(sales)")}
        migrations = {"canceled": "INTEGER NOT NULL DEFAULT 0", "seller": "TEXT", "sold_on": "TEXT", "partial": "INTEGER NOT NULL DEFAULT 0"}
        if migrations.keys() - sales_columns:
            with g.db as connection:
                connection.execute("BEGIN IMMEDIATE")
                sales_columns = {row["name"] for row in connection.execute("PRAGMA table_info(sales)")}
                for column, definition in migrations.items():
                    if column not in sales_columns:
                        connection.execute(f"ALTER TABLE sales ADD COLUMN {column} {definition}")
        migrate_stores(g.db)
    return g.db


def migrate_products(connection):
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in connection.execute("PRAGMA table_info(products)")}
        for column in ("size", "image", "category"):
            if column not in columns:
                connection.execute(f"ALTER TABLE products ADD COLUMN {column} TEXT NOT NULL DEFAULT ''")
        if "category" not in columns:
            connection.executemany("INSERT INTO categories(name, normalized_name) VALUES (?, ?) ON CONFLICT DO NOTHING",
                                   [(name, name.casefold()) for name in set(DEMO_CATEGORIES.values())])
            connection.executemany("UPDATE products SET category = ? WHERE image = ?",
                                   [(name, image) for image, name in DEMO_CATEGORIES.items()])



def lock_writes(connection, *tables):
    if database_url:
        connection.lock(*tables)
    else:
        connection.execute("BEGIN IMMEDIATE")


@app.teardown_appcontext
def close_db(error):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


@app.cli.command("crear-usuarios")
def create_users():
    """Crear las cuatro cuentas iniciales sin modificar las existentes."""
    connection = db()
    existing = {row["username"] for row in connection.execute("SELECT username FROM users")}
    credentials = []
    for username, role in (("admin", "admin"), ("vendedor1", "seller"),
                           ("vendedor2", "seller"), ("vendedor3", "seller")):
        if username in existing:
            continue
        secret = os.environ.get("CAJA_PASSWORD") if role == "admin" else None
        secret = secret or secrets.token_urlsafe(12)
        with connection:
            created = connection.execute(
                "INSERT INTO users(username, password_hash, role) VALUES (?, ?, ?) ON CONFLICT DO NOTHING",
                (username, generate_password_hash(secret), role),
            ).rowcount
        if created:
            credentials.append((username, secret))
    for username, secret in credentials:
        click.echo(f"{username}  {secret}")
    if not credentials:
        click.echo("Las cuatro cuentas ya existen.")


@app.cli.command("crear-admin-neda")
@click.password_option(confirmation_prompt=True)
def create_platform_admin(password):
    if len(password) < 12:
        raise click.ClickException("Usá una contraseña de al menos 12 caracteres.")
    with db() as connection:
        created = connection.execute("""
            INSERT INTO platform_admin(id, password_hash) VALUES (1, ?) ON CONFLICT DO NOTHING
        """, (generate_password_hash(password),)).rowcount
    if not created:
        raise click.ClickException("La cuenta neda ya existe.")
    click.echo("Cuenta neda creada.")


@app.before_request
def protect_register():
    if deployed and (not database_url or not app.secret_key):
        abort(503, "Caja QR todavía no está configurada para el servidor.")
    username = session.get("username")
    g.user = None
    if session.get("platform"):
        if db().execute("SELECT 1 FROM platform_admin WHERE id = 1").fetchone():
            g.user = {"username": "neda", "role": "platform"}
            if request.endpoint not in {"platform", "logout", "static", "buyer", "buyer_receipt", "login"}:
                if request.endpoint == "register":
                    return redirect(url_for("platform"))
                abort(403)
    elif username:
        g.user = db().execute("""
            SELECT users.username, users.role, users.store_id, users.password_hash, stores.enabled
            FROM users JOIN stores ON stores.id = users.store_id WHERE users.username = ?
        """, (username,)).fetchone()
        if not g.user or session.get("password_version") != password_version(g.user):
            session.clear()
            g.user = None
        if g.user and not g.user["enabled"] and request.endpoint not in {"buyer", "buyer_receipt", "logout", "static", "login"}:
            abort(403, "El acceso de este comercio está suspendido. Contactá a NEDA.")
    if request.endpoint in {"register", "inventory", "sales_page", "sales_summary", "setup", "team", "platform"} and g.user is None:
        return redirect(url_for("login"))
    if request.endpoint in {"sales", "update_sale", "register_receipt", "products", "sale_qr", "employees", "categories", "review_payment", "partial_receipt"} and g.user is None:
        return "Iniciá sesión.", 401


def password_version(user):
    return hashlib.sha256(user["password_hash"].encode()).hexdigest()


def owns_sale(seller):
    return g.user["role"] == "admin" or seller == g.user["username"]


@app.route("/login", methods=["GET", "POST"])
def login():
    error = "La sesión anterior venció. Ingresá nuevamente." if request.args.get("retry") else None
    if request.method == "POST":
        if not valid_csrf():
            return redirect(url_for("login", retry=1), code=303)
        username = request.form.get("username", "").strip().lower()
        if username == "neda":
            user = db().execute("SELECT password_hash FROM platform_admin WHERE id = 1").fetchone()
            if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
                session.clear()
                session["platform"] = True
                return redirect(url_for("platform"), code=303)
            return render_template("login.html", error="Usuario o contraseña incorrectos."), 401
        user = db().execute("""
            SELECT users.username, users.password_hash, stores.enabled
            FROM users JOIN stores ON stores.id = users.store_id WHERE users.username = ?
        """, (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], request.form.get("password", "")):
            session.clear()
            if not user["enabled"]:
                return render_template("login.html", error="El acceso de este comercio está suspendido. Contactá a NEDA."), 403
            session["username"] = user["username"]
            session["password_version"] = password_version(user)
            return redirect(url_for("register"), code=303)
        error = "Usuario o contraseña incorrectos."
    return render_template("login.html", error=error)


@app.post("/salir")
def logout():
    check_csrf()
    session.clear()
    return redirect(url_for("login"), code=303)


@app.after_request
def private_response(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.context_processor
def csrf_context():
    return {"csrf_token": session.setdefault("csrf_token", secrets.token_urlsafe(32))}


def valid_csrf():
    expected = session.get("csrf_token")
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("csrf_token", "")
    return bool(expected and secrets.compare_digest(expected.encode(), supplied.encode()))


def check_csrf():
    if not valid_csrf():
        abort(403, "Volvé a abrir la página y reintentá la operación.")


@app.template_filter("money")
def money(cents):
    whole = f"{cents // 100:,}".replace(",", ".")
    return f"${whole},{cents % 100:02d}"


def price_in_cents(value):
    unit = Decimal(value.replace(",", "."))
    if not unit.is_finite() or not 0 < unit <= 100_000_000 or unit * 100 != int(unit * 100):
        raise ValueError
    return int(unit * 100)


PAYMENT_STATES = {"pending": "Pendiente", "paid": "Al día", "overdue": "Vencido"}


def new_account(connection, store_id, role):
    username = request.form.get("username", "").strip().lower()
    password = request.form.get("password", "")
    if username == "neda" or not re.fullmatch(r"[a-z0-9_.-]{3,40}", username):
        abort(400, "Elegí un usuario de 3 a 40 caracteres con letras, números, punto, guion o guion bajo.")
    if not 12 <= len(password) <= 128:
        abort(400, "La contraseña debe tener entre 12 y 128 caracteres.")
    created = connection.execute("""
        INSERT INTO users(username, password_hash, role, store_id)
        VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING
    """, (username, generate_password_hash(password), role, store_id)).rowcount
    if not created:
        abort(409, "Ese nombre de usuario ya está en uso.")


@app.route("/administracion", methods=["GET", "POST"])
def platform():
    if g.user["role"] != "platform":
        abort(403)
    connection = db()
    if request.method == "POST":
        check_csrf()
        raw_id = request.form.get("store_id", "")
        if raw_id and (not re.fullmatch(r"[0-9]{1,9}", raw_id) or int(raw_id) < 1):
            abort(400, "Comercio inválido.")
        store_id = int(raw_id) if raw_id else None
        name = request.form.get("name", "").strip()
        address = request.form.get("address", "").strip()
        industry = request.form.get("industry", "").strip()
        email = request.form.get("google_email", "").strip().lower() or None
        alias = request.form.get("transfer_alias", "").strip()
        status = request.form.get("payment_status", "pending")
        enabled = int(request.form.get("enabled") == "1")
        if not 1 <= len(name) <= 100 or len(address) > 180 or len(industry) > 80 or status not in PAYMENT_STATES:
            abort(400, "Revisá el establecimiento, la dirección, el rubro y el estado.")
        if email and (len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email)):
            abort(400, "Ingresá un correo de Google válido.")
        if alias and not re.fullmatch(r"[a-zA-Z0-9.-]{6,20}", alias):
            abort(400, "Revisá el alias de transferencia.")
        with connection:
            lock_writes(connection, "stores", "store_settings")
            if email and connection.execute(
                "SELECT 1 FROM stores WHERE google_email = ? AND id <> ?", (email, store_id or 0)
            ).fetchone():
                abort(409, "Ese correo ya está asignado a otro comercio.")
            fields = (name, address, email, alias, status, enabled)
            if store_id is None:
                store_id = connection.execute("""
                    INSERT INTO stores(name, address, google_email, transfer_alias, payment_status, enabled)
                    VALUES (?, ?, ?, ?, ?, ?) RETURNING id
                """, fields).fetchone()["id"]
                new_account(connection, store_id, "admin")
            else:
                changed = connection.execute("""
                    UPDATE stores SET name = ?, address = ?, google_email = ?, transfer_alias = ?,
                                      payment_status = ?, enabled = ? WHERE id = ?
                """, (*fields, store_id)).rowcount
                if not changed:
                    abort(404)
            if industry:
                connection.execute("""
                    INSERT INTO store_settings(id, industry, configured) VALUES (?, ?, 0)
                    ON CONFLICT(id) DO UPDATE SET industry = excluded.industry
                """, (store_id, industry))
        return redirect(url_for("platform", saved=1), code=303)
    stores = connection.execute("""
        SELECT stores.*, store_settings.industry FROM stores
        LEFT JOIN store_settings ON stores.id = store_settings.id ORDER BY LOWER(stores.name), stores.id
    """).fetchall()
    edit_id = request.args.get("editar", type=int)
    editing = next((store for store in stores if store["id"] == edit_id), None)
    if "editar" in request.args and editing is None:
        abort(404)
    return render_template("platform.html", stores=stores, editing=editing, payment_states=PAYMENT_STATES)


@app.route("/equipo", methods=["GET", "POST"])
def team():
    if g.user["role"] != "admin":
        abort(403)
    connection = db()
    if request.method == "POST":
        check_csrf()
        if request.form.get("action") == "reset_password":
            password = request.form.get("password", "")
            if not 12 <= len(password) <= 128:
                abort(400, "La contraseña debe tener entre 12 y 128 caracteres.")
            with connection:
                updated = connection.execute("""
                    UPDATE users SET password_hash = ?
                    WHERE username = ? AND store_id = ? AND role = 'seller'
                """, (generate_password_hash(password), request.form.get("username", ""),
                      g.user["store_id"])).rowcount
                if not updated:
                    abort(404, "No se encontró al vendedor en este comercio.")
            return redirect(url_for("team", password_reset=1), code=303)
        with connection:
            new_account(connection, g.user["store_id"], "seller")
        return redirect(url_for("team", saved=1), code=303)
    staff = connection.execute("""
        SELECT username, role FROM users WHERE store_id = ? ORDER BY role, username
    """, (g.user["store_id"],)).fetchall()
    return render_template("team.html", staff=staff)


CATEGORY_ICONS = {"box": "Caja", "shirt": "Ropa", "cup": "Comidas y bebidas",
                  "shoe": "Calzado", "bag": "Bolsa", "sparkle": "Servicios", "device": "Tecnología"}


@app.route("/configuracion", methods=["GET", "POST"])
def setup():
    if g.user["role"] != "admin":
        abort(403)
    connection = db()
    settings = connection.execute("SELECT industry FROM store_settings WHERE id = ?", (g.user["store_id"],)).fetchone()
    industry = settings["industry"] if settings else ""
    if request.method == "POST":
        check_csrf()
        industry = " ".join(request.form.get("industry", "").split())
        if not 1 <= len(industry) <= 80:
            return render_template("stock.html", setup=True, industry=industry,
                                   error="Ingresá un rubro de hasta 80 caracteres.",
                                   category_icons=CATEGORY_ICONS), 400
        with connection:
            connection.execute("""
                INSERT INTO store_settings(id, industry) VALUES (?, ?)
                ON CONFLICT(id) DO UPDATE SET industry = excluded.industry, configured = 1
            """, (g.user["store_id"], industry))
        if request.form.get("action") == "save":
            return redirect(url_for("setup", saved=1), code=303)
        return redirect(url_for("register"), code=303)
    return render_template("stock.html", setup=True, industry=industry, category_icons=CATEGORY_ICONS)


@app.get("/stock")
def inventory():
    return render_template("stock.html", category_icons=CATEGORY_ICONS)


@app.route("/api/categorias", methods=["GET", "POST"])
def categories():
    connection = db()
    if request.method == "GET":
        return jsonify([row["name"] for row in connection.execute(
            "SELECT name FROM categories WHERE store_id = ? ORDER BY LOWER(name), name", (g.user["store_id"],)
        )])
    if g.user["role"] != "admin":
        abort(403, "Solo el administrador puede crear categorías.")
    check_csrf()
    data = request.get_json(silent=True)
    name = data.get("name") if isinstance(data, dict) else None
    name = " ".join(name.split()) if isinstance(name, str) else ""
    if not 1 <= len(name) <= 48 or name.casefold() == "sin categoría":
        abort(400, "Ingresá un nombre de categoría de hasta 48 caracteres.")
    icon = data.get("icon", "box") if isinstance(data, dict) else "box"
    if not isinstance(icon, str) or icon not in CATEGORY_ICONS:
        abort(400, "Elegí un ícono de la lista.")
    with connection:
        lock_writes(connection, "categories")
        if connection.execute("SELECT COUNT(*) AS total FROM categories WHERE store_id = ?", (g.user["store_id"],)).fetchone()["total"] >= 10:
            abort(409, "Ya hay 10 categorías. Usá una de las existentes.")
        created = connection.execute("""
            INSERT INTO categories(name, normalized_name, icon, store_id) VALUES (?, ?, ?, ?) ON CONFLICT DO NOTHING
        """, (name, name.casefold(), icon, g.user["store_id"])).rowcount
        if not created:
            abort(409, "Ya existe una categoría con ese nombre.")
    return jsonify(name=name), 201


@app.route("/api/productos", methods=["GET", "POST"])
def products():
    connection = db()
    if request.method == "GET":
        return jsonify([dict(row) for row in connection.execute("""
            SELECT products.*, categories.icon AS category_icon
            FROM products LEFT JOIN categories ON categories.name = products.category AND categories.store_id = products.store_id
            WHERE products.store_id = ? ORDER BY products.name, products.id
        """, (g.user["store_id"],))])
    if g.user["role"] != "admin":
        abort(403, "Solo el administrador puede editar el stock.")
    check_csrf()
    data = request.get_json(silent=True)
    try:
        name = data["name"].strip()
        size = data.get("size", "").strip()
        unit = price_in_cents(data["price"])
        stock = data["stock"]
        product_id = data.get("id")
        category = data.get("category")
        if category is not None and not isinstance(category, str):
            raise ValueError
        if not 1 <= len(name) <= 100 or len(size) > 20 or type(stock) is not int or not 0 <= stock <= 1_000_000:
            raise ValueError
        if product_id is not None and (type(product_id) is not int or not 1 <= product_id <= 2**53 - 1):
            raise ValueError
    except (AttributeError, KeyError, TypeError, ValueError, InvalidOperation):
        abort(400, "Revisá el nombre, el precio y el stock.")
    with connection:
        lock_writes(connection, "products")
        if category and not connection.execute("SELECT 1 FROM categories WHERE name = ? AND store_id = ?", (category, g.user["store_id"])).fetchone():
            abort(400, "Elegí una categoría existente.")
        if product_id is None:
            connection.execute("INSERT INTO products(name, unit, stock, size, category, store_id) VALUES (?, ?, ?, ?, ?, ?)",
                               (name, unit, stock, size, category or "", g.user["store_id"]))
        else:
            previous = connection.execute("SELECT name, category FROM products WHERE id = ? AND store_id = ?", (product_id, g.user["store_id"])).fetchone()
            if previous is None:
                abort(404, "No encontramos ese producto.")
            category = previous["category"] if category is None else category
            expected_stock = data.get("expectedStock")
            updated = connection.execute("""
                UPDATE products SET name = ?, unit = ?, stock = ?, size = ?, category = ?
                WHERE id = ? AND stock = ? AND store_id = ?
            """, (name, unit, stock, size, category, product_id, expected_stock, g.user["store_id"])).rowcount
            if not updated:
                abort(409, "El stock cambió. Recargá la pantalla antes de guardar.")
            if category != previous["category"]:
                connection.execute("UPDATE products SET category = ? WHERE name = ? AND category = ? AND store_id = ?",
                                   (category, previous["name"], previous["category"], g.user["store_id"]))
    return "", 204



@app.get("/")
def register():
    if g.user["role"] == "admin" and not db().execute("SELECT 1 FROM store_settings WHERE id = ? AND configured = 1", (g.user["store_id"],)).fetchone():
        return redirect(url_for("setup"))
    return render_template("register.html")


@app.get("/ventas")
def sales_page():
    return render_template("sales.html")


@app.get("/resumen")
def sales_summary():
    if g.user["role"] != "admin":
        abort(403, "El resumen está disponible para el administrador.")
    return render_template("summary.html")


@app.get("/api/empleados")
def employees():
    if g.user["role"] != "admin":
        abort(403)
    return jsonify([row["username"] for row in db().execute("SELECT username FROM users WHERE store_id = ? ORDER BY username", (g.user["store_id"],))])


def payment_details(connection, sale_id):
    return [dict(row) for row in connection.execute("""
        SELECT id, amount, status FROM sale_payments WHERE sale_id = ? ORDER BY id
    """, (sale_id,))]


def paid_amount(payments):
    return sum(payment["amount"] for payment in payments if payment["status"] == "verified")


@app.route("/api/ventas", methods=["GET", "POST"])
def sales():
    connection = db()
    if request.method == "GET":
        rows = connection.execute("""
            SELECT id, token, total, receipt IS NOT NULL AS received, delivered, verified, items, seller, sold_on, partial
            FROM sales WHERE store_id = ? AND canceled = 0 AND (? OR seller = ?) ORDER BY id DESC
        """, (g.user["store_id"], g.user["role"] == "admin", g.user["username"])).fetchall()
        payments_by_sale = {}
        if any(row["partial"] for row in rows):
            for row in connection.execute("""
                SELECT sale_payments.sale_id, sale_payments.id, amount, status
                FROM sale_payments JOIN sales ON sales.id = sale_payments.sale_id
                WHERE sales.store_id = ? AND sales.canceled = 0 AND (? OR sales.seller = ?)
                ORDER BY sale_payments.id
            """, (g.user["store_id"], g.user["role"] == "admin", g.user["username"])):
                payment = dict(row)
                payments_by_sale.setdefault(payment.pop("sale_id"), []).append(payment)
        results = []
        for row in rows:
            sale = dict(row)
            sale["items"] = json.loads(sale["items"])
            sale["link"] = public_url + url_for("buyer", token=sale.pop("token"))
            if sale["partial"]:
                sale["payments"] = payments_by_sale.get(sale["id"], [])
                sale["paid"] = paid_amount(sale["payments"])
                sale["received"] = any(payment["status"] != "rejected" for payment in sale["payments"])
            results.append(sale)
        return jsonify(results)
    check_csrf()
    payload = request.get_json(silent=True)
    partial = False
    amount = None
    raw = payload
    if isinstance(payload, dict):
        raw = payload.get("items", [])
        partial = payload.get("partial", False)
        if type(partial) is not bool:
            abort(400, "Modo de cobro inválido.")
        if "amount" in payload:
            try:
                amount = price_in_cents(payload["amount"])
            except (AttributeError, TypeError, ValueError, InvalidOperation):
                abort(400, "Ingresá un importe válido.")
    if not isinstance(raw, list) or len(raw) > 50 or (bool(raw) == (amount is not None)):
        abort(400, "Cargá entre 1 y 50 ítems o ingresá un importe sin productos.")
    quantities = {}
    for item in raw:
        if not isinstance(item, dict):
            abort(400, "Formato de ítem incorrecto.")
        product_id, quantity = item.get("id"), item.get("quantity")
        if type(product_id) is not int or not 1 <= product_id <= 2**53 - 1 or type(quantity) is not int or not 1 <= quantity <= 999:
            abort(400, "Revisá la cantidad de cada producto.")
        quantities[product_id] = quantities.get(product_id, 0) + quantity
    items = []
    for product_id, quantity in quantities.items():
        product = connection.execute("SELECT * FROM products WHERE id = ? AND store_id = ?", (product_id, g.user["store_id"])).fetchone()
        if product is None or quantity > product["stock"] or quantity > 999:
            abort(409, "Revisá las cantidades disponibles en stock.")
        items.append({"product_id": product_id, "name": product["name"], "size": product["size"],
                      "quantity": quantity, "unit": product["unit"], "category": product["category"]})
    token = secrets.token_urlsafe(24)
    total = amount if amount is not None else sum(item["quantity"] * item["unit"] for item in items)
    with connection:
        sale_id = connection.execute(
            "INSERT INTO sales(token, items, total, seller, sold_on, partial, store_id) VALUES (?, ?, ?, ?, ?, ?, ?) RETURNING id",
            (token, json.dumps(items), total, g.user["username"],
             datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date().isoformat(), int(partial), g.user["store_id"]),
        ).fetchone()["id"]
        payload = qr_payload(sale_id, token, items, total)
    return jsonify(payload), 201


def qr_payload(sale_id, token, items, total):
    link = public_url + url_for("buyer", token=token)
    with io.BytesIO() as image:
        qrcode.make(link).save(image, format="PNG")
        qr = base64.b64encode(image.getvalue()).decode()
    return {"id": sale_id, "link": link, "qr": qr, "items": items, "total": total}


@app.get("/api/ventas/<int:sale_id>/qr")
def sale_qr(sale_id):
    sale = db().execute("""
        SELECT token, items, total, seller, partial, verified, receipt IS NOT NULL AS received
        FROM sales WHERE id = ? AND canceled = 0 AND store_id = ?
    """, (sale_id, g.user["store_id"])).fetchone()
    if sale is None or not owns_sale(sale["seller"]):
        abort(404, "No encontramos esa venta.")
    if sale["verified"] or (sale["received"] and not sale["partial"]):
        abort(409, "La venta ya no admite nuevos comprobantes.")
    return jsonify(qr_payload(sale_id, sale["token"], json.loads(sale["items"]), sale["total"]))


@app.post("/api/ventas/<int:sale_id>/<action>")
def update_sale(sale_id, action):
    check_csrf()
    if action not in {"entregar", "verificar", "cancelar"}:
        abort(404)
    with db() as connection:
        lock_writes(connection, "products", "sales")
        sale = connection.execute(
            """SELECT items, delivered, verified, canceled, seller, partial, receipt IS NOT NULL AS received
               FROM sales WHERE id = ? AND store_id = ?""", (sale_id, g.user["store_id"])
        ).fetchone()
        if sale is None or not owns_sale(sale["seller"]):
            abort(404, "No encontramos esa venta.")
        if action == "cancelar":
            if sale["canceled"]:
                return "", 204
            if sale["verified"] or (sale["partial"] and paid_amount(payment_details(connection, sale_id))):
                abort(409, "La venta ya tiene pagos verificados.")
            if sale["delivered"]:
                for item in json.loads(sale["items"]):
                    changed = connection.execute(
                        "UPDATE products SET stock = stock + ? WHERE id = ? AND store_id = ?",
                        (item["quantity"], item["product_id"], g.user["store_id"]),
                    ).rowcount
                    if not changed:
                        abort(409, "No se pudo reponer el stock de la venta.")
            connection.execute("UPDATE sales SET canceled = 1 WHERE id = ?", (sale_id,))
            return "", 204
        if sale["canceled"]:
            abort(410, "Esta venta fue cancelada.")
        if sale["partial"]:
            if action == "verificar" or not sale["verified"]:
                abort(409, "Confirmá los pagos parciales hasta cubrir el total.")
        elif not sale["received"]:
            abort(409, "La venta todavía no tiene comprobante.")
        if action == "verificar":
            connection.execute("UPDATE sales SET verified = 1 WHERE id = ?", (sale_id,))
        elif not sale["delivered"]:
            for item in json.loads(sale["items"]):
                quantity = item["quantity"]
                changed = connection.execute("""
                    UPDATE products SET stock = stock - ? WHERE id = ? AND stock >= ? AND store_id = ?
                """, (quantity, item["product_id"], quantity, g.user["store_id"])).rowcount
                if not changed:
                    abort(409, f"Stock insuficiente para entregar {item['name']}.")
            connection.execute("UPDATE sales SET delivered = 1 WHERE id = ?", (sale_id,))
    return "", 204


@app.post("/api/ventas/<int:sale_id>/pagos/<int:payment_id>/<decision>")
def review_payment(sale_id, payment_id, decision):
    check_csrf()
    if decision not in {"verificar", "rechazar"}:
        abort(404)
    with db() as connection:
        lock_writes(connection, "sales", "sale_payments")
        sale = connection.execute("""
            SELECT seller, total, partial FROM sales WHERE id = ? AND canceled = 0 AND store_id = ?
        """, (sale_id, g.user["store_id"])).fetchone()
        if not sale or not sale["partial"] or not owns_sale(sale["seller"]):
            abort(404)
        payments = payment_details(connection, sale_id)
        payment = next((item for item in payments if item["id"] == payment_id), None)
        if not payment:
            abort(404)
        target = "verified" if decision == "verificar" else "rejected"
        if payment["status"] == target:
            return "", 204
        if payment["status"] != "pending":
            abort(409, "Ese comprobante ya fue revisado.")
        amount = payment["amount"]
        if target == "verified":
            data = request.get_json(silent=True)
            try:
                amount = price_in_cents(data["amount"])
            except (AttributeError, KeyError, TypeError, ValueError, InvalidOperation):
                abort(400, "Ingresá el importe acreditado.")
            confirmed = paid_amount(payments) + amount
            if confirmed > sale["total"]:
                abort(409, "El importe supera el saldo pendiente.")
            if confirmed == sale["total"]:
                connection.execute("UPDATE sales SET verified = 1 WHERE id = ?", (sale_id,))
        connection.execute("UPDATE sale_payments SET amount = ?, status = ? WHERE id = ?",
                           (amount, target, payment_id))
    return "", 204


@app.get("/api/ventas/<int:sale_id>/pagos/<int:payment_id>/comprobante")
def partial_receipt(sale_id, payment_id):
    row = db().execute("""
        SELECT sales.seller, sale_payments.receipt FROM sale_payments
        JOIN sales ON sales.id = sale_payments.sale_id
        WHERE sales.id = ? AND sales.canceled = 0 AND sale_payments.id = ? AND sales.store_id = ?
    """, (sale_id, payment_id, g.user["store_id"])).fetchone()
    if not row or not owns_sale(row["seller"]):
        abort(404)
    return Response(row["receipt"], mimetype="image/jpeg")


def find_sale(token):
    sale = db().execute(
        """SELECT sales.id, items, total, canceled, partial, verified, receipt IS NOT NULL AS received,
                  store_id, stores.enabled, stores.transfer_alias
           FROM sales JOIN stores ON stores.id = sales.store_id WHERE token = ?""", (token,)
    ).fetchone()
    if sale is None:
        abort(404, "No encontramos esa venta.")
    if sale["canceled"] or not sale["enabled"]:
        abort(410, "Esta venta ya no está disponible.")
    return sale


@app.route("/v/<token>", methods=["GET", "POST"])
def buyer(token):
    sale = find_sale(token)
    error = None
    payments = payment_details(db(), sale["id"]) if sale["partial"] else []
    balance = sale["total"] - paid_amount(payments)
    if request.method == "POST":
        check_csrf()
        if sale["verified"] or (sale["received"] and not sale["partial"]):
            return Response(status=303, headers={"Location": url_for("buyer", token=token)})
        upload = request.files.get("receipt")
        if sale["partial"]:
            try:
                amount = price_in_cents(request.form.get("amount", ""))
                if amount > balance:
                    raise ValueError
            except (ValueError, InvalidOperation):
                error = "Ingresá el importe transferido hasta el saldo pendiente."
        try:
            if error:
                raise ValueError
            if upload is None:
                raise ValueError
            with Image.open(upload.stream, formats=["JPEG", "PNG", "WEBP"]) as source:
                if source.width * source.height > Image.MAX_IMAGE_PIXELS:
                    raise ValueError
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((2600, 2600))
                with io.BytesIO() as output:
                    image.save(output, "JPEG", quality=90)
                    receipt = output.getvalue()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            error = error or "Elegí una captura JPG, PNG o WebP válida."
        else:
            with db() as connection:
                if sale["partial"]:
                    lock_writes(connection, "sales", "sale_payments")
                    current = find_sale(token)
                    remaining = current["total"] - paid_amount(payment_details(connection, sale["id"]))
                    if amount > remaining:
                        abort(409, "El saldo cambió. Volvé a abrir la venta antes de enviar la captura.")
                    fingerprint = hashlib.sha256(receipt).hexdigest()
                    connection.execute("""
                        INSERT INTO sale_payments(sale_id, amount, receipt, fingerprint) VALUES (?, ?, ?, ?)
                        ON CONFLICT(sale_id, fingerprint) DO NOTHING
                    """, (sale["id"], amount, receipt, fingerprint))
                else:
                    connection.execute("UPDATE sales SET receipt = ? WHERE id = ? AND receipt IS NULL AND canceled = 0 AND EXISTS (SELECT 1 FROM stores WHERE stores.id = sales.store_id AND stores.enabled = 1)",
                                       (receipt, sale["id"]))
            return redirect(url_for("buyer", token=token, enviado=1) if sale["partial"]
                            else url_for("buyer", token=token), code=303)
    return render_template("buyer.html", sale=sale, items=json.loads(sale["items"]),
                           upload_limit=4 if deployed else 6,
                           transfer_alias=sale["transfer_alias"] or (os.environ.get("CAJA_TRANSFER_ALIAS", "").strip() if sale["store_id"] == 1 else ""),
                           token=token, error=error, balance=balance, paid=sale["total"] - balance,
                           upload_sent=request.args.get("enviado") == "1"), 400 if error else 200


def receipt_for(sale_id):
    row = db().execute("SELECT receipt FROM sales WHERE id = ?", (sale_id,)).fetchone()
    if not row or row["receipt"] is None:
        abort(404)
    return Response(row["receipt"], mimetype="image/jpeg")


@app.get("/v/<token>/comprobante")
def buyer_receipt(token):
    return receipt_for(find_sale(token)["id"])


@app.get("/api/ventas/<int:sale_id>/comprobante")
def register_receipt(sale_id):
    sale = db().execute("SELECT seller FROM sales WHERE id = ? AND canceled = 0 AND store_id = ?", (sale_id, g.user["store_id"])).fetchone()
    if sale is None or not owns_sale(sale["seller"]):
        abort(404)
    return receipt_for(sale_id)
