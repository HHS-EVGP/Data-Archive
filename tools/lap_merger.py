# This program merges lap and late packet data from the database made by the Base Station into the database from the Car

import sqlite3
from bisect import bisect_left

BSDB = "EVGPTelemetry.sqlite"
CARDB = "data.sqlite"

# The car logs timestamps to 0.01 seconds and the Base Station saves them to 0.001 seconds,
# so the same data point can be slightly over 0.005 seconds apart
TOLERANCE = 0.006


def quote(name):
    # Quote a table name so car IDs like "12" or "car-1" are parsed properly by the database
    return '"' + name.replace('"', '""') + '"'


def car_tables(cur):
    # List the car tables in a database (views are not included)
    cur.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    return set(row[0] for row in cur.fetchall())


def find_match(timestamps, target):
    # Find the closest timestamp in a sorted list, or None if there isn't one within TOLERANCE
    i = bisect_left(timestamps, target)
    closest = min(timestamps[max(i - 1, 0):i + 1], key=lambda t: abs(t - target), default=None)
    if closest is None or abs(closest - target) > TOLERANCE:
        return None
    return closest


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

# Count of data points that are in the car db but not the base station db
missing = 0

# If the base station db doesn't have a car at all, every one of its points is missing
for table in sorted(cartables - bstables):
    carcur.execute(f"SELECT COUNT(*) FROM {quote(table)}")
    count = carcur.fetchone()[0]
    missing += count
    print("Car", table, "is not in", BSDB + ", all", count, "data points are missing")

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
        """, (lap, mintime - TOLERANCE, maxtime + TOLERANCE))

    # Get the late value of every data point in the Base Station db
    bscur.execute(f"SELECT timestamp, late FROM {quote(table)} WHERE timestamp IS NOT NULL")
    late = dict(bscur.fetchall())
    bstimes = sorted(late)

    # Match each data point in the car db to the Base Station db
    carcur.execute(f"SELECT timestamp FROM {quote(table)} WHERE timestamp IS NOT NULL")
    updates = []
    tablemissing = 0
    for (timestamp,) in carcur.fetchall():
        match = find_match(bstimes, timestamp)
        if match is None:
            tablemissing += 1
        else:
            updates.append((late[match], timestamp))
    missing += tablemissing

    # Update the late field in the car db
    carcur.executemany(f"UPDATE {quote(table)} SET late = ? WHERE timestamp = ?", updates)

    print("Merged", len(laptimes), "laps and", len(updates), "late values for car", table + ",", tablemissing, "data points are missing")

carcon.commit()
print("Lap and late data successfuly commited into", CARDB)

bscon.close()
carcon.close()

print("Data points in", CARDB, "but not in", BSDB + ":", missing)
