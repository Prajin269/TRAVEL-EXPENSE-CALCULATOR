# TRAVEL EXPENSE CALCULATOR

> *"Plan Your Journey, Track Your Expenses, Travel Smart."*

A responsive travel expense and budget management web application built with **Python Flask**, **Jinja2**, **HTML5**, **CSS3**, and **SQLite**.

## Features

- **Home Page**: Travel-themed landing page with live trip statistics and quick navigation.
- **Dashboard**: Summary cards (*Total Travel Budget*, *Total Expenses*, *Remaining Balance*, *Number of Trips*), overall budget utilization bar, overspend warnings, and a pure-CSS category breakdown chart.
- **Trip & Budget Management**: Create and edit trips with destinations, travel dates, and budgets; inspect per-trip costs and remaining balances (`Remaining Balance = Total Budget - Total Expenses`).
- **Add & Edit Expenses**: Record expenses in ₹ across 6 categories (*Transportation*, *Accommodation*, *Food*, *Shopping*, *Entertainment*, *Other Expenses*) and 3 payment methods (*Cash*, *UPI*, *Card*).
- **View Expenses**: Search by keyword, filter by category or trip, sort by date or amount, and edit or delete records.

## Tech Stack

- **Backend**: Python 3, Flask 3.1.3
- **Frontend**: HTML5, CSS3, Jinja2 Templates
- **Database**: SQLite3

## Getting Started

1. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

2. **Run the application**:
   ```bash
   python app.py
   ```

3. **Open in browser**:
   Visit `http://127.0.0.1:5000`

## Running Tests

```bash
python tests/test_app.py
```
