"""Upgrade a local Caja QR database while preserving the original store."""


def migrate_stores(connection):
    if "store_id" in {row["name"] for row in connection.execute("PRAGMA table_info(users)")}:
        return

    with connection:
        connection.execute("BEGIN IMMEDIATE")
        if "store_id" in {row["name"] for row in connection.execute("PRAGMA table_info(users)")}:
            return
        connection.execute("""
            CREATE TABLE stores (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, address TEXT NOT NULL DEFAULT '',
                google_email TEXT UNIQUE, transfer_alias TEXT NOT NULL DEFAULT '',
                payment_status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(payment_status IN ('pending','paid','overdue')),
                enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1))
            )
        """)
        connection.execute("INSERT INTO stores(id, name) VALUES (1, 'Comercio inicial')")
        connection.execute("""
            CREATE TABLE platform_admin (id INTEGER PRIMARY KEY CHECK(id = 1), password_hash TEXT NOT NULL)
        """)
        for table in ("users", "products", "sales"):
            connection.execute(f"ALTER TABLE {table} ADD COLUMN store_id INTEGER NOT NULL DEFAULT 1")
        connection.execute("ALTER TABLE categories RENAME TO old_categories")
        connection.execute("""
            CREATE TABLE categories (
                name TEXT NOT NULL, normalized_name TEXT NOT NULL, icon TEXT NOT NULL DEFAULT 'box',
                store_id INTEGER NOT NULL DEFAULT 1 REFERENCES stores(id),
                PRIMARY KEY(store_id, normalized_name), UNIQUE(store_id, name)
            )
        """)
        connection.execute("INSERT INTO categories(name, normalized_name, icon) SELECT name, normalized_name, icon FROM old_categories")
        connection.execute("DROP TABLE old_categories")
        connection.execute("ALTER TABLE store_settings RENAME TO old_store_settings")
        connection.execute("""
            CREATE TABLE store_settings (
                id INTEGER PRIMARY KEY REFERENCES stores(id), industry TEXT NOT NULL,
                configured INTEGER NOT NULL DEFAULT 1
            )
        """)
        connection.execute("INSERT INTO store_settings(id, industry) SELECT id, industry FROM old_store_settings")
        connection.execute("DROP TABLE old_store_settings")
