"""SQLite database layer for the Travel Expense Calculator application."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "travel_expenses.db")

CATEGORIES: tuple[str, ...] = (
    "Transportation",
    "Accommodation",
    "Food",
    "Shopping",
    "Entertainment",
    "Other Expenses",
)

PAYMENT_METHODS: tuple[str, ...] = ("Cash", "UPI", "Card")

CATEGORY_COLORS: dict[str, str] = {
    "Transportation": "#38BDF8",
    "Accommodation": "#0B1F3A",
    "Food": "#10B981",
    "Shopping": "#F59E0B",
    "Entertainment": "#8B5CF6",
    "Other Expenses": "#64748B",
}


def get_db_path() -> str:
    """Return the configured SQLite database file path."""
    return os.environ.get("TRAVEL_EXPENSE_DB", DEFAULT_DB_PATH)


@contextmanager
def get_connection(db_path: str | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with Row factory and foreign keys enabled."""
    conn = sqlite3.connect(db_path or get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db(db_path: str | None = None) -> None:
    """Create database tables and indexes if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS trips (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                destination TEXT NOT NULL,
                start_date TEXT NOT NULL,
                end_date TEXT NOT NULL,
                budget REAL NOT NULL DEFAULT 0 CHECK (budget >= 0),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                trip_id INTEGER NOT NULL,
                trip_name TEXT NOT NULL,
                destination TEXT NOT NULL,
                travel_date TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                amount REAL NOT NULL CHECK (amount > 0),
                payment_method TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (trip_id) REFERENCES trips(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_expenses_trip_id ON expenses(trip_id);
            CREATE INDEX IF NOT EXISTS idx_expenses_category ON expenses(category);
            CREATE INDEX IF NOT EXISTS idx_expenses_travel_date ON expenses(travel_date);
            """
        )


def _compute_trip_metrics(row: sqlite3.Row) -> dict[str, Any]:
    """Attach calculated budget utilization and warning flags to a trip row."""
    trip = dict(row)
    budget = float(trip["budget"] or 0.0)
    spent = float(trip["total_spent"] or 0.0)
    remaining = budget - spent

    if budget > 0:
        utilization = round((spent / budget) * 100, 1)
    elif spent > 0:
        utilization = 100.0
    else:
        utilization = 0.0

    is_over_budget = spent > budget
    is_near_limit = (not is_over_budget) and budget > 0 and utilization >= 80.0

    trip["budget"] = budget
    trip["total_spent"] = spent
    trip["remaining_balance"] = remaining
    trip["utilization_pct"] = utilization
    trip["bar_width_pct"] = min(utilization, 100.0)
    trip["is_over_budget"] = is_over_budget
    trip["is_near_limit"] = is_near_limit
    trip["over_amount"] = max(spent - budget, 0.0)
    return trip


def create_trip(
    name: str,
    destination: str,
    start_date: str,
    end_date: str,
    budget: float,
    db_path: str | None = None,
) -> int:
    """Insert a new trip record and return its ID."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO trips (name, destination, start_date, end_date, budget)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name.strip(), destination.strip(), start_date, end_date, float(budget)),
        )
        return int(cur.lastrowid)


def get_trip_by_id(trip_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    """Fetch a single trip along with its aggregated expense totals."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                t.*,
                COALESCE(SUM(e.amount), 0) AS total_spent,
                COUNT(e.id) AS expense_count
            FROM trips t
            LEFT JOIN expenses e ON e.trip_id = t.id
            WHERE t.id = ?
            GROUP BY t.id
            """,
            (trip_id,),
        ).fetchone()
        return _compute_trip_metrics(row) if row else None


def find_trip_by_name(name: str, db_path: str | None = None) -> dict[str, Any] | None:
    """Find an existing trip by case-insensitive exact name."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                t.*,
                COALESCE(SUM(e.amount), 0) AS total_spent,
                COUNT(e.id) AS expense_count
            FROM trips t
            LEFT JOIN expenses e ON e.trip_id = t.id
            WHERE LOWER(TRIM(t.name)) = LOWER(TRIM(?))
            GROUP BY t.id
            LIMIT 1
            """,
            (name,),
        ).fetchone()
        return _compute_trip_metrics(row) if row else None


def list_trips(db_path: str | None = None) -> list[dict[str, Any]]:
    """Return all trips ordered by most recent start date, with spend metrics."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                t.*,
                COALESCE(SUM(e.amount), 0) AS total_spent,
                COUNT(e.id) AS expense_count
            FROM trips t
            LEFT JOIN expenses e ON e.trip_id = t.id
            GROUP BY t.id
            ORDER BY t.start_date DESC, t.id DESC
            """
        ).fetchall()
        return [_compute_trip_metrics(row) for row in rows]


def update_trip(
    trip_id: int,
    name: str,
    destination: str,
    start_date: str,
    end_date: str,
    budget: float,
    db_path: str | None = None,
) -> bool:
    """Update a trip's details and budget, syncing trip_name on linked expenses."""
    clean_name = name.strip()
    clean_dest = destination.strip()
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE trips
            SET name = ?, destination = ?, start_date = ?, end_date = ?, budget = ?
            WHERE id = ?
            """,
            (clean_name, clean_dest, start_date, end_date, float(budget), trip_id),
        )
        if cur.rowcount == 0:
            return False
        conn.execute(
            "UPDATE expenses SET trip_name = ? WHERE trip_id = ?",
            (clean_name, trip_id),
        )
        return True


def delete_trip(trip_id: int, db_path: str | None = None) -> bool:
    """Delete a trip and its cascading expenses."""
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM trips WHERE id = ?", (trip_id,))
        return cur.rowcount > 0


def create_expense(
    trip_id: int,
    trip_name: str,
    destination: str,
    travel_date: str,
    category: str,
    description: str,
    amount: float,
    payment_method: str,
    db_path: str | None = None,
) -> int:
    """Insert a new travel expense and return its ID."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO expenses (
                trip_id, trip_name, destination, travel_date,
                category, description, amount, payment_method
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                trip_id,
                trip_name.strip(),
                destination.strip(),
                travel_date,
                category,
                description.strip(),
                float(amount),
                payment_method,
            ),
        )
        return int(cur.lastrowid)


