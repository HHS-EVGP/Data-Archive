# This program takes the text file that the ESP32 ouputs and converts it to a sqlite database
# Each line of the text file is: carId, timestamp, ampHrs, voltage, ... accelZ

import sqlite3

DATALOG = "evdata.txt"
OUTPUTDB = "data.sqlite"

COLUMNS = [
    "timestamp",
    "ampHrs", "voltage", "current", "speed", "distance",
    "wattHrs", "restVoltage", "resistance",
    "fix", "gpsX", "gpsY",
    "throttle", "brake", "motorTemp", "batt1", "batt2", "batt3", "batt4",
    "ambientTemp", "roll", "pitch", "heading", "altitude",
    "accelX", "accelY", "accelZ",
]


def quote(name):
    # Quote a table/view name so car IDs like "12" or "car-1" are parsed properly by the database
    return '"' + name.replace('"', '""') + '"' # Escape any quotes in the name and wrap it in double quotes


# Open and read the data from the text file
rows = []
with open(DATALOG, "r") as file:
    for line in file:
        data = [field.strip() for field in line.split(",")]

        if len(data) != len(COLUMNS) + 1:
            print("Wrong number of fields, skipping:", line.strip())
            continue

        carId = data[0]
        if carId == "" or carId == "nan":
            print("No car ID for packet!")
            continue

        rows.append(data)

# Find any car names in the data
tables = sorted(set(row[0] for row in rows))
print("Car IDs found:", tables)

# Link the database to the python cursor
con = sqlite3.connect(OUTPUTDB)
cur = con.cursor()

# Create a table for each car ID if it does not exist
for table in tables:
    cur.execute(f"""
        CREATE TABLE IF NOT EXISTS {quote(table)} (
            timestamp REAL PRIMARY KEY,
            ampHrs REAL,
            voltage REAL,
            current REAL,
            speed REAL,
            distance REAL,
            wattHrs REAL,
            restVoltage REAL,
            resistance REAL,
            fix INTEGER,
            gpsX REAL,
            gpsY REAL,
            throttle REAL,
            brake REAL,
            motorTemp REAL,
            batt1 REAL,
            batt2 REAL,
            batt3 REAL,
            batt4 REAL,
            ambientTemp REAL,
            roll REAL,
            pitch REAL,
            heading REAL,
            altitude REAL,
            accelX REAL,
            accelY REAL,
            accelZ REAL,
            laps NUMERIC,
            late INTEGER
        )
    """)
con.commit()

# laps and late are set to null when the data is inserted, and will be set by lap_merger.py later
placeholders = ", ".join("?" for _ in COLUMNS)
columnList = ", ".join(COLUMNS)

for data in rows:
    table = data[0]
    values = data[1:]

    # Skip lines withought timestamp
    if values[0] == 'nan':
        print("No timestamp for packet!")
        continue

    # Clean up: Convert timestamp to a float
    values[0] = float(values[0])

    # Skip lines if the timestamp is outside of 2025-2030 (UTC)
    # This happens in the rare case that the GPS module just booted up
    if values[0] < 1735689600 or values[0] >= 1924992000:
        print("Abusrd timestamp")
        continue

    # Convert "nan" to none
    for i in range(len(values)):
        if values[i] == "nan":
            values[i] = None

    print(table, values)

    try:
        # Insert indo database
        cur.execute(
            f"INSERT INTO {quote(table)} ({columnList}, laps, late) VALUES ({placeholders}, null, null)", # laps and late are added by lap_merger.py
            values,
        )
    except Exception as e:
        print("Database Error:", e)
con.commit()

## Create individual views for each existing day of each car if they do not exist
for table in tables:
    # Find a list of days that are present in this car's table
    cur.execute(f"""
        SELECT DISTINCT
            DATE(timestamp, 'unixepoch') AS day
            FROM {quote(table)}
            ORDER BY day;
    """)
    days = cur.fetchall()

    for day in days:
        cur.execute(f"""
        CREATE VIEW IF NOT EXISTS {quote(f"{table}_{day[0]}")}
        AS SELECT * FROM {quote(table)}
        WHERE DATE(timestamp, 'unixepoch') = '{day[0]}';
        """)
con.commit()

con.close()
