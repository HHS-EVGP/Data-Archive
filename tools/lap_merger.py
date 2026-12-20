# This program merges lap data from the database made by the Base Station into the database from the Car

import sqlite3

BSDB = "EVGPTelemetry.sqlite"
CARDB = "data.sqlite"


def quote(name):
    # Quote a table name so car IDs like "12" or "car-1" are parsed properly by the database
    return '"' + name.replace('"', '""') + '"'


def car_tables(cur):
    # List the car tables in a database (views are not included)
    cur.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    return set(row[0] for row in cur.fetchall())


# Link the BaseStation database
bscon = sqlite3.connect(BSDB)
bscur = bscon.cursor()

# Link the Car database
carcon = sqlite3.connect(CARDB)
carcur = carcon.cursor()

# Only merge cars that are in both databases
bstables = car_tables(bscur)
cartables = car_tables(carcur)
tables = sorted(bstables & cartables)

# Warn if there are tables in the base station db that aren't in the car db
for table in sorted(bstables - cartables):
    print("Car", table, "is not in", CARDB + ", skipping")

for table in tables:
    laptimes = []

    # Get a list of laps for this car in the Base Station db
    bscur.execute(f"""
        SELECT DISTINCT
            laps
            FROM {quote(table)}
    """)
    laps = bscur.fetchall()

    # Extract lap values and filter out null
    laps = [lap[0] for lap in laps if lap[0] is not None]

    # Determine the start and end timestamps of each lap
    for lap in laps:
        bscur.execute(f"""
            SELECT
                MAX(timestamp), MIN(timestamp)
                FROM {quote(table)}
                WHERE laps = ?
        """, [lap])
        maxtime, mintime = bscur.fetchone()
        laptimes.append((lap, mintime, maxtime))

    # Update the laps field in the car db for every lap time range
    for lap, mintime, maxtime in laptimes:
        carcur.execute(f"""
            UPDATE {quote(table)}
            SET laps = ?
            WHERE timestamp BETWEEN ? AND ?
        """, (lap, mintime, maxtime))

    print("Merged", len(laptimes), "laps for car", table)

carcon.commit()
print("Lap data successfuly commited into", CARDB)

bscon.close()
carcon.close()
