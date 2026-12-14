CREATE TABLE travel_measurements (
            id TEXT PRIMARY KEY,
            origin_id TEXT NOT NULL,
            origin_name TEXT NOT NULL,
            destination_id TEXT NOT NULL,
            destination_name TEXT NOT NULL,
            duration_seconds REAL NOT NULL,
            distance_m REAL NOT NULL,
            payload_status TEXT NOT NULL,
            measured_at TEXT NOT NULL,
            outcome TEXT NOT NULL
        );

CREATE TABLE users (
            id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            name TEXT NOT NULL
        );

CREATE TABLE sessions (
            token TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

CREATE TABLE station_edits (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            document TEXT NOT NULL
        );

CREATE TABLE deliveries (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL,
    pickup_id TEXT NOT NULL,
    pickup_name TEXT NOT NULL,
    destination_id TEXT NOT NULL,
    destination_name TEXT NOT NULL,
    liquid TEXT NOT NULL,
    quantity_ml INTEGER NOT NULL,
    priority TEXT NOT NULL,
    deadline TEXT NOT NULL,
    requester_id TEXT NOT NULL DEFAULT '',
    requester_name TEXT NOT NULL DEFAULT '',
    resume_confirmation_required INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE delivery_transitions (
    id TEXT PRIMARY KEY,
    delivery_id TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    at TEXT NOT NULL,
    reason TEXT
);
