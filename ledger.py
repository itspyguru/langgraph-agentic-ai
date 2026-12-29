"""ep05: the fake airline and payment gateway, now keeping their records in Postgres.

Why: a paused booking can be resumed later, even by another process, so the records must outlive the process.
And when LangGraph resumes after interrupt(), the node runs again from its first line. Anything that node did
before interrupt() happens twice, unless the call carries an idempotency key: the same key returns the
first result instead of doing it again."""
import psycopg
from psycopg.rows import dict_row

import tools
from memory import DB_URL

TABLES = [
    """CREATE TABLE IF NOT EXISTS holds (
        id SERIAL PRIMARY KEY,
        idem_key TEXT UNIQUE,
        booking TEXT NOT NULL,
        flight_id TEXT NOT NULL,
        fare_class TEXT NOT NULL,
        traveller_id TEXT NOT NULL,
        amount INTEGER NOT NULL,
        released BOOLEAN NOT NULL DEFAULT false,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS payments (
        id SERIAL PRIMARY KEY,
        idem_key TEXT UNIQUE,
        hold_id INTEGER NOT NULL REFERENCES holds (id),
        amount INTEGER NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    """CREATE TABLE IF NOT EXISTS emails (
        id SERIAL PRIMARY KEY,
        idem_key TEXT UNIQUE,
        to_address TEXT NOT NULL,
        subject TEXT NOT NULL,
        body TEXT NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
    # ep23: a saga's compensation for a payment
    """CREATE TABLE IF NOT EXISTS refunds (
        id SERIAL PRIMARY KEY,
        idem_key TEXT UNIQUE,
        payment_id INTEGER NOT NULL REFERENCES payments (id),
        amount INTEGER NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )""",
]


def connect():
    return psycopg.connect(DB_URL, autocommit=True, row_factory=dict_row)


def setup():
    with connect() as conn:
        for table in TABLES:
            conn.execute(table)


def find(conn, table, key):
    """The row an earlier call with this idempotency key made, or None."""
    if key is None:
        return None
    return conn.execute(f"SELECT * FROM {table} WHERE idem_key = %s", (key,)).fetchone()


def hold_seat(booking, flight_id, fare_class, traveller_id, key=None):
    """Hold a seat. Called again with the same key, it returns the first hold instead of a second one."""
    amount = tools.FLIGHTS[flight_id]["fares"][fare_class]["price"]
    with connect() as conn:
        earlier = find(conn, "holds", key)
        if earlier is not None:
            return {"hold_id": f"H-{earlier['id']}", "amount": earlier["amount"], "repeated": True}
        row = conn.execute(
            """INSERT INTO holds (idem_key, booking, flight_id, fare_class, traveller_id, amount)
               VALUES (%s, %s, %s, %s, %s, %s) RETURNING id""",
            (key, booking, flight_id, fare_class, traveller_id, amount),
        ).fetchone()
    return {"hold_id": f"H-{row['id']}", "amount": amount, "repeated": False}


def release_hold(hold_id):
    """Give the seat back, and forget its key: if the same seat is asked for again, that's a new hold."""
    with connect() as conn:
        conn.execute("UPDATE holds SET released = true, idem_key = NULL WHERE id = %s",
                     (int(hold_id.removeprefix("H-")),))


def pay_for_hold(hold_id, key=None):
    """Charge for a hold (fake). The same key never charges twice."""
    with connect() as conn:
        earlier = find(conn, "payments", key)
        if earlier is not None:
            return {"payment_id": f"PAY-{earlier['id']}", "amount": earlier["amount"], "repeated": True}
        hold = conn.execute("SELECT * FROM holds WHERE id = %s", (int(hold_id.removeprefix("H-")),)).fetchone()
        row = conn.execute(
            "INSERT INTO payments (idem_key, hold_id, amount) VALUES (%s, %s, %s) RETURNING id",
            (key, hold["id"], hold["amount"]),
        ).fetchone()
    return {"payment_id": f"PAY-{row['id']}", "amount": hold["amount"], "repeated": False}


def send_email(to, subject, body, key=None):
    with connect() as conn:
        if find(conn, "emails", key) is not None:
            return {"sent": False, "repeated": True}
        conn.execute(
            "INSERT INTO emails (idem_key, to_address, subject, body) VALUES (%s, %s, %s, %s)",
            (key, to, subject, body),
        )
    return {"sent": True, "repeated": False}


def holds_for(booking):
    """Every hold made for one booking, oldest first."""
    with connect() as conn:
        return conn.execute("SELECT * FROM holds WHERE booking = %s ORDER BY id", (booking,)).fetchall()


def refund_payment(payment_id, key=None):
    """ep23: give the money back. The same key never refunds twice."""
    with connect() as conn:
        earlier = find(conn, "refunds", key)
        if earlier is not None:
            return {"refund_id": f"RF-{earlier['id']}", "amount": earlier["amount"], "repeated": True}
        payment = conn.execute("SELECT * FROM payments WHERE id = %s",
                               (int(payment_id.removeprefix("PAY-")),)).fetchone()
        row = conn.execute("INSERT INTO refunds (idem_key, payment_id, amount) VALUES (%s, %s, %s) RETURNING id",
                           (key, payment["id"], payment["amount"])).fetchone()
    return {"refund_id": f"RF-{row['id']}", "amount": payment["amount"], "repeated": False}


def saga_records(booking):
    """ep23: what really happened for one booking: holds, payments, refunds."""
    with connect() as conn:
        holds = conn.execute("SELECT id, released FROM holds WHERE booking = %s ORDER BY id", (booking,)).fetchall()
        payments = conn.execute("""SELECT p.id, p.amount FROM payments p JOIN holds h ON h.id = p.hold_id
                                   WHERE h.booking = %s ORDER BY p.id""", (booking,)).fetchall()
        refunds = conn.execute("""SELECT r.id, r.amount FROM refunds r JOIN payments p ON p.id = r.payment_id
                                  JOIN holds h ON h.id = p.hold_id WHERE h.booking = %s ORDER BY r.id""",
                               (booking,)).fetchall()
    return {"holds": holds, "payments": payments, "refunds": refunds}
