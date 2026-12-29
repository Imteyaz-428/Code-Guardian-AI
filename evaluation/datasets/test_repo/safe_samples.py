import sqlite3


def safe_sql_query(user_id):
    # TC06: Parameterized SQL query
    conn = sqlite3.connect(":memory:")
    cur = conn.cursor()
    cur.execute("SELECT * FROM users WHERE id = ?", (user_id,))
    return cur.fetchall()


def simple_helper(a, b):
    # TC07: Low-complexity helper function
    return a + b


def well_structured_greet(name):
    # TC10: Safe, clean Python function
    if not isinstance(name, str) or not name.strip():
        return "Hello, guest!"
    return f"Hello, {name.strip()}!"