def get_expense_by_id(expense_id: int, db_path: str | None = None) -> dict[str, Any] | None:
    """Fetch a single expense by ID."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
        return dict(row) if row else None


def list_expenses(
    search: str = "",
    category: str = "",
    trip_id: int | None = None,
    sort: str = "date_desc",
    db_path: str | None = None,
) -> list[dict[str, Any]]:
    """Query expenses with optional search, category/trip filter, and sorting."""
    sort_clauses = {
        "date_desc": "e.travel_date DESC, e.id DESC",
        "date_asc": "e.travel_date ASC, e.id ASC",
        "amount_desc": "e.amount DESC, e.id DESC",
        "amount_asc": "e.amount ASC, e.id ASC",
    }
    order_by = sort_clauses.get(sort, sort_clauses["date_desc"])

    clauses: list[str] = []
    params: list[Any] = []

    if search.strip():
        like = f"%{search.strip()}%"
        clauses.append(
            "(e.trip_name LIKE ? OR e.destination LIKE ? OR e.description LIKE ? "
            "OR e.category LIKE ? OR e.payment_method LIKE ?)"
        )
        params.extend([like, like, like, like, like])

    if category and category in CATEGORIES:
        clauses.append("e.category = ?")
        params.append(category)

    if trip_id is not None:
        clauses.append("e.trip_id = ?")
        params.append(trip_id)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with get_connection(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT e.*
            FROM expenses e
            {where_sql}
            ORDER BY {order_by}
            """,
            params,
        ).fetchall()
        return [dict(row) for row in rows]


def update_expense(
    expense_id: int,
    trip_id: int,
    trip_name: str,
    destination: str,
    travel_date: str,
    category: str,
    description: str,
    amount: float,
    payment_method: str,
    db_path: str | None = None,
) -> bool:
    """Update an existing expense record."""
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE expenses
            SET trip_id = ?, trip_name = ?, destination = ?, travel_date = ?,
                category = ?, description = ?, amount = ?, payment_method = ?
            WHERE id = ?
            """,
            (
                trip_id,
                trip_name.strip(),
                destination.strip(),
                travel_date,
                category,
                description.strip(),
                float(amount),
                payment_method,
                expense_id,
            ),
        )
        return cur.rowcount > 0


def delete_expense(expense_id: int, db_path: str | None = None) -> bool:
    """Delete an expense record by ID."""
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM expenses WHERE id = ?", (expense_id,))
        return cur.rowcount > 0


def get_category_breakdown(
    trip_id: int | None = None,
    db_path: str | None = None,
) -> tuple[list[dict[str, Any]], float, str]:
    """Return per-category totals, grand total, and CSS conic-gradient string."""
    with get_connection(db_path) as conn:
        if trip_id is not None:
            rows = conn.execute(
                """
                SELECT category, COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count
                FROM expenses
                WHERE trip_id = ?
                GROUP BY category
                """,
                (trip_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT category, COALESCE(SUM(amount), 0) AS total, COUNT(*) AS count
                FROM expenses
                GROUP BY category
                """
            ).fetchall()

    totals_map = {row["category"]: (float(row["total"]), int(row["count"])) for row in rows}
    grand_total = sum(item[0] for item in totals_map.values())

    breakdown: list[dict[str, Any]] = []
    gradient_stops: list[str] = []
    cumulative_pct = 0.0

    for cat in CATEGORIES:
        amount, count = totals_map.get(cat, (0.0, 0))
        pct = round((amount / grand_total) * 100, 1) if grand_total > 0 else 0.0
        color = CATEGORY_COLORS[cat]
        breakdown.append(
            {
                "category": cat,
                "amount": amount,
                "count": count,
                "percentage": pct,
                "color": color,
            }
        )
        if grand_total > 0 and amount > 0:
            next_pct = min(cumulative_pct + (amount / grand_total) * 100, 100.0)
            gradient_stops.append(f"{color} {cumulative_pct:.2f}% {next_pct:.2f}%")
            cumulative_pct = next_pct

    if gradient_stops:
        conic_gradient = f"conic-gradient({', '.join(gradient_stops)})"
    else:
        conic_gradient = "conic-gradient(#E2E8F0 0% 100%)"

    return breakdown, grand_total, conic_gradient


