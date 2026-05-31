import sqlite3
import os
from config import DATABASE

SCHEMA = """
CREATE TABLE IF NOT EXISTS partners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS containers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    container_no TEXT NOT NULL,
    arrival_date DATE,
    status TEXT DEFAULT '在途',
    notes TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS container_partners (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    container_id INTEGER NOT NULL REFERENCES containers(id) ON DELETE CASCADE,
    partner_id INTEGER NOT NULL REFERENCES partners(id) ON DELETE CASCADE,
    share_ratio REAL DEFAULT 0,
    UNIQUE(container_id, partner_id)
);

CREATE TABLE IF NOT EXISTS goods (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    container_id INTEGER NOT NULL REFERENCES containers(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    spec TEXT DEFAULT '',
    purchase_price REAL DEFAULT 0,
    quantity REAL DEFAULT 0,
    sold_quantity REAL DEFAULT 0,
    notes TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS expense_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    container_id INTEGER NOT NULL REFERENCES containers(id) ON DELETE CASCADE,
    category_id INTEGER NOT NULL REFERENCES expense_categories(id),
    amount REAL NOT NULL DEFAULT 0,
    date DATE,
    notes TEXT DEFAULT '',
    image_path TEXT DEFAULT '',
    status TEXT DEFAULT '待处理',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sales_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no TEXT,
    customer_name TEXT NOT NULL,
    order_date DATE,
    total_amount REAL DEFAULT 0,
    status TEXT DEFAULT '草稿',
    confirmed_at TIMESTAMP,
    notes TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sales_order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES sales_orders(id) ON DELETE CASCADE,
    goods_id INTEGER NOT NULL REFERENCES goods(id),
    container_id INTEGER NOT NULL REFERENCES containers(id),
    quantity REAL NOT NULL DEFAULT 0,
    unit_price REAL NOT NULL DEFAULT 0,
    subtotal REAL DEFAULT 0,
    pieces INTEGER DEFAULT 0,
    unit TEXT DEFAULT ''
);





CREATE TABLE IF NOT EXISTS company_expense_categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    sort_order INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS company_expenses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL REFERENCES company_expense_categories(id),
    amount REAL NOT NULL DEFAULT 0,
    date DATE NOT NULL,
    notes TEXT DEFAULT '',
    image_path TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    phone TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS salespeople (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    phone TEXT DEFAULT '',
    notes TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS partner_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS group_members (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    group_id INTEGER NOT NULL REFERENCES partner_groups(id) ON DELETE CASCADE,
    partner_id INTEGER NOT NULL REFERENCES partners(id) ON DELETE CASCADE,
    UNIQUE(group_id, partner_id)
);

CREATE TABLE IF NOT EXISTS container_groups (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    container_id INTEGER NOT NULL REFERENCES containers(id) ON DELETE CASCADE,
    group_id INTEGER NOT NULL REFERENCES partner_groups(id) ON DELETE CASCADE,
    UNIQUE(container_id, group_id)
);
"""
DEFAULT_CATEGORIES = [
    ('提货费', 1),
    ('工人搬运费', 2),
    ('报关费', 3),
    ('运输费', 4),
    ('招待费', 5),
    ('港杂费', 6),
    ('商检费', 7),
    ('仓储费', 8),
    ('其他', 99),
]

DEFAULT_COMPANY_CATEGORIES = [('工人工资', 1), ('清关费', 2), ('运费', 3), ('招待费用', 4), ('货款', 5), ('报关费', 6), ('办公费用', 7), ('水电物业', 8), ('通讯网络', 9), ('差旅交通', 10), ('其他', 99)]



