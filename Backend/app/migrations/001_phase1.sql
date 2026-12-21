PRAGMA foreign_keys = ON;
BEGIN IMMEDIATE;

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL,
    run_id INTEGER
);

CREATE TABLE IF NOT EXISTS person (
    run_id INTEGER NOT NULL,
    person_id TEXT NOT NULL,
    character TEXT,
    profile TEXT,
    spawn_region TEXT,
    PRIMARY KEY (run_id, person_id),
    FOREIGN KEY (run_id) REFERENCES sim_runs(id)
);

CREATE TABLE IF NOT EXISTS person_state (
    run_id INTEGER NOT NULL,
    t REAL NOT NULL,
    person_id TEXT NOT NULL,
    floor TEXT,
    x REAL,
    y REAL,
    heading REAL,
    speed REAL,
    state TEXT,
    activity TEXT,
    PRIMARY KEY (run_id, t, person_id),
    FOREIGN KEY (run_id, person_id) REFERENCES person(run_id, person_id)
);

CREATE TABLE IF NOT EXISTS camera (
    run_id INTEGER NOT NULL,
    camera_id TEXT NOT NULL,
    pose TEXT NOT NULL,
    fov REAL,
    region_ids TEXT NOT NULL,
    PRIMARY KEY (run_id, camera_id),
    FOREIGN KEY (run_id) REFERENCES sim_runs(id)
);

CREATE TABLE IF NOT EXISTS frame (
    run_id INTEGER NOT NULL,
    camera_id TEXT NOT NULL,
    t REAL NOT NULL,
    lighting TEXT NOT NULL,
    image_path TEXT,
    PRIMARY KEY (run_id, camera_id, t, lighting),
    FOREIGN KEY (run_id, camera_id) REFERENCES camera(run_id, camera_id)
);

CREATE TABLE IF NOT EXISTS detection (
    run_id INTEGER NOT NULL,
    detection_id INTEGER NOT NULL,
    camera_id TEXT NOT NULL,
    t REAL NOT NULL,
    model TEXT NOT NULL,
    class TEXT NOT NULL,
    bbox TEXT NOT NULL,
    confidence REAL,
    track_id TEXT,
    PRIMARY KEY (run_id, detection_id),
    FOREIGN KEY (run_id, camera_id) REFERENCES camera(run_id, camera_id)
);

CREATE TABLE IF NOT EXISTS region_state (
    run_id INTEGER NOT NULL,
    region_id TEXT NOT NULL,
    t REAL NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    standing INTEGER NOT NULL DEFAULT 0,
    sitting INTEGER NOT NULL DEFAULT 0,
    lying INTEGER NOT NULL DEFAULT 0,
    fire INTEGER NOT NULL DEFAULT 0,
    smoke INTEGER NOT NULL DEFAULT 0,
    confidence REAL,
    PRIMARY KEY (run_id, region_id, t),
    FOREIGN KEY (run_id) REFERENCES sim_runs(id)
);

CREATE TABLE IF NOT EXISTS assessment (
    run_id INTEGER NOT NULL,
    t REAL NOT NULL,
    scope TEXT NOT NULL,
    scope_id TEXT NOT NULL,
    emergency_level TEXT,
    reasons TEXT NOT NULL,
    PRIMARY KEY (run_id, t, scope, scope_id),
    FOREIGN KEY (run_id) REFERENCES sim_runs(id)
);

CREATE TABLE IF NOT EXISTS exit_status (
    run_id INTEGER NOT NULL,
    t REAL NOT NULL,
    exit_id TEXT NOT NULL,
    valid INTEGER NOT NULL CHECK (valid IN (0, 1)),
    reason TEXT,
    PRIMARY KEY (run_id, t, exit_id),
    FOREIGN KEY (run_id) REFERENCES sim_runs(id)
);

CREATE TABLE IF NOT EXISTS evac_plan (
    run_id INTEGER NOT NULL,
    t REAL NOT NULL,
    person_id TEXT NOT NULL,
    exit_id TEXT NOT NULL,
    path TEXT NOT NULL,
    PRIMARY KEY (run_id, t, person_id),
    FOREIGN KEY (run_id, person_id) REFERENCES person(run_id, person_id)
);

CREATE TABLE IF NOT EXISTS event (
    run_id INTEGER NOT NULL,
    event_id INTEGER NOT NULL,
    t REAL NOT NULL,
    type TEXT NOT NULL,
    details TEXT NOT NULL,
    PRIMARY KEY (run_id, event_id),
    FOREIGN KEY (run_id) REFERENCES sim_runs(id)
);

-- Preserve the existing run-scoped identities and trajectory data in the new contract.
INSERT OR IGNORE INTO person(run_id, person_id, character, profile, spawn_region)
SELECT run_id, 'sim:' || run_id || ':' || idx, character, NULL, room
FROM sim_people;

INSERT OR IGNORE INTO person_state(
    run_id, t, person_id, floor, x, y, heading, speed, state, activity
)
SELECT pos.run_id, pos.t, 'sim:' || pos.run_id || ':' || pos.idx,
       people.floor, pos.x, pos.y, pos.yaw, NULL, pos.state, NULL
FROM sim_positions AS pos
JOIN sim_people AS people ON people.run_id = pos.run_id AND people.idx = pos.idx;

CREATE INDEX IF NOT EXISTS ix_person_state_time
    ON person_state(run_id, t, person_id);
CREATE INDEX IF NOT EXISTS ix_detection_camera_time
    ON detection(run_id, camera_id, t);
CREATE INDEX IF NOT EXISTS ix_region_state_time
    ON region_state(run_id, t, region_id);
CREATE INDEX IF NOT EXISTS ix_assessment_time
    ON assessment(run_id, t);
CREATE INDEX IF NOT EXISTS ix_exit_status_time
    ON exit_status(run_id, t);
CREATE INDEX IF NOT EXISTS ix_evac_plan_person_time
    ON evac_plan(run_id, person_id, t);
CREATE INDEX IF NOT EXISTS ix_event_time
    ON event(run_id, t);

INSERT OR IGNORE INTO schema_version(version, applied_at, run_id)
VALUES (1, CURRENT_TIMESTAMP, NULL);
COMMIT;
