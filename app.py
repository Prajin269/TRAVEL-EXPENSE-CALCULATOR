"""Flask web application for the Travel Expense Calculator."""

from __future__ import annotations

import os
from datetime import date
from typing import Any

from flask import Flask, flash, redirect, render_template, request, send_from_directory, url_for

import database as db

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def format_inr(value: float | int | None) -> str:
    """Format a numeric amount in Indian Rupee notation (e.g. 1,25,000.00)."""
    amount = float(value or 0.0)
    sign = "-" if amount < 0 else ""
    amount = abs(amount)
    integer_part, decimal_part = f"{amount:.2f}".split(".")
    if len(integer_part) <= 3:
        formatted_int = integer_part
    else:
        last_three = integer_part[-3:]
        rest = integer_part[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_int = ",".join(groups) + "," + last_three
    return f"{sign}₹{formatted_int}.{decimal_part}"


def _parse_positive_float(raw: str, field_name: str, allow_zero: bool = False) -> tuple[float | None, str | None]:
    """Validate and parse a monetary input string."""
    try:
        value = float((raw or "").strip())
    except ValueError:
        return None, f"{field_name} must be a valid number."
    if allow_zero:
        if value < 0:
            return None, f"{field_name} cannot be negative."
    elif value <= 0:
        return None, f"{field_name} must be greater than zero."
    return round(value, 2), None


def _validate_trip_form(form: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
    """Validate trip creation/editing form inputs."""
    errors: list[str] = []
    name = (form.get("name") or "").strip()
    destination = (form.get("destination") or "").strip()
    start_date = (form.get("start_date") or "").strip()
    end_date = (form.get("end_date") or "").strip()
    budget, budget_err = _parse_positive_float(form.get("budget") or "0", "Trip budget", allow_zero=True)

    if not name:
        errors.append("Trip name is required.")
    if not destination:
        errors.append("Destination is required.")
    if not start_date:
        errors.append("Start date is required.")
    if not end_date:
        errors.append("End date is required.")
    if start_date and end_date and end_date < start_date:
        errors.append("End date cannot be earlier than start date.")
    if budget_err:
        errors.append(budget_err)

    if errors or budget is None:
        return None, errors

    return {
        "name": name,
        "destination": destination,
        "start_date": start_date,
        "end_date": end_date,
        "budget": budget,
    }, []


def _resolve_trip_for_expense(
    selected_trip_id: str,
    trip_name: str,
    destination: str,
    travel_date: str,
    new_trip_budget: float,
    db_path: str | None = None,
) -> tuple[int, str, str]:
    """Resolve an expense's trip_id, creating or matching a trip record when needed."""
    if selected_trip_id and selected_trip_id != "new":
        try:
            trip_id = int(selected_trip_id)
            existing = db.get_trip_by_id(trip_id, db_path=db_path)
            if existing:
                resolved_dest = destination or existing["destination"]
                return existing["id"], existing["name"], resolved_dest
        except ValueError:
            pass

    existing_by_name = db.find_trip_by_name(trip_name, db_path=db_path)
    if existing_by_name:
        return existing_by_name["id"], existing_by_name["name"], destination or existing_by_name["destination"]

    new_id = db.create_trip(
        name=trip_name,
        destination=destination,
        start_date=travel_date,
        end_date=travel_date,
        budget=new_trip_budget,
        db_path=db_path,
    )
    return new_id, trip_name, destination


def _validate_expense_form(form: dict[str, Any], db_path: str | None = None) -> tuple[dict[str, Any] | None, list[str]]:
    """Validate add/edit expense form inputs."""
    errors: list[str] = []
    selected_trip_id = (form.get("trip_id") or "").strip()
    trip_name = (form.get("trip_name") or "").strip()
    destination = (form.get("destination") or "").strip()
    travel_date = (form.get("travel_date") or "").strip()
    category = (form.get("category") or "").strip()
    description = (form.get("description") or "").strip()
    payment_method = (form.get("payment_method") or "").strip()
    amount, amount_err = _parse_positive_float(form.get("amount") or "", "Amount", allow_zero=False)
    new_budget, budget_err = _parse_positive_float(form.get("new_trip_budget") or "0", "Trip budget", allow_zero=True)

    selected_trip = None
    if selected_trip_id and selected_trip_id != "new":
        try:
            selected_trip = db.get_trip_by_id(int(selected_trip_id), db_path=db_path)
        except ValueError:
            selected_trip = None

    if selected_trip and not trip_name:
        trip_name = selected_trip["name"]
    if selected_trip and not destination:
        destination = selected_trip["destination"]

    if not trip_name:
        errors.append("Trip name is required.")
    if not destination:
        errors.append("Destination is required.")
    if not travel_date:
        errors.append("Travel date is required.")
    if category not in db.CATEGORIES:
        errors.append("Please select a valid expense category.")
    if payment_method not in db.PAYMENT_METHODS:
        errors.append("Please select a valid payment method.")
    if amount_err:
        errors.append(amount_err)
    if budget_err:
        errors.append(budget_err)

    if errors or amount is None or new_budget is None:
        return None, errors

    return {
        "selected_trip_id": selected_trip_id,
        "trip_name": trip_name,
        "destination": destination,
        "travel_date": travel_date,
        "category": category,
        "description": description,
        "amount": amount,
        "payment_method": payment_method,
        "new_trip_budget": new_budget,
    }, []


def create_app(db_path: str | None = None, base_dir: str | None = None) -> Flask:
    """Create and configure the Flask application."""
    app_root = base_dir or BASE_DIR
    template_dir = os.path.join(app_root, "templates")
    static_dir = os.path.join(app_root, "static")
    use_root_templates = not os.path.isdir(template_dir)
    use_root_static = not os.path.isdir(static_dir)

    app = Flask(
        __name__,
        template_folder=app_root if use_root_templates else template_dir,
        static_folder=static_dir,
    )
    app.secret_key = os.environ.get("FLASK_SECRET_KEY", "travel-expense-calculator-dev-key")
    if db_path:
        app.config["DB_PATH"] = db_path

    if use_root_static:
        @app.route("/static/css/style.css")
        def root_stylesheet() -> Any:
            """Serve style.css from project root when static/ folder is absent."""
            return send_from_directory(app_root, "style.css")

    def current_db() -> str | None:
        return app.config.get("DB_PATH")

    db.init_db(current_db())

    app.jinja_env.filters["inr"] = format_inr

    @app.context_processor
    def inject_globals() -> dict[str, Any]:
        return {
            "categories": db.CATEGORIES,
            "payment_methods": db.PAYMENT_METHODS,
            "category_colors": db.CATEGORY_COLORS,
            "today_iso": date.today().isoformat(),
        }

    @app.route("/")
    def home() -> str:
        summary = db.get_dashboard_summary(db_path=current_db())
        return render_template("index.html", summary=summary)

    @app.route("/dashboard")
    def dashboard() -> str:
        summary = db.get_dashboard_summary(db_path=current_db())
        return render_template("dashboard.html", summary=summary)

    @app.route("/add-expense", methods=["GET", "POST"])
    def add_expense() -> Any:
        trips = db.list_trips(db_path=current_db())
        preselected_trip_id = request.args.get("trip_id", "")
        preselected_trip = None
        if preselected_trip_id:
            try:
                preselected_trip = db.get_trip_by_id(int(preselected_trip_id), db_path=current_db())
            except ValueError:
                preselected_trip = None

        form_data: dict[str, Any] = {
            "trip_id": str(preselected_trip["id"]) if preselected_trip else (str(trips[0]["id"]) if trips else "new"),
            "trip_name": preselected_trip["name"] if preselected_trip else (trips[0]["name"] if trips else ""),
            "destination": preselected_trip["destination"] if preselected_trip else (trips[0]["destination"] if trips else ""),
            "travel_date": date.today().isoformat(),
            "category": db.CATEGORIES[0],
            "description": "",
            "amount": "",
            "payment_method": db.PAYMENT_METHODS[1],
            "new_trip_budget": "",
        }

        if request.method == "POST":
            form_data = dict(request.form)
            cleaned, errors = _validate_expense_form(form_data, db_path=current_db())
            if errors or cleaned is None:
                for err in errors:
                    flash(err, "error")
                return render_template("add_expense.html", trips=trips, form_data=form_data), 400

            trip_id, resolved_name, resolved_dest = _resolve_trip_for_expense(
                selected_trip_id=cleaned["selected_trip_id"],
                trip_name=cleaned["trip_name"],
                destination=cleaned["destination"],
                travel_date=cleaned["travel_date"],
                new_trip_budget=cleaned["new_trip_budget"],
                db_path=current_db(),
            )
            db.create_expense(
                trip_id=trip_id,
                trip_name=resolved_name,
                destination=resolved_dest,
                travel_date=cleaned["travel_date"],
                category=cleaned["category"],
                description=cleaned["description"],
                amount=cleaned["amount"],
                payment_method=cleaned["payment_method"],
                db_path=current_db(),
            )

            updated_trip = db.get_trip_by_id(trip_id, db_path=current_db())
            if updated_trip and updated_trip["is_over_budget"]:
                flash(
                    f"Expense saved! Warning: '{updated_trip['name']}' has exceeded its budget by {format_inr(updated_trip['over_amount'])}.",
                    "warning",
                )
            else:
                flash("Travel expense saved successfully.", "success")
            return redirect(url_for("view_expenses"))

        return render_template("add_expense.html", trips=trips, form_data=form_data)

    @app.route("/expenses")
    def view_expenses() -> str:
        search = request.args.get("q", "").strip()
        category = request.args.get("category", "").strip()
        sort = request.args.get("sort", "date_desc").strip()
        trip_id_raw = request.args.get("trip_id", "").strip()

        trip_id: int | None = None
        if trip_id_raw:
            try:
                trip_id = int(trip_id_raw)
            except ValueError:
                trip_id = None

        expenses = db.list_expenses(
            search=search,
            category=category,
            trip_id=trip_id,
            sort=sort,
            db_path=current_db(),
        )
        trips = db.list_trips(db_path=current_db())
        filtered_total = sum(float(item["amount"]) for item in expenses)

        return render_template(
            "expenses.html",
            expenses=expenses,
            trips=trips,
            search=search,
            selected_category=category,
            selected_trip_id=trip_id,
            selected_sort=sort,
            filtered_total=filtered_total,
        )

    @app.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
    def edit_expense(expense_id: int) -> Any:
        expense = db.get_expense_by_id(expense_id, db_path=current_db())
        if not expense:
            flash("Expense not found.", "error")
            return redirect(url_for("view_expenses"))

        trips = db.list_trips(db_path=current_db())
        form_data: dict[str, Any] = {
            "trip_id": str(expense["trip_id"]),
            "trip_name": expense["trip_name"],
            "destination": expense["destination"],
            "travel_date": expense["travel_date"],
            "category": expense["category"],
            "description": expense["description"],
            "amount": f"{float(expense['amount']):.2f}",
            "payment_method": expense["payment_method"],
            "new_trip_budget": "",
        }

        if request.method == "POST":
            form_data = dict(request.form)
            cleaned, errors = _validate_expense_form(form_data, db_path=current_db())
            if errors or cleaned is None:
                for err in errors:
                    flash(err, "error")
                return render_template("edit_expense.html", expense=expense, trips=trips, form_data=form_data), 400

            trip_id, resolved_name, resolved_dest = _resolve_trip_for_expense(
                selected_trip_id=cleaned["selected_trip_id"],
                trip_name=cleaned["trip_name"],
                destination=cleaned["destination"],
                travel_date=cleaned["travel_date"],
                new_trip_budget=cleaned["new_trip_budget"],
                db_path=current_db(),
            )
            db.update_expense(
                expense_id=expense_id,
                trip_id=trip_id,
                trip_name=resolved_name,
                destination=resolved_dest,
                travel_date=cleaned["travel_date"],
                category=cleaned["category"],
                description=cleaned["description"],
                amount=cleaned["amount"],
                payment_method=cleaned["payment_method"],
                db_path=current_db(),
            )
            flash("Expense updated successfully.", "success")
            return redirect(url_for("view_expenses"))

        return render_template("edit_expense.html", expense=expense, trips=trips, form_data=form_data)

    @app.route("/expenses/<int:expense_id>/delete", methods=["POST"])
    def delete_expense(expense_id: int) -> Any:
        next_url = request.form.get("next") or url_for("view_expenses")
        if db.delete_expense(expense_id, db_path=current_db()):
            flash("Expense deleted.", "success")
        else:
            flash("Expense could not be found.", "error")
        return redirect(next_url)

    @app.route("/trips", methods=["GET", "POST"])
    def manage_trips() -> Any:
        form_data: dict[str, Any] = {
            "name": "",
            "destination": "",
            "start_date": date.today().isoformat(),
            "end_date": date.today().isoformat(),
            "budget": "",
        }

        if request.method == "POST":
            form_data = dict(request.form)
            cleaned, errors = _validate_trip_form(form_data)
            if errors or cleaned is None:
                for err in errors:
                    flash(err, "error")
                trips = db.list_trips(db_path=current_db())
                return render_template("trips.html", trips=trips, form_data=form_data), 400

            trip_id = db.create_trip(
                name=cleaned["name"],
                destination=cleaned["destination"],
                start_date=cleaned["start_date"],
                end_date=cleaned["end_date"],
                budget=cleaned["budget"],
                db_path=current_db(),
            )
            flash(f"Trip '{cleaned['name']}' created with budget {format_inr(cleaned['budget'])}.", "success")
            return redirect(url_for("trip_detail", trip_id=trip_id))

        trips = db.list_trips(db_path=current_db())
        return render_template("trips.html", trips=trips, form_data=form_data)

    @app.route("/trips/<int:trip_id>")
    def trip_detail(trip_id: int) -> Any:
        trip = db.get_trip_by_id(trip_id, db_path=current_db())
        if not trip:
            flash("Trip not found.", "error")
            return redirect(url_for("manage_trips"))

        expenses = db.list_expenses(trip_id=trip_id, sort="date_desc", db_path=current_db())
        breakdown, _, conic_gradient = db.get_category_breakdown(trip_id=trip_id, db_path=current_db())
        return render_template(
            "trip_detail.html",
            trip=trip,
            expenses=expenses,
            category_breakdown=breakdown,
            conic_gradient=conic_gradient,
        )

    @app.route("/trips/<int:trip_id>/edit", methods=["GET", "POST"])
    def edit_trip(trip_id: int) -> Any:
        trip = db.get_trip_by_id(trip_id, db_path=current_db())
        if not trip:
            flash("Trip not found.", "error")
            return redirect(url_for("manage_trips"))

        form_data: dict[str, Any] = {
            "name": trip["name"],
            "destination": trip["destination"],
            "start_date": trip["start_date"],
            "end_date": trip["end_date"],
            "budget": f"{trip['budget']:.2f}",
        }

        if request.method == "POST":
            form_data = dict(request.form)
            cleaned, errors = _validate_trip_form(form_data)
            if errors or cleaned is None:
                for err in errors:
                    flash(err, "error")
                return render_template("edit_trip.html", trip=trip, form_data=form_data), 400

            db.update_trip(
                trip_id=trip_id,
                name=cleaned["name"],
                destination=cleaned["destination"],
                start_date=cleaned["start_date"],
                end_date=cleaned["end_date"],
                budget=cleaned["budget"],
                db_path=current_db(),
            )
            flash("Trip details and budget updated.", "success")
            return redirect(url_for("trip_detail", trip_id=trip_id))

        return render_template("edit_trip.html", trip=trip, form_data=form_data)

    @app.route("/trips/<int:trip_id>/budget", methods=["POST"])
    def update_trip_budget(trip_id: int) -> Any:
        trip = db.get_trip_by_id(trip_id, db_path=current_db())
        if not trip:
            flash("Trip not found.", "error")
            return redirect(url_for("manage_trips"))

        budget, err = _parse_positive_float(request.form.get("budget") or "", "Budget", allow_zero=True)
        if err or budget is None:
            flash(err or "Invalid budget amount.", "error")
            return redirect(url_for("trip_detail", trip_id=trip_id))

        db.update_trip(
            trip_id=trip_id,
            name=trip["name"],
            destination=trip["destination"],
            start_date=trip["start_date"],
            end_date=trip["end_date"],
            budget=budget,
            db_path=current_db(),
        )
        flash(f"Budget updated to {format_inr(budget)}.", "success")
        return redirect(url_for("trip_detail", trip_id=trip_id))

    @app.route("/trips/<int:trip_id>/delete", methods=["POST"])
    def delete_trip(trip_id: int) -> Any:
        if db.delete_trip(trip_id, db_path=current_db()):
            flash("Trip and its associated expenses deleted.", "success")
        else:
            flash("Trip not found.", "error")
        return redirect(url_for("manage_trips"))

    @app.route("/seed-demo", methods=["POST"])
    def seed_demo() -> Any:
        existing_trips = db.list_trips(db_path=current_db())
        if existing_trips:
            flash("Demo trips can only be loaded when your workspace has no trips yet.", "warning")
        else:
            count = db.seed_sample_data(db_path=current_db())
            flash(f"Loaded {count} sample trips and 12 travel expenses to explore!", "success")
        return redirect(request.form.get("next") or url_for("dashboard"))

    @app.route("/about")
    def about() -> str:
        return render_template("about.html")

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
