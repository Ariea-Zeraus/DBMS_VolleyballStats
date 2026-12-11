# DBMS_VolleyballStats
This repository contains a database management system which involves the volleyball statistics for Germany that contains the years from seasons 2013/14 to 2018/2019  



# Volleyball Historical Statistics Database & Dashboard

A relational MySQL database and interactive Streamlit web application for analyzing historical German Volleyball Bundesliga data (men's and women's divisions, 2013/14–2018/19). Built on the open-source `volleystat` R package (CC0).

## Features

- **Database Overview:** Live record counts across all 9 normalized MySQL tables and a season-by-season match volume chart.
- **Team Rankings (Q1):** Regular-season win-percentage standings with tie-aware `DENSE_RANK()`, best/worst highlight cards, and CSV export.
- **Player Performance (Q2):** Searchable career scoring totals, best vs. lowest season highlights, multi-season scoring trends, and roster history.
- **Head-to-Head History (Q3):** All-time matchup records between any two league teams, series leader summary, set-margin breakdown (`3-0`, `3-1`, `3-2`), and full set scores.
- **Top Players (Q4):** Top 10 attackers per season alongside their league-wide ranks in blocks and aces, with highlight-colored Altair charts and CSV export.
- **Five-Set Matches (Q5):** League and season-level five-set rates, highest/lowest season comparisons, and detailed match logs.
- **Match Management (CRUD):** Add, edit, and delete matches and set scores with volleyball rule validation (`match_logic.py`) inside atomic SQLAlchemy transactions.

## Database Schema

The MySQL 8 database (`volleyball_db`) is organized into **9 normalized tables**:

| Table | Records | Description |
| :--- | ---: | :--- |
| `League` | 2 | Men's and women's Bundesliga divisions |
| `Season` | 12 | Seasons from 2013/14 to 2018/19 |
| `Team` | 32 | Distinct volleyball clubs |
| `Player` | 940 | Player profiles and birthdates |
| `Season_Team` | 137 | Team participation and season-specific names |
| `Player_Team_Season` | 1,853 | Seasonal rosters, shirt numbers, and positions |
| `Match` | 1,696 | Match metadata, stages, and final set counts |
| `Match_Set` | 6,330 | Point-by-point set scores for every match |
| `Player_Match_Stats` | 32,483 | Per-match attacks, blocks, aces, and total points |

## Tech Stack

- **Database:** MySQL 8
- **Backend / ORM:** Python, SQLAlchemy, PyMySQL
- **Frontend & Visualization:** Streamlit, Altair, Pandas

## Local Setup

### 1. Clone the repository
```bash
git clone [https://github.com/Ariea-Zeraus/DBMS_VolleyballStats.git](https://github.com/Ariea-Zeraus/DBMS_VolleyballStats.git)
cd DBMS_VolleyballStats/streamlit_volleyball
```

### 2. Create the MySQL database and import the backup
Log into MySQL and create the database and user:
```sql
CREATE DATABASE volleyball_db;
CREATE USER 'volley'@'localhost' IDENTIFIED BY 'YOUR_PASSWORD';
GRANT ALL PRIVILEGES ON volleyball_db.* TO 'volley'@'localhost';
FLUSH PRIVILEGES;
```

Import the dataset:
```bash
mysql -u volley -p volleyball_db < volleyball_backup.sql
```

### 3. Install Python dependencies
```bash
python3 -m venv venv
source venv/bin/activate   # On Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 4. Run the Streamlit app
Set your database URL and launch:
```bash
export VOLLEY_DB_URL="mysql+pymysql://volley:YOUR_PASSWORD@localhost/volleyball_db"
streamlit run app.py
```
*(On Windows PowerShell, use `$env:VOLLEY_DB_URL="mysql+pymysql://volley:YOUR_PASSWORD@localhost/volleyball_db"`.)*

## Repository Structure

```text
DBMS_VolleyballStats/
├── README.md
└── streamlit_volleyball/
    ├── app.py                  # Main Streamlit dashboard & SQL queries
    ├── match_logic.py          # Volleyball scoring validation & CRUD SQL
    ├── requirements.txt        # Python dependencies
    └── volleyball_backup.sql   # Full MySQL dump (schema + data)
```