def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    conn = get_db()
    cursor = conn.cursor()
    cursor.executescript(SCHEMA)
    # Migrations for existing tables
    # Add pieces to sales_order_items if missing
    try:
        cursor.execute("ALTER TABLE sales_order_items ADD COLUMN pieces INTEGER DEFAULT 0")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE sales_order_items ADD COLUMN unit TEXT DEFAULT ''")
    except Exception:
        pass
    # Add final_total to sales_orders if missing
    try:
        cursor.execute("ALTER TABLE sales_orders ADD COLUMN final_total REAL")
    except Exception:
        pass
    # Add salesperson and receiver to sales_orders if missing
    try:
        cursor.execute("ALTER TABLE sales_orders ADD COLUMN salesperson TEXT DEFAULT ''")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE sales_orders ADD COLUMN receiver TEXT DEFAULT ''")
    except Exception:
        pass
    # Add payment_status and confirmed_amount to sales_orders if missing
    try:
        cursor.execute("ALTER TABLE sales_orders ADD COLUMN payment_status TEXT DEFAULT '未付款'")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE sales_orders ADD COLUMN confirmed_amount REAL")
    except Exception:
        pass
    # Insert default expense categories if empty
    cursor.execute("SELECT COUNT(*) FROM expense_categories")
    if cursor.fetchone()[0] == 0:
        for name, sort in DEFAULT_CATEGORIES:
            cursor.execute(
                "INSERT INTO expense_categories (name, sort_order) VALUES (?, ?)",
                (name, sort)
            )
    
    # Migrations for partner groups - auto-create groups from existing container_partners
    try:
        cursor.execute("SELECT COUNT(*) FROM partner_groups")
        if cursor.fetchone()[0] == 0:
            rows = cursor.execute("""
                SELECT cp.container_id,
                       GROUP_CONCAT(cp.partner_id) as pids,
                       GROUP_CONCAT(p.name, ' + ') as gname
                FROM container_partners cp
                JOIN partners p ON cp.partner_id = p.id
                GROUP BY cp.container_id
            """).fetchall()
            for row in rows:
                if row['container_id']:
                    cursor.execute(
                        "INSERT INTO partner_groups (name) VALUES (?)",
                        [row['gname']]
                    )
                    gid = cursor.lastrowid
                    for pid in row['pids'].split(','):
                        cursor.execute(
                            "INSERT INTO group_members (group_id, partner_id) VALUES (?, ?)",
                            [gid, int(pid)]
                        )
                    cursor.execute(
                        "INSERT INTO container_groups (container_id, group_id) VALUES (?, ?)",
                        [row['container_id'], gid]
                    )
    except Exception as e:
        pass
    
    # Add customer_id to sales_orders if missing
    try:
        cursor.execute("ALTER TABLE sales_orders ADD COLUMN customer_id INTEGER REFERENCES customers(id)")
    except Exception:
        pass
    
    # Extract unique salesperson names into salespeople table
    try:
        cursor.execute("SELECT COUNT(*) FROM salespeople")
        if cursor.fetchone()[0] == 0:
            rows = cursor.execute("SELECT DISTINCT salesperson FROM sales_orders WHERE salesperson IS NOT NULL AND salesperson != ''").fetchall()
            for row in rows:
                try:
                    cursor.execute("INSERT INTO salespeople (name) VALUES (?)", [row['salesperson']])
                except Exception:
                    pass
    except Exception:
        pass
    
    # Add image_path to goods if missing
    try:
        cursor.execute("ALTER TABLE goods ADD COLUMN image_path TEXT DEFAULT ''")
    except Exception:
        pass
    
    # Insert default company expense categories if empty
    cursor.execute("SELECT COUNT(*) FROM company_expense_categories")
    if cursor.fetchone()[0] == 0:
        for name, sort in DEFAULT_COMPANY_CATEGORIES:
            cursor.execute(
                "INSERT INTO company_expense_categories (name, sort_order) VALUES (?, ?)",
                (name, sort)
            )
    
    # Add group_id to company_expenses if missing
    try:
        cursor.execute("ALTER TABLE company_expenses ADD COLUMN group_id INTEGER REFERENCES partner_groups(id)")
    except Exception:
        pass
    conn.commit()
    conn.close()