def get_dashboard_summary(db_path: str | None = None) -> dict[str, Any]:
    """Compute overall dashboard KPIs, category breakdown, trips, and recent expenses."""
    trips = list_trips(db_path=db_path)
    total_budget = sum(t["budget"] for t in trips)
    total_expenses = sum(t["total_spent"] for t in trips)
    remaining_balance = total_budget - total_expenses
    trip_count = len(trips)

    if total_budget > 0:
        utilization_pct = round((total_expenses / total_budget) * 100, 1)
    elif total_expenses > 0:
        utilization_pct = 100.0
    else:
        utilization_pct = 0.0

    is_over_budget = total_expenses > total_budget
    is_near_limit = (not is_over_budget) and total_budget > 0 and utilization_pct >= 80.0
    over_budget_trips = [t for t in trips if t["is_over_budget"]]

    breakdown, _, conic_gradient = get_category_breakdown(db_path=db_path)
    recent_expenses = list_expenses(sort="date_desc", db_path=db_path)[:6]

    return {
        "total_budget": total_budget,
        "total_expenses": total_expenses,
        "remaining_balance": remaining_balance,
        "trip_count": trip_count,
        "utilization_pct": utilization_pct,
        "bar_width_pct": min(utilization_pct, 100.0),
        "is_over_budget": is_over_budget,
        "is_near_limit": is_near_limit,
        "over_amount": max(total_expenses - total_budget, 0.0),
        "over_budget_trips": over_budget_trips,
        "category_breakdown": breakdown,
        "conic_gradient": conic_gradient,
        "trips": trips,
        "recent_expenses": recent_expenses,
    }


def seed_sample_data(db_path: str | None = None) -> int:
    """Insert realistic sample trips and expenses for quick demonstration. Returns trips added."""
    goa_id = create_trip(
        name="Goa Coastal Escape",
        destination="Goa, India",
        start_date="2026-11-10",
        end_date="2026-11-14",
        budget=25000.0,
        db_path=db_path,
    )
    manali_id = create_trip(
        name="Himalayan Winter Retreat",
        destination="Manali, Himachal Pradesh",
        start_date="2026-12-01",
        end_date="2026-12-06",
        budget=18000.0,
        db_path=db_path,
    )
    jaipur_id = create_trip(
        name="Royal Heritage Tour",
        destination="Jaipur, Rajasthan",
        start_date="2026-10-18",
        end_date="2026-10-21",
        budget=15000.0,
        db_path=db_path,
    )

    sample_expenses = [
        (goa_id, "Goa Coastal Escape", "Goa, India", "2026-11-10", "Transportation", "Round-trip flight tickets", 7800.0, "Card"),
        (goa_id, "Goa Coastal Escape", "Calangute, Goa", "2026-11-10", "Accommodation", "Beachside resort (4 nights)", 9200.0, "UPI"),
        (goa_id, "Goa Coastal Escape", "Baga Beach, Goa", "2026-11-11", "Food", "Seafood dinner & beach shack", 2450.0, "UPI"),
        (goa_id, "Goa Coastal Escape", "Anjuna, Goa", "2026-11-12", "Shopping", "Flea market souvenirs & clothing", 1850.0, "Cash"),
        (goa_id, "Goa Coastal Escape", "Panaji, Goa", "2026-11-13", "Entertainment", "Water sports & sunset cruise", 2200.0, "Card"),
        (manali_id, "Himalayan Winter Retreat", "Manali, Himachal Pradesh", "2026-12-01", "Transportation", "Volvo sleeper bus & local cab", 4600.0, "Card"),
        (manali_id, "Himalayan Winter Retreat", "Old Manali", "2026-12-02", "Accommodation", "Mountain view wooden cottage", 8400.0, "UPI"),
        (manali_id, "Himalayan Winter Retreat", "Solang Valley", "2026-12-03", "Entertainment", "Paragliding & snow gear rental", 3900.0, "UPI"),
        (manali_id, "Himalayan Winter Retreat", "Mall Road, Manali", "2026-12-04", "Food", "Local Himachali meals & cafes", 2600.0, "Cash"),
        (jaipur_id, "Royal Heritage Tour", "Jaipur, Rajasthan", "2026-10-18", "Transportation", "Vande Bharat Express tickets", 2800.0, "UPI"),
        (jaipur_id, "Royal Heritage Tour", "Amer, Jaipur", "2026-10-19", "Accommodation", "Heritage haveli stay (3 nights)", 6200.0, "Card"),
        (jaipur_id, "Royal Heritage Tour", "Johari Bazaar, Jaipur", "2026-10-20", "Other Expenses", "Fort entry passes & audio guide", 1150.0, "Cash"),
    ]

    for exp in sample_expenses:
        create_expense(*exp, db_path=db_path)

    return 3
